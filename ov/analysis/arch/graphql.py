"""GraphQL introspection synthesis: a recorded introspection response -> ``api_surface`` (#13).

When a capture already holds a response to an introspection query (a request whose
``query`` mentions ``__schema``), the schema is there to be read, not guessed:
every root field of ``Query``/``Mutation``/``Subscription`` becomes one
:class:`~ov.base.Endpoint` (``kind="graphql"``) whose request schema is the field's
arguments and whose response schema is its return type, as JSON Schema. Pure over
stored artifacts: no live endpoint is contacted (Clairvoyance-style *guessing* of a
schema whose introspection is disabled is out of scope here).

Endpoints are keyed ``"{path}#{Root}.{field}"`` so they sit beside, never replace,
the single ``POST /graphql`` endpoint ``api_surface`` already records.

When introspection is disabled the schema cannot be read, but the app's own queries can:
:func:`parse_operation` reads an observed operation (type, name, variables, root fields) and the
``graphql_operations`` analyzer records one lower-confidence endpoint per root field the capture
actually used, skipping the ones an introspection response already gave.
"""

from __future__ import annotations

import re
from typing import Any, Mapping
from urllib.parse import urlparse

from ...base import Endpoint
from .. import register_analyzer
from ..context import AnalysisContext, AnalyzerOutput

#: Confidence of an endpoint read straight from a server's own schema.
INTROSPECTION_CONFIDENCE = 90
#: How deep an object type is expanded before it is left as a bare ``{"type": "object"}``.
MAX_TYPE_DEPTH = 3

_ROOTS = ("Query", "Mutation", "Subscription")
_SCALARS: dict[str, dict[str, Any]] = {
    "String": {"type": "string"},
    "ID": {"type": "string"},
    "Int": {"type": "integer"},
    "Float": {"type": "number"},
    "Boolean": {"type": "boolean"},
}
_OBJECT_KINDS = {"OBJECT", "INTERFACE", "INPUT_OBJECT"}


def schema_of(payload: Any) -> dict | None:
    """The ``__schema`` object of an introspection response, or ``None`` (pure).

    >>> schema_of({"data": {"__schema": {"types": []}}})
    {'types': []}
    >>> schema_of({"__schema": {"types": []}})
    {'types': []}
    >>> schema_of({"data": None}) is None
    True
    """
    if not isinstance(payload, Mapping):
        return None
    data = payload.get("data", payload)
    schema = data.get("__schema") if isinstance(data, Mapping) else None
    return (
        schema
        if isinstance(schema, dict) and isinstance(schema.get("types"), list)
        else None
    )


def type_to_schema(
    type_ref: Mapping[str, Any] | None,
    types: Mapping[str, Mapping[str, Any]],
    *,
    depth: int = MAX_TYPE_DEPTH,
    nullable: bool = True,
) -> dict[str, Any]:
    """A GraphQL type reference as JSON Schema (pure); nullable unless wrapped in ``NON_NULL``.

    >>> type_to_schema({"kind": "NON_NULL", "ofType": {"kind": "SCALAR", "name": "Int"}}, {})
    {'type': 'integer'}
    >>> type_to_schema({"kind": "LIST", "ofType": {"kind": "SCALAR", "name": "String"}}, {})
    {'anyOf': [{'type': 'array', 'items': {'anyOf': [{'type': 'string'}, {'type': 'null'}]}}, {'type': 'null'}]}
    """
    ref = type_ref or {}
    kind = ref.get("kind")
    if kind == "NON_NULL":
        return type_to_schema(ref.get("ofType"), types, depth=depth, nullable=False)
    if kind == "LIST":
        core: dict[str, Any] = {
            "type": "array",
            "items": type_to_schema(ref.get("ofType"), types, depth=depth),
        }
    else:
        core = _named_to_schema(ref, types, depth)
    return {"anyOf": [core, {"type": "null"}]} if nullable else core


def _named_to_schema(
    ref: Mapping[str, Any], types: Mapping[str, Mapping[str, Any]], depth: int
) -> dict[str, Any]:
    name = ref.get("name")
    declared = types.get(name) or {}
    kind = ref.get("kind") or declared.get("kind")
    if kind == "SCALAR":
        return dict(_SCALARS.get(name, {}))  # a custom scalar: any value
    if kind == "ENUM":
        return {"enum": [v["name"] for v in declared.get("enumValues") or ()]}
    if kind == "UNION":
        if depth <= 0:
            return {}
        return {
            "anyOf": [
                type_to_schema(
                    {"kind": "OBJECT", "name": t.get("name")},
                    types,
                    depth=depth - 1,
                    nullable=False,
                )
                for t in declared.get("possibleTypes") or ()
            ]
        }
    if kind in _OBJECT_KINDS:
        if depth <= 0:
            return {"type": "object"}
        members = (
            declared.get("inputFields")
            if kind == "INPUT_OBJECT"
            else declared.get("fields")
        )
        return {
            "type": "object",
            "properties": {
                m["name"]: type_to_schema(m.get("type"), types, depth=depth - 1)
                for m in members or ()
            },
        }
    return {}


