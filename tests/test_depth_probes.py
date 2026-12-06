"""WebSocket, storage and perf depth (#13): analyzers over recorded artifacts, no browser, no live site."""

import json

from ov.analysis import ANALYZER_REGISTRY
from ov.analysis.arch.realtime import analyze_realtime, describe_socket, message_name, protocol_of
from ov.analysis.arch.storage import analyze_storage, summarize_storage, value_length
from ov.analysis.context import AnalysisContext
from ov.analysis.ux.perf_timing import analyze_perf_timing, heap_growth, timing_metrics
from ov.base import CaptureRun


def _ctx(store, kind, payloads):
    arts = [store.put_artifact(json.dumps(p).encode(), kind=kind, content_type="application/json") for p in payloads]
    return AnalysisContext(run=CaptureRun(target_url="http://t.example", artifacts=arts), store=store)


def _frames(*pairs):
    return [{"dir": d, "payload": p} for d, p in pairs]


# --- WebSocket -------------------------------------------------------------------------------------------------


GRAPHQL_WS = _frames(("sent", '{"type":"connection_init"}'), ("recv", '{"type":"connection_ack"}'),
                     ("sent", '{"id":"1","type":"subscribe","payload":{"query":"subscription{x}"}}'),
                     ("recv", '{"id":"1","type":"next","payload":{}}'), ("recv", '{"id":"1","type":"next","payload":{}}'))
SOCKET_IO = _frames(("recv", '0{"sid":"abc","pingInterval":25000}'), ("sent", "40"), ("recv", "40{\"sid\":\"z\"}"),
                    ("sent", '42["chat",{"text":"hi"}]'), ("recv", '42["chat",{"text":"yo"}]'), ("recv", "2"))
JSON_RPC = _frames(("sent", '{"jsonrpc":"2.0","id":1,"method":"ticker.subscribe"}'), ("recv", '{"jsonrpc":"2.0","id":1,"result":true}'))


def test_protocols_are_read_from_the_recorded_frames():
    assert protocol_of(GRAPHQL_WS) == "graphql-ws"
    assert protocol_of(SOCKET_IO) == "socket.io"
    assert protocol_of(JSON_RPC) == "json-rpc"
    assert protocol_of(_frames(("recv", "CONNECTED\nversion:1.2"))) == "stomp"
    assert protocol_of(_frames(("recv", '{"price": 1}'))) == "json"
    assert protocol_of(_frames(("recv", "hello"))) == "text"
    assert protocol_of(_frames(("recv", {"binary": True, "len": 9}))) == "binary"
    assert protocol_of([]) == "none"


def test_plain_json_with_a_type_key_is_not_socket_io():
    assert protocol_of(_frames(("recv", '{"type":"tick","n":4}'), ("recv", '{"type":"tick","n":5}'))) == "json"


def test_message_names_come_from_the_usual_keys_and_from_socket_io_events():
    assert message_name('{"event":"price","d":1}') == "price"
    assert message_name('42["chat",{}]') == "chat"
    assert message_name('{"nothing":1}') is None
    assert message_name('{"type": "trunc') is None  # a truncated frame does not parse


def test_a_socket_is_described_by_direction_and_closing():
    shape = describe_socket({"url": "wss://t/ws", "frames": GRAPHQL_WS, "closed": True})
    assert (shape["sent"], shape["received"], shape["closed"]) == (2, 3, True)
    assert shape["messages"]["recv"] == ["next", "connection_ack"]
    assert shape["push_only"] is False
    push = describe_socket({"url": "wss://t/feed", "frames": _frames(("recv", '{"type":"a"}'), ("recv", '{"type":"a"}'))})
    assert push["push_only"] is True and push["closed"] is False


def test_one_arch_fact_per_recorded_socket(tmp_store):
    sockets = [{"url": "wss://t/gql", "frames": GRAPHQL_WS, "closed": True},
               {"url": "wss://t/io", "frames": SOCKET_IO, "closed": False}]
    out = analyze_realtime(_ctx(tmp_store, "websocket", [sockets]))
    assert [f.signal for f in out.findings] == ["arch.realtime.websocket"] * 2
    assert {f.metric_detail["protocol"] for f in out.findings} == {"graphql-ws", "socket.io"}
    assert "still open at capture end" in out.findings[1].observed
    assert out.summary == {"sockets": 2, "protocols": ["graphql-ws", "socket.io"]}
    assert all(f.type == "arch_fact" and f.evidence_refs for f in out.findings)


def test_no_recording_no_findings(tmp_store):
    assert analyze_realtime(_ctx(tmp_store, "websocket", [])).findings == []
    assert analyze_realtime(_ctx(tmp_store, "websocket", [[]])).summary["sockets"] == 0


# --- storage ---------------------------------------------------------------------------------------------------


