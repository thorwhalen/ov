# ov.analysis.arch.realtime

WebSocket shape synthesis: recorded frames -> `arch_fact` findings (#13).

The `websocket` probe records each socket’s URL, its sent/received frames and
whether it closed. This analyzer reads that recording (no live socket) and says
what the realtime layer *is*: the wire protocol (`graphql-ws`, `socket.io`,
JSON-RPC, STOMP, plain JSON or binary), the message vocabulary (the values of a
frame’s `type` / `event` / `action` / `op` / `method` key) per direction
and the traffic shape. One `arch_fact` per socket; no new shapes (it is a
[`Finding`](ov.base.html.md#ov.base.Finding), its details in `metric_detail`).

### Module Attributes

| [`MESSAGE_KEYS`](#ov.analysis.arch.realtime.MESSAGE_KEYS)         | Keys whose string value names a message, in the order they are tried.   |
|-----------------------------------------------------------------------|-------------------------------------------------------------------------|
| [`GRAPHQL_WS_HANDSHAKE`](#ov.analysis.arch.realtime.GRAPHQL_WS_HANDSHAKE) | Message names that identify a protocol, when a frame carries one.       |
| [`MAX_NAMES`](#ov.analysis.arch.realtime.MAX_NAMES)            | Most distinct message names listed per direction.                       |
| [`PROTOCOL_CONFIDENCE`](#ov.analysis.arch.realtime.PROTOCOL_CONFIDENCE)  | Confidence of a protocol read from the frames themselves.               |

### Functions

| [`analyze_realtime`](#ov.analysis.arch.realtime.analyze_realtime)(ctx)   | One `arch_fact` per recorded WebSocket: what protocol it speaks and what it says.          |
|--------------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| [`describe_socket`](#ov.analysis.arch.realtime.describe_socket)(socket) | The shape of one recorded socket (pure): protocol, per-direction counts and message names. |
| [`message_name`](#ov.analysis.arch.realtime.message_name)(payload)   | The name a frame's payload gives its message, if any (pure).                               |
| [`protocol_of`](#ov.analysis.arch.realtime.protocol_of)(frames)     | The wire protocol the frames speak (pure); one of `_PROTOCOLS`.                            |

### ov.analysis.arch.realtime.GRAPHQL_WS_HANDSHAKE *= frozenset({'connection_ack', 'connection_init'})*

Message names that identify a protocol, when a frame carries one.

### ov.analysis.arch.realtime.MAX_NAMES *= 20*

Most distinct message names listed per direction.

### ov.analysis.arch.realtime.MESSAGE_KEYS *= ('type', 'event', 'action', 'op', 'method', 'cmd')*

Keys whose string value names a message, in the order they are tried.

### ov.analysis.arch.realtime.PROTOCOL_CONFIDENCE *= 0.7*

Confidence of a protocol read from the frames themselves.

### ov.analysis.arch.realtime.analyze_realtime(ctx)

One `arch_fact` per recorded WebSocket: what protocol it speaks and what it says.

* **Return type:**
  [`AnalyzerOutput`](ov.analysis.context.html.md#ov.analysis.context.AnalyzerOutput)

### ov.analysis.arch.realtime.describe_socket(socket)

The shape of one recorded socket (pure): protocol, per-direction counts and message names.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ov.analysis.arch.realtime.message_name(payload)

The name a frame’s payload gives its message, if any (pure).

```pycon
>>> message_name('{"type": "subscribe", "id": "1"}')
'subscribe'
>>> message_name('42["chat",{"a":1}]')
'chat'
>>> message_name("plain text") is None
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ov.analysis.arch.realtime.protocol_of(frames)

The wire protocol the frames speak (pure); one of `_PROTOCOLS`.

```pycon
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
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
