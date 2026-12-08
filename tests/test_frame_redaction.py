"""Realtime payloads are persisted as shape and protocol, never values (#13)."""

import json
from types import SimpleNamespace

from ov.analysis.arch.realtime import describe_socket
from ov.capture.probes.redaction import redact_frame
from ov.capture.probes.sse import SseProbe
from ov.capture.probes.websocket import WebSocketProbe
from ov.config import OvConfig

SECRET = "sk-live-0123456789"

FRAMES = [
    ("sent", json.dumps({"type": "connection_init", "payload": {"token": SECRET}})),
    ("recv", json.dumps({"type": "connection_ack"})),
    ("sent", f'42["join",{{"auth":"{SECRET}"}}]'),
    ("sent", f'42/admin,7["join","{SECRET}"]'),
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


def _record(*, redact):
    page, socket, store = _Emitter(), _Emitter(), _Store()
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
    shape = describe_socket(recorded)
    assert shape["protocol"] == "graphql-ws"
    assert shape["messages"]["sent"] == ["connection_init", "join"]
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
