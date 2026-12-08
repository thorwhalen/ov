# ov.capture.probes.redaction

What of a captured payload is persisted when `redact_values` is on: its shape, not its values.

- [`shape_only()`](#ov.capture.probes.redaction.shape_only) redacts a parsed JSON value (request bodies).
- [`redact_frame()`](#ov.capture.probes.redaction.redact_frame) does the same for a realtime payload (a WebSocket frame, a Server-Sent-Event’s
  data), keeping the protocol it carries: the message name (`type`, `event`…), the socket.io
  packet type and event name, and the STOMP command, which are the app’s vocabulary and what the
  `realtime` analyzer reads. A name or key that looks like an identifier or a secret is dropped.
- [`redact_event_stream()`](#ov.capture.probes.redaction.redact_event_stream) applies it to each `data:` line of a `text/event-stream` body.
- [`redact_url()`](#ov.capture.probes.redaction.redact_url) keeps a URL’s query keys and drops their values.
- [`redact_har()`](#ov.capture.probes.redaction.redact_har) strips a recorded HAR archive of bodies, credentials and frame values.

JSON *response* bodies are not redacted here: the API analyzers read them.

### Module Attributes

| [`SENSITIVE_HEADERS`](#ov.capture.probes.redaction.SENSITIVE_HEADERS)   | Headers whose values are credentials.                                 |
|----------------------------------------------------------------------|-----------------------------------------------------------------------|
| [`MESSAGE_KEYS`](#ov.capture.probes.redaction.MESSAGE_KEYS)        | Keys whose string value names a message, in the order they are tried. |

### Functions

| [`redact_event_stream`](#ov.capture.probes.redaction.redact_event_stream)(body)   | A `text/event-stream` body with each event's data shaped and its id dropped.                   |
|------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| [`redact_frame`](#ov.capture.probes.redaction.redact_frame)(payload)       | `payload` with its values dropped and its protocol and shape kept; non-text is returned as is. |
| [`redact_har`](#ov.capture.probes.redaction.redact_har)(archive)         | A zipped HAR with no bodies, no credentials, no query values and only the shape of frames.     |
| [`redact_url`](#ov.capture.probes.redaction.redact_url)(url)             | `url` with its query keys kept and their values, and any user:password, dropped.               |
| [`shape_only`](#ov.capture.probes.redaction.shape_only)(obj)             | Type-preserving redaction of a JSON value (keeps shape for schema synthesis).                  |

### ov.capture.probes.redaction.MESSAGE_KEYS *= ('type', 'event', 'action', 'op', 'method', 'cmd')*

Keys whose string value names a message, in the order they are tried.

### ov.capture.probes.redaction.SENSITIVE_HEADERS *= frozenset({'authorization', 'cookie', 'proxy-authorization', 'set-cookie', 'x-api-key', 'x-auth-token'})*

Headers whose values are credentials.

### ov.capture.probes.redaction.redact_event_stream(body)

A `text/event-stream` body with each event’s data shaped and its id dropped.

```pycon
>>> redact_event_stream(b'event: token\nid: abc\ndata: {"text": "hi"}\n\n').decode().split("\n")[:3]
['event: token', 'id: <redacted:3>', 'data: {"text":""}']
```

* **Return type:**
  [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)

### ov.capture.probes.redaction.redact_frame(payload)

`payload` with its values dropped and its protocol and shape kept; non-text is returned as is.

A socket.io namespace and ack id are dropped from the packet prefix.

```pycon
>>> redact_frame('{"type": "auth", "token": "s3cr3t", "n": 7}')
'{"type":"auth","token":"","n":0}'
>>> redact_frame('42/admin,7["chat",{"text":"hello"}]')
'42["chat",{"text":""}]'
>>> redact_frame("2"), redact_frame("Bearer abc.def")
('2', '<redacted:14>')
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ov.capture.probes.redaction.redact_har(archive)

A zipped HAR with no bodies, no credentials, no query values and only the shape of frames.

Only the `.har` document is kept: every other member of the archive is a body. Raises
`ValueError` when the archive cannot be read, so a caller never stores it unredacted.

* **Return type:**
  [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)

### ov.capture.probes.redaction.redact_url(url)

`url` with its query keys kept and their values, and any user:password, dropped.

```pycon
>>> redact_url("wss://me:pw@x.test/s?token=abc&v=")
'wss://x.test/s?token=%3Credacted%3A3%3E&v='
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ov.capture.probes.redaction.shape_only(obj)

Type-preserving redaction of a JSON value (keeps shape for schema synthesis).

Replaces leaf values with type-zero placeholders so GenSON still infers the
correct schema while no actual value (which may be a secret/PII) is
persisted. Arrays are sampled to keep the store bounded.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)
