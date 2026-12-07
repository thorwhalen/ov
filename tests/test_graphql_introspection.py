"""GraphQL introspection synthesis over a recorded introspection response (#13); no live endpoint."""

import json

import pytest

from ov.analysis.arch.graphql import (
    analyze_graphql_introspection, operations, schema_of, type_to_schema,
)
from ov.analysis.arch.pipeline import run_arch_pipeline
from ov.analysis.context import AnalysisContext
from ov.base import CaptureRun


def _t(kind, name=None, of=None):
    return {"kind": kind, "name": name, "ofType": of}


def _nn(inner):
    return _t("NON_NULL", of=inner)


def _lst(inner):
    return _t("LIST", of=inner)


SCHEMA = {
    "queryType": {"name": "Query"},
    "mutationType": {"name": "Mutation"},
    "subscriptionType": None,
    "types": [
        {"kind": "OBJECT", "name": "Query", "fields": [
            {"name": "user", "description": "One user.", "args": [
                {"name": "id", "type": _nn(_t("SCALAR", "ID"))},
                {"name": "role", "type": _t("ENUM", "Role")},
            ], "type": _t("OBJECT", "User")},
            {"name": "users", "args": [], "type": _nn(_lst(_nn(_t("OBJECT", "User"))))},
        ]},
        {"kind": "OBJECT", "name": "Mutation", "fields": [
            {"name": "createUser", "args": [{"name": "input", "type": _nn(_t("INPUT_OBJECT", "NewUser"))}],
             "type": _nn(_t("OBJECT", "User"))},
        ]},
        {"kind": "OBJECT", "name": "User", "fields": [
            {"name": "id", "args": [], "type": _nn(_t("SCALAR", "ID"))},
            {"name": "age", "args": [], "type": _t("SCALAR", "Int")},
            {"name": "joined", "args": [], "type": _t("SCALAR", "DateTime")},
            {"name": "friends", "args": [], "type": _lst(_t("OBJECT", "User"))},
        ]},
        {"kind": "INPUT_OBJECT", "name": "NewUser", "inputFields": [
            {"name": "name", "type": _nn(_t("SCALAR", "String"))},
        ]},
        {"kind": "ENUM", "name": "Role", "enumValues": [{"name": "ADMIN"}, {"name": "GUEST"}]},
        {"kind": "SCALAR", "name": "ID"},
    ],
}
RESPONSE = {"data": {"__schema": SCHEMA}}


def _run_with_introspection(store, *, path="/graphql", body=None):
    resp = store.put_artifact(json.dumps(body or RESPONSE).encode(), kind="request", content_type="application/json")
    records = [{
        "url": f"http://t.example{path}", "method": "POST", "status": 200, "resource_type": "fetch",
        "request_body": {"query": "query IntrospectionQuery { __schema { types { name } } }"},
        "body_artifact_id": resp.artifact_id,
    }]
    net = store.put_artifact(json.dumps(records).encode(), kind="network", content_type="application/json")
    return CaptureRun(target_url="http://t.example", artifacts=[resp, net])


def test_one_endpoint_per_root_field(tmp_store):
    out = analyze_graphql_introspection(AnalysisContext(run=_run_with_introspection(tmp_store), store=tmp_store))
    assert {e.path_template for e in out.endpoints} == {
        "/graphql#Query.user", "/graphql#Query.users", "/graphql#Mutation.createUser"}
    assert all(e.kind == "graphql" and e.method == "POST" and e.confidence == 90 for e in out.endpoints)
    assert all(e.provenance for e in out.endpoints)
    assert out.summary == {"operations": 3}


def test_arguments_become_the_request_schema_and_required_follows_non_null(tmp_store):
    out = analyze_graphql_introspection(AnalysisContext(run=_run_with_introspection(tmp_store), store=tmp_store))
    user = next(e for e in out.endpoints if e.path_template.endswith("Query.user"))
    assert user.request_schema["required"] == ["id"]
    assert user.request_schema["properties"]["id"] == {"type": "string"}
    assert user.request_schema["properties"]["role"] == {
        "anyOf": [{"enum": ["ADMIN", "GUEST"]}, {"type": "null"}]}
    assert user.coverage["description"] == "One user."
    create = next(e for e in out.endpoints if e.path_template.endswith("createUser"))
    assert create.request_schema["properties"]["input"]["properties"]["name"] == {"type": "string"}