SNAP = {
    "localStorage": {"theme": "<redacted:4>", "auth_token": "<redacted:180>", "blob": "<redacted:60000>"},
    "sessionStorage": {"cart": "<redacted:12>"},
    "indexedDB": ["firebaseLocalStorageDb", "workbox"],
    "cookies": [
        {"name": "sessionid", "domain": "t.example", "value": "<redacted:32>", "httpOnly": False, "secure": True},
        {"name": "csrftoken", "domain": "t.example", "httpOnly": True, "secure": True},
        {"name": "_ga", "domain": "t.example", "httpOnly": False, "secure": False},
        {"name": "authz", "domain": "t.example", "httpOnly": None, "secure": None},
    ],
}


def test_value_lengths_read_the_redaction_placeholder():
    assert value_length("<redacted:120>") == 120 and value_length("abc") == 3 and value_length(None) == 0


def test_snapshots_merge_into_one_footprint():
    merged = summarize_storage([SNAP, {"localStorage": {"theme": "<redacted:9>"}, "indexedDB": ["workbox", "other"]}])
    assert merged["localStorage"]["theme"] == 9 and merged["indexedDB"] == ["firebaseLocalStorageDb", "other", "workbox"]


def test_the_client_footprint_is_an_arch_fact(tmp_store):
    out = analyze_storage(_ctx(tmp_store, "storage", [SNAP]))
    fact = next(f for f in out.findings if f.signal == "arch.client_state")
    assert fact.type == "arch_fact" and fact.metric_detail["indexedDB"] == ["firebaseLocalStorageDb", "workbox"]
    assert "theme" in fact.metric_detail["localStorage_keys"]
    assert "<redacted" not in fact.observed  # key names, never values


def test_hygiene_risks_are_named_and_unrecorded_flags_are_not_accused(tmp_store):
    out = analyze_storage(_ctx(tmp_store, "storage", [SNAP]))
    risks = {f.signal: f for f in out.findings if f.type == "risk"}
    assert risks["storage.credential_in_web_storage"].metric_detail["keys"] == ["localStorage:auth_token"]
    assert risks["storage.cookie_flags"].metric_detail["cookies"] == ["sessionid"]  # authz has no recorded flags; _ga is not session-like
    assert risks["storage.large_entry"].metric_detail["keys"] == ["localStorage:blob"]
    assert all(f.category == "robustness" and f.needs_human_review for f in risks.values())
    assert set(out.summary["risks"]) == set(risks)


def test_names_that_only_contain_a_credential_word_by_accident_are_not_flagged(tmp_store):
    snap = {"localStorage": {"author": "<redacted:4>", "assessment": "<redacted:4>"}}
    assert [f.signal for f in analyze_storage(_ctx(tmp_store, "storage", [snap])).findings] == ["arch.client_state"]


def test_a_quiet_store_has_no_risks(tmp_store):
    out = analyze_storage(_ctx(tmp_store, "storage", [{"localStorage": {"theme": "<redacted:4>"}, "cookies": []}]))
    assert [f.signal for f in out.findings] == ["arch.client_state"]


# --- perf ------------------------------------------------------------------------------------------------------


def _perf(load=1000, fcp=500, nodes=500, heap=20e6):
    return {"navigation": {"load": load, "ttfb": 100}, "paints": {"first-contentful-paint": fcp},
            "cdp_metrics": {"Nodes": nodes, "JSHeapUsedSize": heap}}


def test_slow_load_big_dom_and_slow_paint_are_findings(tmp_store):
    out = analyze_perf_timing(_ctx(tmp_store, "perf", [_perf(load=6000, fcp=2500, nodes=3000)]))
    assert {f.signal for f in out.findings} == {"perf.load", "perf.fcp", "perf.dom_size"}
    assert next(f for f in out.findings if f.signal == "perf.dom_size").needs_human_review is False
    assert next(f for f in out.findings if f.signal == "perf.load").needs_human_review is True  # initial-load only


def test_a_fast_page_has_no_findings(tmp_store):
    assert analyze_perf_timing(_ctx(tmp_store, "perf", [_perf()])).findings == []


def test_a_load_that_never_fired_is_not_a_zero():
    assert timing_metrics({"navigation": {"load": 0}})["load"] is None


def test_heap_growth_needs_a_series_and_a_real_heap(tmp_store):
    assert heap_growth([20e6, 30e6, 50e6]) == 2.5
    assert heap_growth([1e6, 2e6, 5e6]) is None  # small heap
    assert heap_growth([20e6, 50e6]) is None  # two points are no series
    out = analyze_perf_timing(_ctx(tmp_store, "perf", [_perf(heap=20e6), _perf(heap=30e6), _perf(heap=50e6)]))
    assert [f.signal for f in out.findings] == ["perf.heap_growth"]
    assert out.summary["snapshots"] == 3


def test_the_analyzers_are_registered_and_produce_no_new_shapes():
    for name, lens in (("realtime", "arch"), ("storage", "arch"), ("perf_timing", "ux")):
        assert ANALYZER_REGISTRY.items[name].meta["lens"] == lens
