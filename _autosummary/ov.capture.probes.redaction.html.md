# ov.capture.probes.redaction

What of a captured payload is persisted when `redact_values` is on: its shape, not its values.

- [`shape_only()`](#ov.capture.probes.redaction.shape_only) redacts a parsed JSON value; [`shape_request_body()`](#ov.capture.probes.redaction.shape_request_body) does so while keeping a
  GraphQL document (the app’s code) with its inline literals removed, which the analyzers read.
- [`redact_json_body()`](#ov.capture.probes.redaction.redact_json_body) shapes an API (XHR/fetch) JSON response; an introspection result is a
  schema, not data, and is kept.
- [`redact_frame()`](#ov.capture.probes.redaction.redact_frame) does the same for a realtime payload (a WebSocket frame, a Server-Sent-Event’s
  data), keeping the protocol it carries: the message name (`type`, `event`…), the socket.io
  packet type and event name, and the STOMP command, which are the app’s vocabulary and what the
  `realtime` analyzer reads. A name or key that looks like an identifier or a secret is dropped.
- [`redact_event_stream()`](#ov.capture.probes.redaction.redact_event_stream) applies it to each `data:` line of a `text/event-stream` body.
- [`redact_url()`](#ov.capture.probes.redaction.redact_url) keeps a URL’s query keys and hash route and drops the values.
- [`redact_har()`](#ov.capture.probes.redaction.redact_har) strips a recorded HAR archive of bodies, credentials and frame values.

HTML, script, plain-text and XML bodies, DOM snapshots and screenshots are stored as received.

### Module Attributes

| [`SENSITIVE_HEADERS`](#ov.capture.probes.redaction.SENSITIVE_HEADERS)   | Headers whose values are credentials.                                 |
|----------------------------------------------------------------------|-----------------------------------------------------------------------|
| [`URL_HEADERS`](#ov.capture.probes.redaction.URL_HEADERS)         | Headers whose value is, or holds, a URL.                              |
| [`MESSAGE_KEYS`](#ov.capture.probes.redaction.MESSAGE_KEYS)        | Keys whose string value names a message, in the order they are tried. |

### Functions

| [`redact_event_stream`](#ov.capture.probes.redaction.redact_event_stream)(body)   | A `text/event-stream` body with each event's data shaped and its id dropped.                                              |
|------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------|
| [`redact_frame`](#ov.capture.probes.redaction.redact_frame)(payload)       | `payload` with its values dropped and its protocol and shape kept; non-text is returned as is.                            |
| [`redact_graphql`](#ov.capture.probes.redaction.redact_graphql)(document)    | A GraphQL document with its string and number literals emptied and its comments dropped.                                  |
| [`redact_har`](#ov.capture.probes.redaction.redact_har)(archive)         | A zipped HAR with no bodies, no credentials, no query values and only the shape of frames.                                |
| [`redact_header`](#ov.capture.probes.redaction.redact_header)(name, value)  | A header value as it may be persisted: credentials dropped, URLs inside it redacted.                                      |
| [`redact_json_body`](#ov.capture.probes.redaction.redact_json_body)(body)      | The shape of a JSON response body, or `None` when it is not JSON (so nothing is stored).                                  |
| [`redact_url`](#ov.capture.probes.redaction.redact_url)(url)             | `url` with query keys and named hash routes kept, and everything that reads as a value dropped.                           |
| [`shape_only`](#ov.capture.probes.redaction.shape_only)(obj)             | Type-preserving redaction of a JSON value (keeps shape for schema synthesis).                                             |
| [`shape_request_body`](#ov.capture.probes.redaction.shape_request_body)(body)    | [`shape_only()`](#ov.capture.probes.redaction.shape_only) for a request body, keeping what names a GraphQL operation. |

### ov.capture.probes.redaction.MESSAGE_KEYS *= ('type', 'event', 'action', 'op', 'method', 'cmd')*

Keys whose string value names a message, in the order they are tried.

### ov.capture.probes.redaction.SENSITIVE_HEADERS *= frozenset({'authorization', 'cookie', 'proxy-authorization', 'set-cookie', 'x-api-key', 'x-auth-token'})*

Headers whose values are credentials.

### ov.capture.probes.redaction.URL_HEADERS *= frozenset({'content-location', 'link', 'location', 'referer', 'refresh'})*

Headers whose value is, or holds, a URL.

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

### ov.capture.probes.redaction.redact_graphql(document)

A GraphQL document with its string and number literals emptied and its comments dropped.

A document whose quoting cannot be read is dropped whole.

```pycon
>>> redact_graphql('query { user(email: "a@b.example", age: 41) { id } } # for Ann')
'query { user(email: "", age: 0) { id } } '
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ov.capture.probes.redaction.redact_har(archive)

A zipped HAR with no bodies, no credentials, no query values and only the shape of frames.

Only the `.har` document is kept: every other member of the archive is a body. Raises
`ValueError` when the archive cannot be read, so a caller never stores it unredacted.

* **Return type:**
  [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)

### ov.capture.probes.redaction.redact_header(name, value)

A header value as it may be persisted: credentials dropped, URLs inside it redacted.

```pycon
>>> redact_header("Link", '</p?cursor=abc>; rel="next"')
'</p?cursor=%3Credacted%3A3%3E>; rel="next"'
>>> redact_header(":path", "/api/me?token=abc"), redact_header("X-CSRF-Token", "abc")
('/api/me?token=%3Credacted%3A3%3E', '<redacted:3>')
>>> redact_header("Refresh", "0; https://x.test/cb?code=abc&state=s")
'0; url=https://x.test/cb?code=%3Credacted%3A3%3E&state=%3Credacted%3A1%3E'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ov.capture.probes.redaction.redact_json_body(body)

The shape of a JSON response body, or `None` when it is not JSON (so nothing is stored).

A GraphQL introspection result is a schema, not data: its `__schema` is kept.

```pycon
>>> redact_json_body(b'{"email": "a@b.example", "ids": [1, 2, 3, 4]}')
b'{"email": "", "ids": [0, 0, 0]}'
>>> redact_json_body(b")]}' not json") is None
True
```

* **Return type:**
  [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ov.capture.probes.redaction.redact_url(url)

`url` with query keys and named hash routes kept, and everything that reads as a value dropped.

```pycon
>>> redact_url("wss://me:pw@x.test/s;jsessionid=A1B2?token=abc&v=")
'wss://x.test/s?token=%3Credacted%3A3%3E&v='
>>> redact_url("https://x.test/app#/users/list"), redact_url("https://x.test/cb#access_token=abc")
('https://x.test/app#/users/list', 'https://x.test/cb')
>>> redact_url("https://x.test/r?abc123def#/reset/9f8e7d6c"), redact_url("data:text/plain,hi")
('https://x.test/r?%3Credacted%3A9%3E', 'data:<redacted:13>')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ov.capture.probes.redaction.shape_only(obj)

Type-preserving redaction of a JSON value (keeps shape for schema synthesis).

Replaces leaf values with type-zero placeholders so GenSON still infers the
correct schema while no actual value (which may be a secret/PII) is
persisted. An array keeps its first three items, then each further distinct
shape, up to a bound.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ov.capture.probes.redaction.shape_request_body(body)

[`shape_only()`](#ov.capture.probes.redaction.shape_only) for a request body, keeping what names a GraphQL operation.

```pycon
>>> shape_request_body({"query": "query Me { me { id } }", "variables": {"token": "s3cr3t"}})
{'query': 'query Me { me { id } }', 'variables': {'token': ''}}
>>> shape_request_body({"query": "red shoes size 41"})
{'query': ''}
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)