def test_return_types_become_the_response_schema():
    types = {t["name"]: t for t in SCHEMA["types"]}
    users = type_to_schema(_nn(_lst(_nn(_t("OBJECT", "User")))), types)
    assert users["type"] == "array" and users["items"]["type"] == "object"
    props = users["items"]["properties"]
    assert props["id"] == {"type": "string"}
    assert props["age"] == {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    assert props["joined"] == {"anyOf": [{}, {"type": "null"}]}  # a custom scalar: any value


def test_recursive_types_stop_at_the_depth_limit():
    types = {t["name"]: t for t in SCHEMA["types"]}
    schema = type_to_schema(_nn(_t("OBJECT", "User")), types)
    node = schema
    for _ in range(10):
        friends = node["properties"].get("friends")
        if friends is None:
            break
        node = friends["anyOf"][0]["items"]["anyOf"][0]
        if node == {"type": "object"}:
            break
    assert node == {"type": "object"}


def test_root_type_names_come_from_the_schema():
    renamed = {**SCHEMA, "queryType": {"name": "RootQuery"}, "types": [
        {**t, "name": "RootQuery"} if t["name"] == "Query" else t for t in SCHEMA["types"]]}
    assert {o["field"] for o in operations(renamed) if o["root"] == "Query"} == {"user", "users"}


def test_schema_of_accepts_both_shapes_and_refuses_the_rest():
    assert schema_of(RESPONSE) is SCHEMA or schema_of(RESPONSE) == SCHEMA
    assert schema_of({"__schema": SCHEMA}) == SCHEMA
    assert schema_of({"data": {"user": {}}}) is None
    assert schema_of([RESPONSE]) is None
    assert schema_of({"errors": [{"message": "introspection is disabled"}]}) is None


def test_a_disabled_introspection_or_ordinary_query_yields_nothing(tmp_store):
    run = _run_with_introspection(tmp_store, body={"errors": [{"message": "GraphQL introspection is not allowed"}]})
    assert analyze_graphql_introspection(AnalysisContext(run=run, store=tmp_store)).endpoints == []
    ordinary = _run_with_introspection(tmp_store, body={"data": {"me": {"id": 1}}})
    assert analyze_graphql_introspection(AnalysisContext(run=ordinary, store=tmp_store)).endpoints == []


def test_the_same_introspection_seen_twice_is_not_duplicated(tmp_store):
    run = _run_with_introspection(tmp_store)
    again = _run_with_introspection(tmp_store)
    run.artifacts.extend(again.artifacts)
    out = analyze_graphql_introspection(AnalysisContext(run=run, store=tmp_store))
    assert len(out.endpoints) == 3


def test_the_arch_pipeline_runs_it_beside_api_surface(tmp_store):
    out = run_arch_pipeline(AnalysisContext(run=_run_with_introspection(tmp_store), store=tmp_store))
    paths = {e.path_template for e in out.endpoints}
    assert "/graphql" in paths and "/graphql#Query.user" in paths
    assert "graphql_introspection" in out.summary


# --- observed operations: no introspection needed (#13) ----------------------------------------------------

from ov.analysis.arch.graphql import analyze_graphql_operations, parse_operation  # noqa: E402


def _run_with_queries(store, *bodies, path="/graphql"):
    records = [{"url": f"http://t.example{path}", "method": "POST", "status": 200, "resource_type": "fetch",
                "request_body": b} for b in bodies]
    net = store.put_artifact(json.dumps(records).encode(), kind="network", content_type="application/json")
    return CaptureRun(target_url="http://t.example", artifacts=[net])


def test_parse_operation_reads_type_name_variables_and_root_fields():
    op = parse_operation("""
        # a comment with { braces
        mutation Like($id: ID!, $tags: [String!]!, $n: Int = 3) @cached {
          like(id: $id, note: "}{") { ok ...F  author { name } }
          other: unlike(id: $id) { ok }
          ... on Mutation { ghost }
        }
        fragment F on Like { at }""")
    assert op == {"root": "Mutation", "name": "Like",
                  "variables": {"id": "ID!", "tags": "[String!]!", "n": "Int"}, "fields": ["like", "unlike"]}
    assert parse_operation("{ me { id } }") == {"root": "Query", "name": None, "variables": {}, "fields": ["me"]}


@pytest.mark.parametrize("junk", [None, 3, "", "fragment F on U { id }", "query Broken(", ["query"], {"q": 1}])
def test_what_is_not_an_operation_is_not_parsed(junk):
    assert parse_operation(junk) is None


def test_observed_queries_become_lower_confidence_endpoints(tmp_store):
    run = _run_with_queries(
        tmp_store,
        {"query": "query U($id: ID!) { user(id: $id) { name } }", "variables": {"id": "1"}},
        {"query": "query U2($id: ID!, $first: Int) { user(id: $id) { name } users { id } }"},
        [{"query": "mutation M($in: NewUser!) { createUser(input: $in) { id } }"}],  # a batch
    )
    out = analyze_graphql_operations(AnalysisContext(run=run, store=tmp_store))
    assert {e.path_template for e in out.endpoints} == {
        "/graphql#Query.user", "/graphql#Query.users", "/graphql#Mutation.createUser"}
    user = next(e for e in out.endpoints if e.path_template.endswith("Query.user"))
    assert user.confidence == 60 and user.coverage["source"] == "observed"
    assert user.coverage["operation_names"] == ["U", "U2"]
    assert user.request_schema["properties"] == {"id": {"type": "string"}, "first": {"type": "integer"}}
    assert user.request_schema["required"] == ["id"]
    create = next(e for e in out.endpoints if e.path_template.endswith("createUser"))
    assert create.request_schema["properties"]["in"] == {}  # an input type: any value


def test_a_field_introspection_already_described_is_not_repeated(tmp_store):
    run = _run_with_introspection(tmp_store)
    extra = _run_with_queries(tmp_store, {"query": "{ user(id: 1) { id } viewer { id } }"})
    run.artifacts.extend(extra.artifacts)
    out = analyze_graphql_operations(AnalysisContext(run=run, store=tmp_store))
    assert [e.path_template for e in out.endpoints] == ["/graphql#Query.viewer"]


def test_an_introspection_query_or_a_non_graphql_body_is_not_an_operation(tmp_store):
    run = _run_with_queries(tmp_store, {"query": "{ __schema { types { name } } }"}, {"hello": "world"}, "text")
    assert analyze_graphql_operations(AnalysisContext(run=run, store=tmp_store)).endpoints == []


def test_the_arch_pipeline_runs_observed_operations_too(tmp_store):
    run = _run_with_queries(tmp_store, {"query": "{ viewer { id } }"})
    out = run_arch_pipeline(AnalysisContext(run=run, store=tmp_store))
    assert "/graphql#Query.viewer" in {e.path_template for e in out.endpoints}
    assert "graphql_operations" in out.summary
