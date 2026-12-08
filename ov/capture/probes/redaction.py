"""What of a captured payload is persisted when ``redact_values`` is on: its shape, not its values.

- :func:`shape_only` redacts a parsed JSON value; :func:`shape_request_body` does so while keeping a
  GraphQL document (the app's code) with its inline literals removed, which the analyzers read.
- :func:`redact_json_body` shapes an API (XHR/fetch) JSON response; an introspection result is a
  schema, not data, and is kept.
- :func:`redact_frame` does the same for a realtime payload (a WebSocket frame, a Server-Sent-Event's
  data), keeping the protocol it carries: the message name (``type``, ``event``...), the socket.io
  packet type and event name, and the STOMP command, which are the app's vocabulary and what the
  ``realtime`` analyzer reads. A name or key that looks like an identifier or a secret is dropped.
- :func:`redact_event_stream` applies it to each ``data:`` line of a ``text/event-stream`` body.
- :func:`redact_url` keeps a URL's query keys and hash route and drops the values.
- :func:`redact_har` strips a recorded HAR archive of bodies, credentials and frame values.

HTML, script, plain-text and XML bodies, DOM snapshots and screenshots are stored as received.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Any
from urllib.parse import unquote_plus, urlencode, urlsplit, urlunsplit

from ...util import redact_value

#: Headers whose values are credentials.
SENSITIVE_HEADERS = frozenset(
    {
        "cookie",
        "set-cookie",
        "authorization",
        "proxy-authorization",
        "x-api-key",
        "x-auth-token",
    }
)

#: Header names that carry a credential besides :data:`SENSITIVE_HEADERS` (``x-csrf-token``,
#: ``x-goog-api-key``, ``x-amz-security-token``, ``sec-websocket-protocol``...).
_SENSITIVE_HEADER_NAME = re.compile(
    r"auth|token|key|secret|session|csrf|xsrf|signature|credential|sec-websocket-protocol"
)
#: HTTP/2 pseudo-headers kept as they are; ``:path`` holds the query and is redacted as a URL.
_PLAIN_PSEUDO_HEADERS = frozenset({":method", ":scheme", ":status", ":authority"})

#: Headers whose value is, or holds, a URL.
URL_HEADERS = frozenset({"location", "referer", "content-location", "refresh", "link"})
#: The most distinct item shapes kept for one array.
_MAX_SHAPES = 10

#: Keys whose string value names a message, in the order they are tried.
MESSAGE_KEYS = ("type", "event", "action", "op", "method", "cmd")
#: Further top-level keys whose value is protocol, not content.
_PROTOCOL_KEYS = ("jsonrpc",)
#: A name's parts: a part this long, or holding this many digits, reads as an id or a secret.
_MAX_PART, _MAX_PART_DIGITS, _MAX_NAME = 32, 2, 64
_NAME = re.compile(r"[A-Za-z0-9_$.:/\-]+")
_PARTS = re.compile(r"[_.:/\-]+")
#: An engine.io / socket.io packet: type digits, optional namespace and ack id, then JSON.
_PACKET = re.compile(r"\d{1,2}(?:/[^,\[{]*,)?\d*(?=[\[{])")
#: The engine.io control packets that are nothing but their type.
_CONTROL = frozenset({"2", "3", "5", "6", "40", "41"})
_STOMP = re.compile(
    r"(CONNECT|CONNECTED|SEND|SUBSCRIBE|UNSUBSCRIBE|MESSAGE|RECEIPT|ERROR|ACK|NACK|DISCONNECT)\r?\n"
)


def shape_only(obj: Any) -> Any:
    """Type-preserving redaction of a JSON value (keeps shape for schema synthesis).

    Replaces leaf values with type-zero placeholders so GenSON still infers the
    correct schema while no actual value (which may be a secret/PII) is
    persisted. An array keeps its first three items, then each further distinct
    shape, up to a bound.
    """
    if isinstance(obj, dict):
        return {k: shape_only(v) for k, v in obj.items()}
    if isinstance(obj, list):
        shaped = [shape_only(v) for v in obj]
        kept = shaped[:3]
        for item in shaped[3:]:
            if len(kept) < _MAX_SHAPES and item not in kept:
                kept.append(item)
        return kept
    if isinstance(obj, bool):
        return False
    if isinstance(obj, int):
        return 0
    if isinstance(obj, float):
        return 0.0
    if isinstance(obj, str):
        return ""
    return None


#: Inside a GraphQL document: a string (block or plain), a comment, a number, or a stray quote.
_GRAPHQL_LITERALS = re.compile(
    r'''(?P<string>"""(?:\\"""|(?!""")(?!\\""")[\s\S])*""")|(?P<open_block>""")|(?P<plain>"(?:\\.|[^"\\\n])*")'''
    r"""|(?P<comment>#[^\n]*)|(?P<number>(?<![\w$])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(?P<stray>")"""
)
_GRAPHQL_START = re.compile(
    r"(?:\s|#[^\n]*\n)*(?:\{|(?:query|mutation|subscription|fragment)\b[^{]*\{)"
)


def redact_graphql(document: str) -> str:
    """A GraphQL document with its string and number literals emptied and its comments dropped.

    A document whose quoting cannot be read is dropped whole.

    >>> redact_graphql('query { user(email: "a@b.example", age: 41) { id } } # for Ann')
    'query { user(email: "", age: 0) { id } } '
    """
    out, end = [], 0
    for match in _GRAPHQL_LITERALS.finditer(document):
        if match["stray"] or match["open_block"]:
            return ""  # stop at once: rescanning after each one is quadratic
        out.append(document[end : match.start()])
        if match["string"] or match["plain"]:
            out.append('""')
        elif match["number"]:
            out.append("0")
        end = match.end()
    out.append(document[end:])
    redacted = "".join(out)
    return "" if redacted.count("{") != redacted.count("}") else redacted


def shape_request_body(body: Any) -> Any:
    """:func:`shape_only` for a request body, keeping what names a GraphQL operation.

    >>> shape_request_body({"query": "query Me { me { id } }", "variables": {"token": "s3cr3t"}})
    {'query': 'query Me { me { id } }', 'variables': {'token': ''}}
    >>> shape_request_body({"query": "red shoes size 41"})
    {'query': ''}
    """
    if isinstance(body, list):
        return [shape_request_body(item) for item in body[:3]]
    shaped = _drop_data_keys(shape_only(body))
    if isinstance(body, dict):
        query = body.get("query")
        if isinstance(query, str) and _GRAPHQL_START.match(query):
            shaped["query"] = redact_graphql(query)
            if _is_name(body.get("operationName")):
                shaped["operationName"] = body["operationName"]
    return shaped


def _introspected_schema(parsed: Any) -> dict[str, Any] | None:
    data = parsed.get("data", parsed) if isinstance(parsed, dict) else None
    schema = data.get("__schema") if isinstance(data, dict) else None
    return schema if isinstance(schema, dict) else None


def redact_json_body(body: bytes) -> bytes | None:
    """The shape of a JSON response body, or ``None`` when it is not JSON (so nothing is stored).

    A GraphQL introspection result is a schema, not data: its ``__schema`` is kept.

    >>> redact_json_body(b'{"email": "a@b.example", "ids": [1, 2, 3, 4]}')
    b'{"email": "", "ids": [0, 0, 0]}'
    >>> redact_json_body(b")]}' not json") is None
    True
    """
    try:
        parsed = json.loads(body)
        schema = _introspected_schema(parsed)
        if schema is not None:
            return json.dumps({"data": {"__schema": schema}}).encode("utf-8")
        return json.dumps(_drop_data_keys(shape_only(parsed))).encode("utf-8")
    except (ValueError, RecursionError):
        return None


def _is_name(value: Any) -> bool:
    """Whether ``value`` reads as part of an app's vocabulary rather than as data.

    >>> [_is_name(v) for v in ("connection_init", "oauth2.refresh", "sk-live-0123456789", "a@b.example")]
    [True, True, False, False]
    """
    return (
        isinstance(value, str)
        and len(value) <= _MAX_NAME
        and _NAME.fullmatch(value) is not None
        and all(
            len(part) <= _MAX_PART
            and sum(c.isdigit() for c in part) <= _MAX_PART_DIGITS
            for part in _PARTS.split(value)
        )
    )


def _drop_data_keys(obj: Any) -> Any:
    """Replace object keys that read as data (an email, an id) in an already shaped value."""
    if isinstance(obj, dict):
        return {
            (k if _is_name(k) else "<key>"): _drop_data_keys(v) for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_drop_data_keys(v) for v in obj]
    return obj


def _shape_message(parsed: Any, *, is_event: bool) -> Any:
    """:func:`shape_only`, keeping a message's name: a top-level naming key, or a socket.io event."""
    shaped = _drop_data_keys(shape_only(parsed))
    if isinstance(parsed, dict):
        for key in (*MESSAGE_KEYS, *_PROTOCOL_KEYS):
            if _is_name(parsed.get(key)):
                shaped[key] = parsed[key]
    elif is_event and isinstance(parsed, list) and parsed and _is_name(parsed[0]):
        shaped[0] = parsed[0]
    return shaped


def redact_frame(payload: Any) -> Any:
    """``payload`` with its values dropped and its protocol and shape kept; non-text is returned as is.

    A socket.io namespace and ack id are dropped from the packet prefix.

    >>> redact_frame('{"type": "auth", "token": "s3cr3t", "n": 7}')
    '{"type":"auth","token":"","n":0}'
    >>> redact_frame('42/admin,7["chat",{"text":"hello"}]')
    '42["chat",{"text":""}]'
    >>> redact_frame("2"), redact_frame("Bearer abc.def")
    ('2', '<redacted:14>')
    """
    if not isinstance(payload, str) or payload in _CONTROL:
        return payload
    stomp = _STOMP.match(payload)
    if stomp:
        return f"{stomp[1]}\n{redact_value(payload[stomp.end() :])}"
    packet = _PACKET.match(payload)
    prefix = packet[0][:2].rstrip("/") if packet else ""
    body = payload[packet.end() :] if packet else payload
    try:
        shaped = _shape_message(json.loads(body), is_event=prefix == "42")
    except (ValueError, RecursionError):
        return redact_value(payload)
    return prefix + json.dumps(shaped, separators=(",", ":"))


def redact_event_stream(body: bytes) -> bytes:
    """A ``text/event-stream`` body with each event's data shaped and its id dropped.

    >>> redact_event_stream(b'event: token\\nid: abc\\ndata: {"text": "hi"}\\n\\n').decode().split("\\n")[:3]
    ['event: token', 'id: <redacted:3>', 'data: {"text":""}']
    """
    out = []
    for line in body.decode("utf-8", errors="replace").splitlines():
        field, colon, value = line.partition(":")
        value = value.removeprefix(" ")
        if not line:
            out.append(line)
        elif field == "data":
            out.append(f"data: {redact_frame(value)}")
        elif field == "event" and _is_name(value):
            out.append(line)
        else:
            out.append(
                f"{field}: {redact_value(value)}"
                if colon and field
                else redact_value(line)
            )
    return ("\n".join(out) + "\n").encode()


def redact_url(url: str) -> str:
    """``url`` with query keys and named hash routes kept, and everything that reads as a value dropped.

    >>> redact_url("wss://me:pw@x.test/s;jsessionid=A1B2?token=abc&v=")
    'wss://x.test/s?token=%3Credacted%3A3%3E&v='
    >>> redact_url("https://x.test/app#/users/list"), redact_url("https://x.test/cb#access_token=abc")
    ('https://x.test/app#/users/list', 'https://x.test/cb')
    >>> redact_url("https://x.test/r?abc123def#/reset/9f8e7d6c"), redact_url("data:text/plain,hi")
    ('https://x.test/r?%3Credacted%3A9%3E', 'data:<redacted:13>')
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return redact_value(url)
    if parts.scheme == "data":
        return f"data:{redact_value(url[len('data:') :])}"

    def _pair(piece: str) -> str:
        key, equals, value = piece.partition("=")
        if not equals:  # a bare piece is as likely a token as a flag
            return urlencode({"": redact_value(unquote_plus(key))})[1:]
        key = unquote_plus(key)
        value = unquote_plus(value)
        return urlencode(
            {key if _is_name(key) else "<key>": redact_value(value) if value else ""}
        )

    query = "&".join(_pair(piece) for piece in parts.query.split("&") if piece)
    path = "/".join(segment.partition(";")[0] for segment in parts.path.split("/"))
    fragment = parts.fragment
    route = fragment.startswith(("/", "!/")) and all(
        _is_name(segment) for segment in fragment.lstrip("!").split("/") if segment
    )
    netloc = parts.netloc.rpartition("@")[2]
    return urlunsplit((parts.scheme, netloc, path, query, fragment if route else ""))


def redact_header(name: str, value: str) -> str:
    """A header value as it may be persisted: credentials dropped, URLs inside it redacted.

    >>> redact_header("Link", '</p?cursor=abc>; rel="next"')
    '</p?cursor=%3Credacted%3A3%3E>; rel="next"'
    >>> redact_header(":path", "/api/me?token=abc"), redact_header("X-CSRF-Token", "abc")
    ('/api/me?token=%3Credacted%3A3%3E', '<redacted:3>')
    >>> redact_header("Refresh", "0; https://x.test/cb?code=abc&state=s")
    '0; url=https://x.test/cb?code=%3Credacted%3A3%3E&state=%3Credacted%3A1%3E'
    """
    name = name.lower()
    if name == ":path":
        return redact_url(value)
    if name.startswith(":"):
        return value if name in _PLAIN_PSEUDO_HEADERS else redact_value(value)
    if name in SENSITIVE_HEADERS or _SENSITIVE_HEADER_NAME.search(name):
        return redact_value(value)
    if name not in URL_HEADERS:
        return value
    if name == "link":
        return re.sub(r"<([^<>]*)>", lambda m: f"<{redact_url(m[1])}>", value)
    if name == "refresh":
        # "<delay>[;, or space][url=]<target>"; a browser takes whitespace as the separator too
        parts = re.match(r"\s*([0-9.]*)\s*([;,]?)\s*(.*)", value, re.S)
        delay, sep, target = parts.groups()
        target = re.sub(r"(?i)^url\s*=\s*", "", target).strip().strip("'\"")
        if not target:
            return value  # a delay alone
        return f"{delay}{sep or ';'} url={redact_url(target)}"
    return redact_url(value)


def _redact_message(message: dict[str, Any]) -> None:
    """Redact one HAR request or response in place."""
    for header in message.get("headers") or []:
        header["value"] = redact_header(
            str(header.get("name", "")), str(header.get("value", ""))
        )
    for item in message.get("cookies") or []:
        item["value"] = redact_value(item.get("value"))
    for item in (
        message.get("queryString") or []
    ):  # as redact_url: a bare piece is a value
        name, value = str(item.get("name", "")), item.get("value")
        if value:
            item["name"] = name if _is_name(name) else "<key>"
            item["value"] = redact_value(value)
        else:
            item["name"], item["value"] = "", redact_value(name) if name else ""
    for key in ("url", "redirectURL"):
        if message.get(key):
            message[key] = redact_url(message[key])
    message.pop("postData", None)
    content = message.get("content")
    if isinstance(content, dict):
        for key in ("text", "_file", "_sha1", "encoding"):
            content.pop(key, None)


def redact_har(archive: bytes) -> bytes:
    """A zipped HAR with no bodies, no credentials, no query values and only the shape of frames.

    Only the ``.har`` document is kept: every other member of the archive is a body. Raises
    ``ValueError`` when the archive cannot be read, so a caller never stores it unredacted.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            name = next(n for n in source.namelist() if n.endswith(".har"))
            har = json.loads(source.read(name))
    except (zipfile.BadZipFile, StopIteration, KeyError) as error:
        raise ValueError(f"unreadable HAR archive: {error}") from error
    log = har.get("log") or {}
    for page in log.get("pages") or []:
        if str(page.get("title", "")).startswith(("http:", "https:")):
            page["title"] = redact_url(page["title"])
    for entry in log.get("entries") or []:
        for side in ("request", "response"):
            _redact_message(entry.get(side) or {})
        for message in entry.get("_webSocketMessages") or []:
            message["data"] = redact_frame(message.get("data"))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        target.writestr(name, json.dumps(har))
    return out.getvalue()
