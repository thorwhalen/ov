"""Storage probe: cookies, localStorage, sessionStorage, IndexedDB databases and stores.

Values are **redacted by default** (privacy; ``config.redact_values``) -- we keep
the *shape* of client state (which keys exist, how big) without persisting
secrets/PII. sessionStorage is read manually (it is not in ``storage_state``) and
IndexedDB is probed for its shape only: database names, and each database's object
stores with their record counts (``indexedDBStores``), read in a read-only
transaction; no record is read. A database that vanished since it was listed is not
created (the open's upgrade is aborted), and the probe's connection closes when the
page asks for a version change. All databases are probed at once under one deadline,
``IDB_TIMEOUT_MS``; one that has not answered by then is recorded as ``null``. Only the
first ``IDB_MAX_DATABASES`` are counted; the rest are listed in ``indexedDB`` with no
entry in ``indexedDBStores``.
"""

from __future__ import annotations

import json
from typing import Any

from ...base import Artifact
from ...util import redact_value
from . import Probe, ProbeContext, register_probe

#: Milliseconds all IndexedDB databases together may take to report their stores.
IDB_TIMEOUT_MS = 2000
#: Most databases whose stores are counted per snapshot (the rest are only listed).
IDB_MAX_DATABASES = 20

_READ_JS = r"""
async ([timeoutMs, maxDatabases]) => {
  const dump = (s) => { const o = {}; for (let i = 0; i < s.length; i++) { const k = s.key(i); o[k] = s.getItem(k); } return o; };
  // object store -> record count, in one read-only transaction; null when unreadable.
  // Every database is probed at once under one deadline, and a connection that opens
  // late, or that the page wants to upgrade, is closed at once.
  let deadline;  // set once the databases are listed, so a slow listing does not eat the counting time
  const storesOf = (name) => new Promise((resolve) => {
    let settled = false;
    const done = (v) => { if (!settled) { settled = true; resolve(v); } };
    deadline.then(() => done(null));
    let req;
    try { req = indexedDB.open(name); } catch (e) { return done(null); }
    req.onupgradeneeded = () => { try { req.transaction.abort(); } catch (e) {} };  // never create a database
    req.onerror = () => done(null);
    req.onblocked = () => done(null);
    req.onsuccess = () => {
      const db = req.result;
      db.onversionchange = () => db.close();  // never block the page's own upgrade
      if (settled) { db.close(); return; }
      const names = Array.from(db.objectStoreNames);
      if (!names.length) { db.close(); return done({}); }
      const out = {};
      let left = names.length;
      const tick = () => { if (--left === 0) { db.close(); done(out); } };
      try {
        const tx = db.transaction(names, 'readonly');
        for (const n of names) {
          const c = tx.objectStore(n).count();
          c.onsuccess = () => { out[n] = c.result; tick(); };
          c.onerror = () => { out[n] = null; tick(); };
        }
      } catch (e) { db.close(); done(null); }
    };
  });
  let idb = [], idbStores = {};
  try {
    if (indexedDB.databases) {
      idb = (await indexedDB.databases()).map(d => d.name);
      const probed = idb.filter(Boolean).slice(0, maxDatabases);
      deadline = new Promise((resolve) => setTimeout(resolve, timeoutMs));
      const counts = await Promise.all(probed.map(storesOf));
      probed.forEach((name, i) => { idbStores[name] = counts[i]; });
    }
  } catch (e) {}
  return {
    localStorage: dump(window.localStorage),
    sessionStorage: dump(window.sessionStorage),
    indexedDB: idb,
    indexedDBStores: idbStores,
  };
}
"""


def _redact_store(mapping: dict[str, Any], *, redact: bool) -> dict[str, Any]:
    if not redact:
        return mapping
    return {k: redact_value(v) for k, v in mapping.items()}


@register_probe("storage", produces=("storage",))
class StorageProbe(Probe):
    """Snapshot client storage (redacted) for the current state."""

    name = "storage"

    def capture(self, ctx: ProbeContext) -> list[Artifact]:
        page = ctx.page
        if page is None:
            return []
        redact = ctx.config.redact_values
        payload: dict[str, Any] = {
            "localStorage": {},
            "sessionStorage": {},
            "indexedDB": [],
            "indexedDBStores": {},
        }
        try:
            raw = page.evaluate(_READ_JS, [IDB_TIMEOUT_MS, IDB_MAX_DATABASES])
            payload["localStorage"] = _redact_store(
                raw.get("localStorage", {}), redact=redact
            )
            payload["sessionStorage"] = _redact_store(
                raw.get("sessionStorage", {}), redact=redact
            )
            payload["indexedDB"] = raw.get("indexedDB", [])
            payload["indexedDBStores"] = raw.get("indexedDBStores", {})
        except Exception:  # noqa: BLE001
            pass
        try:
            cookies = page.context.cookies()
            payload["cookies"] = [
                {
                    "name": c.get("name"),
                    "domain": c.get("domain"),
                    "value": redact_value(c.get("value")) if redact else c.get("value"),
                    "httpOnly": c.get("httpOnly"),
                    "secure": c.get("secure"),
                }
                for c in cookies
            ]
        except Exception:  # noqa: BLE001
            payload["cookies"] = []
        art = ctx.store.put_artifact(
            json.dumps(payload, indent=2).encode("utf-8"),
            kind="storage",
            step_id=ctx.step.id if ctx.step else None,
            content_type="application/json",
            meta={"redacted": redact},
        )
        return [art]
