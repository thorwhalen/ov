"""Realtime payloads are persisted as shape and protocol, never values (#13)."""

import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from ov.analysis.arch.realtime import describe_socket, message_name, protocol_of
from ov.capture.probes.redaction import redact_frame, redact_har
from ov.capture.probes.sse import SseProbe
from ov.capture.probes.websocket import WebSocketProbe
from ov.config import OvConfig

SECRET = "sk-live-0123456789"

FRAMES = [
    ("sent", json.dumps({"type": "connection_init", "payload": {"token": SECRET}})),
    ("recv", json.dumps({"type": "connection_ack"})),
    ("sent", f'42["join",{{"auth":"{SECRET}"}}]'),
    ("sent", f'42/admin,7["join","{SECRET}"]'),
    ("recv", f'431["{SECRET}",{{"ok":true}}]'),
    ("recv", json.dumps({"type": SECRET, "payload": {"a@example.test": 1}})),
    ("sent", f"CONNECT\nlogin:{SECRET}\n\n"),
    ("sent", f"Bearer {SECRET}"),
    ("recv", json.dumps({"type": f"free text {SECRET}"})),
    ("recv", json.dumps([SECRET, SECRET])),
    ("recv", json.dumps(SECRET)),
    ("recv", "123456789012"),
]


class _Emitter:
    def __init__(self, url="wss://example.test/ws"):
        self.url, self.handlers = url, {}

    def on(self, event, handler):
        self.handlers[event] = handler


class _Store:
    def put_artifact(self, data, **meta):
        self.data = json.loads(data)
        return SimpleNamespace(**meta)


def _record(*, redact, url="wss://example.test/ws"):
    page, socket, store = _Emitter(), _Emitter(url), _Store()
    ctx = SimpleNamespace(page=page, store=store, config=OvConfig(redact_values=redact))
    probe = WebSocketProbe()
    probe.attach(ctx)
    page.handlers["websocket"](socket)
    for direction, payload in FRAMES:
        socket.handlers["framesent" if direction == "sent" else "framereceived"](payload)
    probe.finalize(ctx)
    return store.data[0]


def test_no_value_is_persisted_and_the_protocol_still_reads():
    recorded = _record(redact=True)
    assert SECRET not in json.dumps(recorded)
    assert "123456789012" not in json.dumps(recorded)
    assert "a@example.test" not in json.dumps(recorded)
    shape = describe_socket(recorded)
    assert shape["protocol"] == "graphql-ws"
    assert sorted(shape["messages"]["sent"]) == ["connection_init", "join"]
    assert shape["messages"]["recv"] == ["connection_ack"]


def test_redaction_off_keeps_the_frames_verbatim():
    assert [f["payload"] for f in _record(redact=False)["frames"]] == [p for _, p in FRAMES]


def test_binary_and_control_frames_pass_through():
    assert redact_frame(b"\x00\x01") == b"\x00\x01"
    assert [redact_frame(p) for p in ("2", "3", "40")] == ["2", "3", "40"]


def test_sse_data_is_shaped():
    probe, store = SseProbe(), _Store()
    probe.frames.append({"eventName": "update", "data": json.dumps({"email": "a@example.test"})})
    probe.finalize(SimpleNamespace(store=store, config=OvConfig()))
    assert store.data == [{"eventName": "update", "data": '{"email":""}'}]


@pytest.mark.parametrize("payload", [
    '{"type": "connection_init"}',
    '0{"sid":"abc","pingInterval":25000}',
    '42["chat",{"a":1}]',
    '{"jsonrpc": "2.0", "method": "ping", "params": {"x": 1}}',
    'MESSAGE\ndestination:/q\n\nbody',
    '{"type": "Chat Message", "event": "msg"}',
    'plain words',
])
def test_redaction_does_not_change_the_protocol_read(payload):
    raw = [{"dir": "sent", "payload": payload}]
    redacted = [{"dir": "sent", "payload": redact_frame(payload)}]
    assert protocol_of(redacted) == protocol_of(raw)
    if "Chat Message" not in payload:
        assert message_name(redacted[0]["payload"]) == message_name(payload)
    else:
        assert message_name(redacted[0]["payload"]) == "msg"


def test_socket_url_query_values_are_dropped():
    assert SECRET not in _record(redact=True, url=f"wss://x.test/ws?token={SECRET}")["url"]


def test_the_har_keeps_no_body_credential_or_frame_value():
    har = {"log": {"entries": [{
        "request": {"url": f"https://x.test/a?key={SECRET}", "headers": [{"name": "Authorization", "value": SECRET}],
                    "cookies": [{"name": "s", "value": SECRET}], "queryString": [{"name": "key", "value": SECRET}],
                    "postData": {"text": SECRET}},
        "response": {"headers": [{"name": "set-cookie", "value": SECRET}], "content": {"text": SECRET, "size": 3}},
        "_webSocketMessages": [{"type": "send", "data": json.dumps({"type": "auth", "token": SECRET})}],
    }]}}
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("har.har", json.dumps(har))
        z.writestr("body.bin", SECRET)
    with zipfile.ZipFile(io.BytesIO(redact_har(archive.getvalue()))) as z:
        assert z.namelist() == ["har.har"]
        assert SECRET not in z.read("har.har").decode()
    with pytest.raises(ValueError):
        redact_har(b"not a zip")


def _har_text(entry):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("har.har", json.dumps({"log": {"entries": [entry]}}))
    with zipfile.ZipFile(io.BytesIO(redact_har(archive.getvalue()))) as z:
        return z.read("har.har").decode()


def test_http2_pseudo_headers_and_bare_query_pieces_keep_no_value():
    text = _har_text({"request": {
        "url": f"https://x.test/api?{SECRET}",
        "headers": [{"name": ":path", "value": f"/api/me?token={SECRET}"},
                    {"name": ":method", "value": "GET"},
                    {"name": "x-csrf-token", "value": SECRET},
                    {"name": "Sec-WebSocket-Protocol", "value": f"bearer, {SECRET}"}],
        "queryString": [{"name": SECRET, "value": ""}, {"name": "a@b.example", "value": "1"}],
    }})
    assert SECRET not in text and "a@b.example" not in text
    assert '"GET"' in text and "/api/me?token=" in text
