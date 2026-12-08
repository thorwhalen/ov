"""Recorded URLs and API bodies under ``redact_values``: shape kept, values dropped, analyzers still fed (#29)."""

import json
from types import SimpleNamespace

from ov.analysis.arch.graphql import parse_operation
from ov.capture.probes import ProbeContext
from ov.capture.probes.network import NetworkProbe
from ov.capture.probes.redaction import (
    redact_graphql,
    redact_header,
    redact_json_body,
    shape_only,
    shape_request_body,
)
from ov.config import OvConfig

SECRET = "sk-live-0123456789"
QUERY = 'query Find($id: ID!) { user(id: $id, hint: "%s") { name } }' % SECRET


class _Store:
    def __init__(self):
        self.bodies = []

    def put_artifact(self, data, **meta):
        self.bodies.append((data, meta))
        return SimpleNamespace(artifact_id=f"a{len(self.bodies)}", **meta)


def _record(*, redact, content_type, body, resource_type="fetch", post=None):
    store = _Store()
    ctx = ProbeContext(store=store, run=None, config=OvConfig(redact_values=redact))
    probe = NetworkProbe()
    probe.attach(ctx)
    request = SimpleNamespace(method="POST", resource_type=resource_type, headers={}, post_data=post)
    probe._on_response(SimpleNamespace(
        url=f"https://x.test/api?token={SECRET}", status=200, request=request,
        headers={"content-type": content_type}, body=lambda: body,
    ))
    return probe.records[0], store.bodies


def test_url_values_and_api_json_values_are_not_persisted():
    record, bodies = _record(redact=True, content_type="application/json", body=json.dumps({"key": SECRET}).encode(),
                             post=json.dumps({"query": QUERY, "variables": {"id": SECRET}}))
    stored = json.dumps(record) + "".join(d.decode() + json.dumps(m) for d, m in bodies)
    assert SECRET not in stored
    assert record["url"].startswith("https://x.test/api?token=")
    assert json.loads(bodies[0][0]) == {"key": ""}
    operation = parse_operation(record["request_body"]["query"])
    assert operation["fields"] == ["user"] and operation["name"] == "Find"


def test_redaction_off_keeps_everything():
    body = json.dumps({"key": SECRET}).encode()
    record, bodies = _record(redact=False, content_type="application/json", body=body)
    assert SECRET in record["url"] and bodies[0][0] == body


def test_served_documents_and_scripts_are_kept():
    for content_type, resource_type in (("text/html", "document"), ("application/javascript", "script"),
                                        ("application/json", "other")):
        _, bodies = _record(redact=True, content_type=content_type, body=b'{"a": "x"}', resource_type=resource_type)
        assert bodies[0][0] == b'{"a": "x"}'


def test_unparseable_api_json_is_not_stored():
    record, bodies = _record(redact=True, content_type="application/json", body=SECRET.encode())
    assert bodies == [] and record["body_redacted"] == "not JSON" and record["body_artifact_id"] is None


def test_an_introspection_result_is_a_schema_and_is_kept():
    body = json.dumps({"data": {"__schema": {"queryType": {"name": "Query"}, "types": []}}}).encode()
    assert json.loads(redact_json_body(body)) == json.loads(body)


def test_graphql_literals():
    assert SECRET not in redact_graphql(f'{{ a(b: """{SECRET}""", c: "x\\"{SECRET}") }}')
    assert redact_graphql(f'{{ a(b: "{SECRET}) }}') == ""
    assert shape_request_body([{"query": "{ __schema { types { name } } }"}])[0]["query"].count("__schema") == 1


def test_api_values_are_dropped_whatever_the_content_type_says():
    for content_type in ("text/plain", "text/html", "application/xml"):
        _, bodies = _record(redact=True, content_type=content_type, body=json.dumps({"e": SECRET}).encode())
        assert all(SECRET.encode() not in data for data, _ in bodies)
    _, bodies = _record(redact=True, content_type="text/html", body=f"<p>{SECRET}</p>".encode())
    assert bodies == []


def test_url_bearing_headers_are_redacted():
    headers = {"referer": f"https://x.test/?code={SECRET}", "location": f"/p?code={SECRET}",
               "link": f"</a?cursor={SECRET}>; rel=next", "refresh": f"0; url=/b?t={SECRET}"}
    assert all(SECRET not in redact_header(k, v) for k, v in headers.items())


def test_every_item_shape_of_an_array_survives():
    assert shape_only([{"a": 1}, {"a": 2}, {"a": 3}, {"a": 4, "b": "x"}]) == [{"a": 0}, {"a": 0}, {"a": 0}, {"a": 0, "b": ""}]


def test_an_unterminated_block_string_drops_the_document():
    assert redact_graphql(f'{{ a(b: """x\\""" {SECRET}) }}') == ""


def test_json_labelled_as_javascript_is_shaped():
    from ov.capture.probes.network import _redacted_body

    body = json.dumps({"token": SECRET}).encode()
    assert SECRET.encode() not in _redacted_body(body, "text/javascript", "fetch", "https://x.test/api")
    script = b"function f(){return 1}"
    assert _redacted_body(script, "text/javascript", "fetch", "https://x.test/a.js") == script


def test_data_like_object_keys_are_dropped():
    shaped = json.loads(redact_json_body(json.dumps({"byEmail": {"a@b.example": 1}, SECRET: 2}).encode()))
    assert shaped == {"byEmail": {"<key>": 0}, "<key>": 0}
    assert "a@b.example" not in json.dumps(shape_request_body({"q": {"a@b.example": 1}}))


def test_hostile_inputs_are_linear():
    import time

    start = time.perf_counter()
    assert redact_graphql("{ " + '"""\\' * 40_000) == ""
    redact_header("Link", "<" * 200_000)
    assert time.perf_counter() - start < 2


def test_a_refresh_url_without_url_equals_is_redacted():
    assert SECRET not in redact_header("Refresh", f"0; https://x.test/cb?code={SECRET}&state=s")
    assert SECRET not in redact_header("Refresh", f"5;URL='https://x.test/cb?code={SECRET}'")


def test_a_refresh_with_whitespace_or_no_delay_is_redacted():
    for value in (f"0 url=https://x.test/cb?code={SECRET}", f"0.5 URL=https://x.test/?code={SECRET}",
                  f"url=https://x.test/?code={SECRET}"):
        assert SECRET not in redact_header("Refresh", value), value
    assert redact_header("Refresh", "5") == "5"


def test_a_fetched_source_map_is_kept_whole():
    from ov.capture.probes.network import _redacted_body

    sourcemap = json.dumps({"version": 3, "sources": ["a.ts"], "sourcesContent": ["const a = 1"]}).encode()
    assert _redacted_body(sourcemap, "application/json", "fetch", "https://x.test/app.js.map?v=2") == sourcemap