def operations(schema: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every root field of the schema: ``{root, field, args_schema, return_schema, description}`` (pure).

    Root type names come from the schema's own ``queryType``/``mutationType``/``subscriptionType``,
    falling back to the conventional ``Query``/``Mutation``/``Subscription``.
    """
    types = {
        t["name"]: t
        for t in schema.get("types", ())
        if isinstance(t, Mapping) and t.get("name")
    }
    declared = {
        "Query": "queryType",
        "Mutation": "mutationType",
        "Subscription": "subscriptionType",
    }
    ops = []
    for root in _ROOTS:
        root_name = (schema.get(declared[root]) or {}).get("name") or root
        for field in (types.get(root_name) or {}).get("fields") or ():
            args = field.get("args") or ()
            ops.append(
                {
                    "root": root,
                    "field": field["name"],
                    "description": field.get("description"),
                    "args_schema": {
                        "type": "object",
                        "properties": {
                            a["name"]: type_to_schema(a.get("type"), types)
                            for a in args
                        },
                        "required": [
                            a["name"]
                            for a in args
                            if (a.get("type") or {}).get("kind") == "NON_NULL"
                        ],
                    },
                    "return_schema": type_to_schema(field.get("type"), types),
                }
            )
    return ops


def _introspections(ctx: AnalysisContext):
    """``(record, artifact, schema)`` for every recorded response to an introspection query."""
    body_arts = {a.artifact_id: a for a in ctx.artifacts("request")}
    for records in ctx.jsons("network"):
        for rec in records or []:
            body = rec.get("request_body")
            if not (
                isinstance(body, dict) and "__schema" in str(body.get("query", ""))
            ):
                continue
            artifact = body_arts.get(rec.get("body_artifact_id"))
            schema = schema_of(ctx.json(artifact)) if artifact is not None else None
            if schema is not None:
                yield rec, artifact, schema


@register_analyzer(
    "graphql_introspection", lens="arch", requires=("network",), produces=("endpoints",)
)
def analyze_graphql_introspection(ctx: AnalysisContext) -> AnalyzerOutput:
    """Synthesize one endpoint per root field from a recorded introspection response."""
    out = AnalyzerOutput()
    seen: set[tuple[str, str]] = set()
    for rec, artifact, schema in _introspections(ctx):
        path = urlparse(rec.get("url", "")).path or "/"
        for op in operations(schema):
            key = (path, f"{op['root']}.{op['field']}")
            if key in seen:
                continue
            seen.add(key)
            out.endpoints.append(
                Endpoint(
                    method=(rec.get("method") or "POST").upper(),
                    path_template=f"{path}#{key[1]}",
                    kind="graphql",
                    request_schema=op["args_schema"],
                    response_schema=op["return_schema"],
                    coverage={
                        "source": "introspection",
                        "root": op["root"],
                        "description": op["description"],
                    },
                    confidence=INTROSPECTION_CONFIDENCE,
                    provenance=[artifact.artifact_id],
                )
            )
    out.summary = {"operations": len(out.endpoints)}
    return out


# --- observed operations (no introspection needed) -------------------------------------------------

#: Confidence of a root field seen only in the app's own queries: it exists, its types are partly known.
OBSERVED_CONFIDENCE = 60

_STRING = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\])*"')
_COMMENT = re.compile(r"#[^\n]*")
_HEAD = re.compile(
    r"^\s*(query|mutation|subscription)?\s*([_A-Za-z]\w*)?\s*(\([^)]*\))?\s*(?:@[^{]*)?\{"
)
_VARIABLE = re.compile(r"\$(\w+)\s*:\s*([\[\]\w!\s]+?)\s*(=|,|$|\$)")
_ROOT_BY_KEYWORD = {
    None: "Query",
    "query": "Query",
    "mutation": "Mutation",
    "subscription": "Subscription",
}


def _blank(text: str) -> str:
    """``text`` with strings and comments blanked (their length kept irrelevant): safe to count braces in."""
    return _COMMENT.sub("", _STRING.sub('""', text))


def parse_operation(query: Any) -> dict[str, Any] | None:
    """Read one GraphQL operation document without a parser: ``{root, name, variables, fields}`` (pure).

    ``variables`` maps each declared ``$name`` to its type text (``ID!``, ``[Int!]``); ``fields`` are the
    operation's top-level selections (aliases resolved to the field name, fragment spreads skipped).
    Only the first operation of a document is read; anything that does not look like one is ``None``.

    >>> op = parse_operation('query Q($id: ID!, $n: Int = 3) { user(id: $id) { name } me { id } }')
    >>> op["root"], op["name"], op["variables"], op["fields"]
    ('Query', 'Q', {'id': 'ID!', 'n': 'Int'}, ['user', 'me'])
    >>> parse_operation("{ a: viewer { id } ...F }")["fields"]
    ['viewer']
    >>> parse_operation('mutation { like(id: "}") { ok } }')["root"]
    'Mutation'
    >>> parse_operation("{ me @include(if: true) { id } ... on Query { x } }")["fields"]
    ['me']
    >>> parse_operation("fragment F on User { id }") is None
    True
    """
    if not isinstance(query, str):
        return None
    text = _blank(query)
    head = _HEAD.match(text)
    if head is None:
        return None
    keyword, name, variables = head.group(1), head.group(2), head.group(3)
    declared = {
        m.group(1): re.sub(r"\s+", "", m.group(2))
        for m in _VARIABLE.finditer((variables or "")[1:-1] + ",")
    }
    fields, depth, paren, i, skip = [], 1, 0, head.end(), False
    while i < len(text) and depth:
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
        elif depth == 1 and paren == 0 and (ch.isalpha() or ch == "_"):
            m = re.compile(r"\w+(?:\s*:\s*(\w+))?").match(text, i)
            word = m.group(1) or m.group(0).split(":")[0].strip()
            before = text[:i].rstrip()
            if skip:  # the type of an inline fragment (`... on User`)
                skip = False
            elif before.endswith(
                "..."
            ):  # a fragment spread, or `on`, whose type follows
                skip = word == "on"
            elif (
                not before.endswith("@") and word not in fields
            ):  # not a directive name
                fields.append(word)
            i = m.end()
            continue
        i += 1
    return {
        "root": _ROOT_BY_KEYWORD[keyword],
        "name": name,
        "variables": declared,
        "fields": fields,
    }


def _variable_schema(type_text: str) -> dict[str, Any]:
    """A variable's declared type as JSON Schema: scalars known, anything else "any value" (pure).

    >>> _variable_schema("[Int!]!")
    {'type': 'array', 'items': {'type': 'integer'}}
    >>> _variable_schema("Filter")
    {}
    """
    core = type_text.rstrip("!")
    if core.startswith("[") and core.endswith("]"):
        return {"type": "array", "items": _variable_schema(core[1:-1])}
    return dict(_SCALARS.get(core, {}))


def _documents(body: Any):
    """The ``query`` documents of a request body: one object, or a batched array of them."""
    for item in body if isinstance(body, list) else [body]:
        if isinstance(item, Mapping) and "__schema" not in str(item.get("query", "")):
            yield item


@register_analyzer(
    "graphql_operations", lens="arch", requires=("network",), produces=("endpoints",)
)
def analyze_graphql_operations(ctx: AnalysisContext) -> AnalyzerOutput:
    """One endpoint per root field the app's own recorded queries use, beside the introspected ones.

    For apps whose introspection is disabled: the request schema is the declared variables of the
    operations that use the field (the union, ``required`` from ``!``), the response schema is unknown.
    A field an introspection response already described is skipped, since that endpoint is richer.
    """
    out = AnalyzerOutput()
    known = {
        (urlparse(rec.get("url", "")).path or "/", f"{op['root']}.{op['field']}")
        for rec, _, schema in _introspections(ctx)
        for op in operations(schema)
    }
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for records in ctx.jsons("network"):
        for rec in records or []:
            path = urlparse(rec.get("url", "")).path or "/"
            for item in _documents(rec.get("request_body")):
                op = parse_operation(item.get("query"))
                if op is None:
                    continue
                for field in op["fields"]:
                    key = (path, f"{op['root']}.{field}")
                    if key in known:
                        continue
                    entry = found.setdefault(
                        key,
                        {
                            "method": (rec.get("method") or "POST").upper(),
                            "names": [],
                            "vars": {},
                        },
                    )
                    if op["name"] and op["name"] not in entry["names"]:
                        entry["names"].append(op["name"])
                    entry["vars"].update(op["variables"])
    for (path, root_field), entry in sorted(found.items()):
        variables = entry["vars"]
        out.endpoints.append(
            Endpoint(
                method=entry["method"],
                path_template=f"{path}#{root_field}",
                kind="graphql",
                request_schema={
                    "type": "object",
                    "properties": {
                        n: _variable_schema(t) for n, t in variables.items()
                    },
                    "required": [n for n, t in variables.items() if t.endswith("!")],
                },
                coverage={
                    "source": "observed",
                    "root": root_field.split(".")[0],
                    "operation_names": entry["names"],
                },
                confidence=OBSERVED_CONFIDENCE,
            )
        )
    out.summary = {"operations": len(out.endpoints)}
    return out
