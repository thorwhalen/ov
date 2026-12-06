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
"""

from __future__ import annotations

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


@register_analyzer(
    "graphql_introspection", lens="arch", requires=("network",), produces=("endpoints",)
)
def analyze_graphql_introspection(ctx: AnalysisContext) -> AnalyzerOutput:
    """Synthesize one endpoint per root field from a recorded introspection response."""
    out = AnalyzerOutput()
    body_arts = {a.artifact_id: a for a in ctx.artifacts("request")}
    seen: set[tuple[str, str]] = set()
    for records in ctx.jsons("network"):
        for rec in records or []:
            body = rec.get("request_body")
            if not (
                isinstance(body, dict) and "__schema" in str(body.get("query", ""))
            ):
                continue
            artifact = body_arts.get(rec.get("body_artifact_id"))
            schema = schema_of(ctx.json(artifact)) if artifact is not None else None
            if schema is None:
                continue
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
