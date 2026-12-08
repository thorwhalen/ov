"""What of a captured payload is persisted when ``redact_values`` is on: its shape, not its values.

:func:`shape_only` redacts a parsed JSON value (request bodies). :func:`redact_frame` does the same
for a realtime payload (a WebSocket frame, a Server-Sent-Event's data), which arrives as text and
carries the protocol in it: the message name (``type``, ``event``...), the socket.io packet prefix
and event name, and the STOMP command are kept, because they are the app's vocabulary and what the
``realtime`` analyzer reads; every other value is dropped. Object keys are kept, as for request
bodies, so a payload keyed by user data keeps those keys.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ...util import redact_value

#: Keys whose string value names a message, in the order they are tried.
MESSAGE_KEYS = ("type", "event", "action", "op", "method", "cmd")
#: Further top-level keys whose value is protocol, not content.
_PROTOCOL_KEYS = ("jsonrpc",)
#: A value kept as a name: short and identifier-like. Anything else is content.
_NAME = re.compile(r"[\w.:/\-]{1,64}")
#: An engine.io / socket.io packet: type digits, optional namespace and ack id, then JSON.
_PACKET = re.compile(r"(\d{1,2}(?:/[\w\-/]*,)?\d*)(?=[\[{])")
#: A bare engine.io control packet (ping, pong, upgrade, ``40`` connect).
_CONTROL = re.compile(r"\d{1,2}")
_STOMP = re.compile(
    r"(CONNECT|CONNECTED|SEND|SUBSCRIBE|UNSUBSCRIBE|MESSAGE|RECEIPT|ERROR|ACK|NACK|DISCONNECT)\r?\n"
)


def shape_only(obj: Any) -> Any:
    """Type-preserving redaction of a JSON value (keeps shape for schema synthesis).

    Replaces leaf values with type-zero placeholders so GenSON still infers the
    correct schema while no actual value (which may be a secret/PII) is
    persisted. Arrays are sampled to keep the store bounded.
    """
    if isinstance(obj, dict):
        return {k: shape_only(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [shape_only(v) for v in obj[:3]]
    if isinstance(obj, bool):
        return False
    if isinstance(obj, int):
        return 0
    if isinstance(obj, float):
        return 0.0
    if isinstance(obj, str):
        return ""
    return None


def _is_name(value: Any) -> bool:
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def _shape_message(parsed: Any, *, event_first: bool) -> Any:
    """:func:`shape_only`, keeping a message's name: a top-level naming key, or a socket.io event."""
    shaped = shape_only(parsed)
    if isinstance(parsed, dict):
        for key in (*MESSAGE_KEYS, *_PROTOCOL_KEYS):
            if _is_name(parsed.get(key)):
                shaped[key] = parsed[key]
    elif event_first and isinstance(parsed, list) and parsed and _is_name(parsed[0]):
        shaped[0] = parsed[0]
    return shaped


def redact_frame(payload: Any) -> Any:
    """``payload`` with its values dropped and its protocol and shape kept; non-text is returned as is.

    >>> redact_frame('{"type": "auth", "token": "s3cr3t", "n": 7}')
    '{"type":"auth","token":"","n":0}'
    >>> redact_frame('42["chat",{"text":"hello"}]')
    '42["chat",{"text":""}]'
    >>> redact_frame("2"), redact_frame("Bearer abc.def")
    ('2', '<redacted:14>')
    """
    if not isinstance(payload, str) or _CONTROL.fullmatch(payload):
        return payload
    stomp = _STOMP.match(payload)
    if stomp:
        return f"{stomp[1]}\n{redact_value(payload[stomp.end():])}"
    packet = _PACKET.match(payload)
    prefix = packet[1] if packet else ""
    try:
        shaped = _shape_message(
            json.loads(payload[len(prefix) :]), event_first=bool(prefix)
        )
    except (ValueError, RecursionError):
        return redact_value(payload)
    return prefix + json.dumps(shaped, separators=(",", ":"))
