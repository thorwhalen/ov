# ov.analysis.arch.storage

Client-state analysis: recorded `storage` snapshots -> architecture and robustness findings (#13).

The `storage` probe keeps the *shape* of client state (key names, value lengths,
cookie flags, IndexedDB names, object stores and record counts; values are redacted by default). This analyzer reads
those recordings (no browser) and emits, as plain :class:

```
`
```

~ov.base.Finding\`s:

- one `arch_fact` (`arch.client_state`): what the app keeps on the client;
- `risk` findings (category `robustness`): credential-looking keys in web storage
  (readable by any script on the page), session-looking cookies without `HttpOnly`
  or `Secure`, and oversized entries.

A cookie flag that was not recorded (`None`) is never reported as missing.

### Module Attributes

| [`SENSITIVE_NAME`](#ov.analysis.arch.storage.SENSITIVE_NAME)    | Names that suggest a credential or session (matched case-insensitively against a key or cookie name).   |
|--------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------|
| [`LARGE_ENTRY_CHARS`](#ov.analysis.arch.storage.LARGE_ENTRY_CHARS) | storage is synchronous and capped.                                                                      |
| [`MAX_NAMES`](#ov.analysis.arch.storage.MAX_NAMES)         | Most names listed in a finding's text.                                                                  |

### Functions

| [`analyze_storage`](#ov.analysis.arch.storage.analyze_storage)(ctx)         | Client-state footprint plus the hygiene risks a recorded snapshot can show.       |
|-------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`summarize_storage`](#ov.analysis.arch.storage.summarize_storage)(snapshots) | Merge storage snapshots (one per captured state) into one footprint (pure).       |
| [`value_length`](#ov.analysis.arch.storage.value_length)(value)          | The length of a stored value, reading a `<redacted:N>` placeholder as `N` (pure). |

### ov.analysis.arch.storage.LARGE_ENTRY_CHARS *= 50000*

storage is synchronous and capped.

* **Type:**
  A web-storage value this long (characters) is worth a finding

### ov.analysis.arch.storage.MAX_NAMES *= 20*

Most names listed in a finding’s text.

### ov.analysis.arch.storage.SENSITIVE_NAME *= re.compile('token|jwt|auth(?!or)|session|sessid|secret|passw|bearer|credential', re.IGNORECASE)*

Names that suggest a credential or session (matched case-insensitively against a key or cookie name).

### ov.analysis.arch.storage.analyze_storage(ctx)

Client-state footprint plus the hygiene risks a recorded snapshot can show.

* **Return type:**
  [`AnalyzerOutput`](ov.analysis.context.html.md#ov.analysis.context.AnalyzerOutput)

### ov.analysis.arch.storage.summarize_storage(snapshots)

Merge storage snapshots (one per captured state) into one footprint (pure).

```pycon
>>> s = summarize_storage([{"localStorage": {"a": "<redacted:4>"}, "cookies": [{"name": "c", "domain": "x"}]},
...                        {"localStorage": {"a": "<redacted:9>", "b": "x"}}])
>>> s["localStorage"], [c["name"] for c in s["cookies"]]
({'a': 9, 'b': 1}, ['c'])
>>> summarize_storage([{"indexedDBStores": {"db": {"notes": 3}, "gone": None}},
...                    {"indexedDBStores": {"db": {"notes": 5, "tags": 0}}}])["indexedDBStores"]
{'db': {'notes': 5, 'tags': 0}}
>>> summarize_storage([{"indexedDBStores": {"db": {"a": None, "b": True}}}])["indexedDBStores"]
{'db': {'a': None, 'b': None}}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ov.analysis.arch.storage.value_length(value)

The length of a stored value, reading a `<redacted:N>` placeholder as `N` (pure).

```pycon
>>> value_length("<redacted:120>"), value_length("abc"), value_length(None)
(120, 3, 0)
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)
