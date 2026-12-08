# ov.capture.probes.storage

Storage probe: cookies, localStorage, sessionStorage, IndexedDB databases and stores.

Values are **redacted by default** (privacy; `config.redact_values`) – we keep
the *shape* of client state (which keys exist, how big) without persisting
secrets/PII. sessionStorage is read manually (it is not in `storage_state`) and
IndexedDB is probed for its shape only: database names, and each database’s object
stores with their record counts (`indexedDBStores`), read in a read-only
transaction; no record is read. A database that vanished since it was listed is not
created (the open’s upgrade is aborted), and the probe’s connection closes when the
page asks for a version change. All databases are probed at once under one deadline,
`IDB_TIMEOUT_MS`; one that has not answered by then is recorded as `null`. Only the
first `IDB_MAX_DATABASES` are counted; the rest are listed in `indexedDB` with no
entry in `indexedDBStores`.

### Module Attributes

| [`IDB_TIMEOUT_MS`](#ov.capture.probes.storage.IDB_TIMEOUT_MS)    | Milliseconds all IndexedDB databases together may take to report their stores.   |
|--------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`IDB_MAX_DATABASES`](#ov.capture.probes.storage.IDB_MAX_DATABASES) | Most databases whose stores are counted per snapshot (the rest are only listed). |

### Classes

| [`StorageProbe`](#ov.capture.probes.storage.StorageProbe)()   | Snapshot client storage (redacted) for the current state.   |
|-------------------------------------------------------------------|-------------------------------------------------------------|

### ov.capture.probes.storage.IDB_MAX_DATABASES *= 20*

Most databases whose stores are counted per snapshot (the rest are only listed).

### ov.capture.probes.storage.IDB_TIMEOUT_MS *= 2000*

Milliseconds all IndexedDB databases together may take to report their stores.

### *class* ov.capture.probes.storage.StorageProbe

Bases: [`Probe`](ov.capture.probes.html.md#ov.capture.probes.Probe)

Snapshot client storage (redacted) for the current state.

#### capture(ctx)

Snapshot current state into artifacts. Default: nothing.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Artifact`](ov.base.html.md#ov.base.Artifact)]
