# ov.analysis.arch.graphql

GraphQL introspection synthesis: a recorded introspection response -> `api_surface` (#13).

When a capture already holds a response to an introspection query (a request whose
`query` mentions `__schema`), the schema is there to be read, not guessed:
every root field of `Query`/`Mutation`/`Subscription` becomes one
[`Endpoint`](ov.base.html.md#ov.base.Endpoint) (`kind="graphql"`) whose request schema is the field’s
arguments and whose response schema is its return type, as JSON Schema. Pure over
stored artifacts: no live endpoint is contacted (Clairvoyance-style *guessing* of a
schema whose introspection is disabled is out of scope here).

Endpoints are keyed `"{path}#{Root}.{field}"` so they sit beside, never replace,
the single `POST /graphql` endpoint `api_surface` already records.

### Module Attributes

| [`INTROSPECTION_CONFIDENCE`](#ov.analysis.arch.graphql.INTROSPECTION_CONFIDENCE)   | Confidence of an endpoint read straight from a server's own schema.                   |
|-----------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`MAX_TYPE_DEPTH`](#ov.analysis.arch.graphql.MAX_TYPE_DEPTH)             | How deep an object type is expanded before it is left as a bare `{"type": "object"}`. |

### Functions

| [`analyze_graphql_introspection`](#ov.analysis.arch.graphql.analyze_graphql_introspection)(ctx)                | Synthesize one endpoint per root field from a recorded introspection response.                   |
|----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|
| [`operations`](#ov.analysis.arch.graphql.operations)(schema)                                | Every root field of the schema: `{root, field, args_schema, return_schema, description}` (pure). |
| [`schema_of`](#ov.analysis.arch.graphql.schema_of)(payload)                                | The `__schema` object of an introspection response, or `None` (pure).                            |
| [`type_to_schema`](#ov.analysis.arch.graphql.type_to_schema)(type_ref, types, \*[, depth, ...]) | A GraphQL type reference as JSON Schema (pure); nullable unless wrapped in `NON_NULL`.           |

### ov.analysis.arch.graphql.INTROSPECTION_CONFIDENCE *= 90*

Confidence of an endpoint read straight from a server’s own schema.

### ov.analysis.arch.graphql.MAX_TYPE_DEPTH *= 3*

How deep an object type is expanded before it is left as a bare `{"type": "object"}`.

### ov.analysis.arch.graphql.analyze_graphql_introspection(ctx)

Synthesize one endpoint per root field from a recorded introspection response.

* **Return type:**
  [`AnalyzerOutput`](ov.analysis.context.html.md#ov.analysis.context.AnalyzerOutput)

### ov.analysis.arch.graphql.operations(schema)

Every root field of the schema: `{root, field, args_schema, return_schema, description}` (pure).

Root type names come from the schema’s own `queryType`/`mutationType`/`subscriptionType`,
falling back to the conventional `Query`/`Mutation`/`Subscription`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### ov.analysis.arch.graphql.schema_of(payload)

The `__schema` object of an introspection response, or `None` (pure).

```pycon
>>> schema_of({"data": {"__schema": {"types": []}}})
{'types': []}
>>> schema_of({"__schema": {"types": []}})
{'types': []}
>>> schema_of({"data": None}) is None
True
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ov.analysis.arch.graphql.type_to_schema(type_ref, types, , depth=3, nullable=True)

A GraphQL type reference as JSON Schema (pure); nullable unless wrapped in `NON_NULL`.

```pycon
>>> type_to_schema({"kind": "NON_NULL", "ofType": {"kind": "SCALAR", "name": "Int"}}, {})
{'type': 'integer'}
>>> type_to_schema({"kind": "LIST", "ofType": {"kind": "SCALAR", "name": "String"}}, {})
{'anyOf': [{'type': 'array', 'items': {'anyOf': [{'type': 'string'}, {'type': 'null'}]}}, {'type': 'null'}]}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
