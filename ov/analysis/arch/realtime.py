"""WebSocket shape synthesis: recorded frames -> ``arch_fact`` findings (#13).

The ``websocket`` probe records each socket's URL, its sent/received frames and
whether it closed. This analyzer reads that recording (no live socket) and says
what the realtime layer *is*: the wire protocol (``graphql-ws``, ``socket.io``,
JSON-RPC, STOMP, plain JSON or binary), the message vocabulary (the values of a
frame's ``type`` / ``event`` / ``action`` / ``op`` / ``method`` key) per direction
and the traffic shape. One ``arch_fact`` per socket; no new shapes (it is a
:class:`~ov.base.Finding`, its details in ``metric_detail``).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any, Iterable

from ...base import Finding
from .. import register_analyzer
from ..context import AnalysisContext, AnalyzerOutput

#: Keys whose string value names a message, in the order they are tried.
MESSAGE_KEYS = ("type", "event", "action", "op", "method", "cmd")
#: Message names that identify a protocol, when a frame carries one.
GRAPHQL_WS_HANDSHAKE = frozenset({"connection_init", "connection_ack"})
#: An engine.io open packet (``0{"sid":...}``) or a socket.io message packet (``40``, ``42["event",...]``).
_SOCKET_IO = re.compile(r'^(0\{.*"sid"|4[0-3]\d*(,|[\[{]|$))')
#: Most distinct message names listed per direction.
MAX_NAMES = 20
#: Confidence of a protocol read from the frames themselves.
PROTOCOL_CONFIDENCE = 0.7

_PROTOCOLS = (
    "graphql-ws",
    "socket.io",
    "json-rpc",
    "stomp",
    "json",
    "text",
    "binary",
    "none",
)


def _json(payload: Any) -> Any:
    """The JSON a text payload holds, else ``None`` (a truncated payload does not parse)."""
    if not isinstance(payload, str):
        return None
    try:
        return json.loads(payload)
    except ValueError:
        return None


def message_name(payload: Any) -> str | None:
    """The name a frame's payload gives its message, if any (pure).

    >>> message_name('{"type": "subscribe", "id": "1"}')
    'subscribe'
    >>> message_name('42["chat",{"a":1}]')
    'chat'
    >>> message_name("plain text") is None
    True
    """
    if (
        isinstance(payload, str)
        and payload[:2] in {"42", "43"}
        and payload[2:3] in "[{"
    ):
        parsed = _json(payload[2:])  # socket.io event: 42["name", ...]
        return str(parsed[0]) if isinstance(parsed, list) and parsed else None
    parsed = _json(payload)
    if isinstance(parsed, dict):
        for key in MESSAGE_KEYS:
            if isinstance(parsed.get(key), str):
                return parsed[key]
    return None


def protocol_of(frames: Iterable[dict[str, Any]]) -> str:
    """The wire protocol the frames speak (pure); one of :data:`_PROTOCOLS`.

    >>> protocol_of([{"dir": "sent", "payload": '{"type": "connection_init"}'}])
    'graphql-ws'
    >>> protocol_of([{"dir": "recv", "payload": '0{"sid":"x","pingInterval":25000}'}])
    'socket.io'
    >>> protocol_of([{"dir": "sent", "payload": '{"jsonrpc": "2.0", "method": "ping"}'}])
    'json-rpc'
    >>> protocol_of([{"dir": "recv", "payload": {"binary": True, "len": 4}}])
    'binary'
    >>> protocol_of([])
    'none'
    """
    payloads = [f.get("payload") for f in frames]
    if not payloads:
        return "none"
    texts = [p for p in payloads if isinstance(p, str)]
    if not texts:
        return "binary"
    names = {message_name(p) for p in texts}
    if names & GRAPHQL_WS_HANDSHAKE:
        return "graphql-ws"
    if any(_SOCKET_IO.match(p) for p in texts):
        return "socket.io"
    if any(isinstance(_json(p), dict) and _json(p).get("jsonrpc") for p in texts):
        return "json-rpc"
    if any(
        p.startswith(("CONNECT", "CONNECTED", "SUBSCRIBE", "MESSAGE", "SEND"))
        for p in texts
    ):
        return "stomp"
    return "json" if any(_json(p) is not None for p in texts) else "text"


def describe_socket(socket: dict[str, Any]) -> dict[str, Any]:
    """The shape of one recorded socket (pure): protocol, per-direction counts and message names."""
    frames = list(socket.get("frames") or [])
    by_dir = {d: [f for f in frames if f.get("dir") == d] for d in ("sent", "recv")}
    names = {
        d: [
            n
            for n, _ in Counter(
                filter(None, (message_name(f.get("payload")) for f in fs))
            ).most_common(MAX_NAMES)
        ]
        for d, fs in by_dir.items()
    }
    return {
        "url": socket.get("url"),
        "protocol": protocol_of(frames),
        "sent": len(by_dir["sent"]),
        "received": len(by_dir["recv"]),
        "closed": bool(socket.get("closed")),
        "messages": names,
        "push_only": bool(by_dir["recv"]) and len(by_dir["sent"]) <= 1,
    }


@register_analyzer(
    "realtime", lens="arch", requires=("websocket",), produces=("findings",)
)
def analyze_realtime(ctx: AnalysisContext) -> AnalyzerOutput:
    """One ``arch_fact`` per recorded WebSocket: what protocol it speaks and what it says."""
    out = AnalyzerOutput()
    refs = [a.artifact_id for a in ctx.artifacts("websocket")[:1]]
    shapes = [
        describe_socket(s)
        for recording in ctx.jsons("websocket")
        if isinstance(recording, list)
        for s in recording
        if isinstance(s, dict)
    ]
    for shape in shapes:
        said = sorted({*shape["messages"]["sent"], *shape["messages"]["recv"]})
        out.findings.append(
            Finding(
                type="arch_fact",
                signal="arch.realtime.websocket",
                category="architecture",
                title=f"WebSocket {shape['url']}: {shape['protocol']}, "
                f"{shape['sent']} sent / {shape['received']} received",
                evidence_refs=refs or ["websocket"],
                observed=f"protocol {shape['protocol']}; messages: {', '.join(said[:MAX_NAMES]) or 'unnamed'}"
                + ("; server push only" if shape["push_only"] else "")
                + ("" if shape["closed"] else "; still open at capture end"),
                metric_detail=shape,
                source_layer="deterministic",
                confidence=PROTOCOL_CONFIDENCE
                if shape["protocol"] not in {"none", "text"}
                else 0.4,
            )
        )
    out.summary = {
        "sockets": len(shapes),
        "protocols": sorted({s["protocol"] for s in shapes}),
    }
    return out
