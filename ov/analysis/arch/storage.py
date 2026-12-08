"""Client-state analysis: recorded ``storage`` snapshots -> architecture and robustness findings (#13).

The ``storage`` probe keeps the *shape* of client state (key names, value lengths,
cookie flags, IndexedDB names, object stores and record counts; values are redacted by default). This analyzer reads
those recordings (no browser) and emits, as plain :class:`~ov.base.Finding`s:

- one ``arch_fact`` (``arch.client_state``): what the app keeps on the client;
- ``risk`` findings (category ``robustness``): credential-looking keys in web storage
  (readable by any script on the page), session-looking cookies without ``HttpOnly``
  or ``Secure``, and oversized entries.

A cookie flag that was not recorded (``None``) is never reported as missing.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from ...base import Finding
from .. import register_analyzer
from ..context import AnalysisContext, AnalyzerOutput
from ..ux.severity import make_severity

#: Names that suggest a credential or session (matched case-insensitively against a key or cookie name).
SENSITIVE_NAME = re.compile(
    r"token|jwt|auth(?!or)|session|sessid|secret|passw|bearer|credential", re.I
)
#: A web-storage value this long (characters) is worth a finding: storage is synchronous and capped.
LARGE_ENTRY_CHARS = 50_000
#: Most names listed in a finding's text.
MAX_NAMES = 20

_REDACTED_LEN = re.compile(r"^<redacted:(\d+)>$")


def value_length(value: Any) -> int:
    """The length of a stored value, reading a ``<redacted:N>`` placeholder as ``N`` (pure).

    >>> value_length("<redacted:120>"), value_length("abc"), value_length(None)
    (120, 3, 0)
    """
    if value is None:
        return 0
    text = str(value)
    match = _REDACTED_LEN.match(text)
    return int(match.group(1)) if match else len(text)


def summarize_storage(snapshots: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Merge storage snapshots (one per captured state) into one footprint (pure).

    >>> s = summarize_storage([{"localStorage": {"a": "<redacted:4>"}, "cookies": [{"name": "c", "domain": "x"}]},
    ...                        {"localStorage": {"a": "<redacted:9>", "b": "x"}}])
    >>> s["localStorage"], [c["name"] for c in s["cookies"]]
    ({'a': 9, 'b': 1}, ['c'])
    >>> summarize_storage([{"indexedDBStores": {"db": {"notes": 3}, "gone": None}},
    ...                    {"indexedDBStores": {"db": {"notes": 5, "tags": 0}}}])["indexedDBStores"]
    {'db': {'notes': 5, 'tags': 0}}
    >>> summarize_storage([{"indexedDBStores": {"db": {"a": None, "b": True}}}])["indexedDBStores"]
    {'db': {'a': None, 'b': None}}
    """
    local: dict[str, int] = {}
    session: dict[str, int] = {}
    idb: set[str] = set()
    stores: dict[str, dict[str, int | None]] = {}
    cookies: dict[tuple[str, str], dict[str, Any]] = {}
    for snap in snapshots:
        for target, area in ((local, "localStorage"), (session, "sessionStorage")):
            for key, value in (snap.get(area) or {}).items():
                target[key] = max(target.get(key, 0), value_length(value))
        idb.update(n for n in snap.get("indexedDB") or [] if n)
        for db, counts in (snap.get("indexedDBStores") or {}).items():
            if isinstance(counts, dict):  # null: the database did not answer
                merged = stores.setdefault(db, {})
                for store, n in counts.items():
                    if isinstance(n, int) and not isinstance(n, bool):
                        merged[store] = max(merged.get(store) or 0, n)
                    else:  # the count failed: unknown, never shown as empty
                        merged.setdefault(store, None)
        for cookie in snap.get("cookies") or []:
            cookies[(str(cookie.get("name")), str(cookie.get("domain")))] = cookie
    return {
        "localStorage": local,
        "sessionStorage": session,
        "indexedDB": sorted(idb),
        "indexedDBStores": {
            db: dict(sorted(c.items())) for db, c in sorted(stores.items())
        },
        "cookies": list(cookies.values()),
    }


def _risk(
    signal: str,
    title: str,
    observed: str,
    detail: dict[str, Any],
    refs: list[str],
    *,
    nodes: int,
) -> Finding:
    return Finding(
        type="risk",
        signal=signal,
        category="robustness",
        title=title,
        severity=make_severity("serious", nodes=nodes),
        evidence_refs=refs or ["storage"],
        observed=observed,
        metric_detail=detail,
        source_layer="deterministic",
        confidence=0.7,  # a name is a hint about what a value is, not proof
        needs_human_review=True,
    )


@register_analyzer(
    "storage", lens="arch", requires=("storage",), produces=("findings",)
)
def analyze_storage(ctx: AnalysisContext) -> AnalyzerOutput:
    """Client-state footprint plus the hygiene risks a recorded snapshot can show."""
    out = AnalyzerOutput()
    snapshots = [s for s in ctx.jsons("storage") if isinstance(s, dict)]
    if not snapshots:
        return out
    refs = [a.artifact_id for a in ctx.artifacts("storage")[:1]]
    footprint = summarize_storage(snapshots)
    local, session = footprint["localStorage"], footprint["sessionStorage"]
    cookies, idb = footprint["cookies"], footprint["indexedDB"]

    if local or session or cookies or idb:
        out.findings.append(
            Finding(
                type="arch_fact",
                signal="arch.client_state",
                category="architecture",
                title=f"Client state: {len(local)} localStorage, {len(session)} sessionStorage, "
                f"{len(cookies)} cookies, {len(idb)} IndexedDB",
                evidence_refs=refs or ["storage"],
                observed="IndexedDB: "
                + (", ".join(idb[:MAX_NAMES]) or "none")
                + "; localStorage keys: "
                + (", ".join(sorted(local)[:MAX_NAMES]) or "none"),
                metric_detail={
                    "localStorage_keys": sorted(local),
                    "sessionStorage_keys": sorted(session),
                    "cookie_names": sorted({str(c.get("name")) for c in cookies}),
                    "indexedDB": idb,
                    "indexedDB_stores": footprint["indexedDBStores"],
                },
                source_layer="deterministic",
                confidence=0.9,
            )
        )

    web = {
        f"{area}:{k}": area
        for area, keys in (("localStorage", local), ("sessionStorage", session))
        for k in keys
    }
    secrets = sorted(k for k in web if SENSITIVE_NAME.search(k.split(":", 1)[1]))
    if secrets:
        out.findings.append(
            _risk(
                "storage.credential_in_web_storage",
                f"{len(secrets)} credential-looking key(s) in web storage",
                "readable by any script on the page: " + ", ".join(secrets[:MAX_NAMES]),
                {"keys": secrets},
                refs,
                nodes=len(secrets),
            )
        )
    weak = sorted(
        {
            str(c.get("name"))
            for c in cookies
            if SENSITIVE_NAME.search(str(c.get("name")))
            and (c.get("httpOnly") is False or c.get("secure") is False)
        }
    )
    if weak:
        out.findings.append(
            _risk(
                "storage.cookie_flags",
                f"{len(weak)} session-looking cookie(s) without HttpOnly or Secure",
                ", ".join(weak[:MAX_NAMES]),
                {"cookies": weak},
                refs,
                nodes=len(weak),
            )
        )
    large = sorted(
        k
        for k, area in web.items()
        if (local if area == "localStorage" else session)[k.split(":", 1)[1]]
        >= LARGE_ENTRY_CHARS
    )
    if large:
        out.findings.append(
            _risk(
                "storage.large_entry",
                f"{len(large)} web-storage entr(ies) of {LARGE_ENTRY_CHARS}+ characters",
                ", ".join(large[:MAX_NAMES]),
                {"keys": large, "threshold_chars": LARGE_ENTRY_CHARS},
                refs,
                nodes=len(large),
            )
        )
    out.summary = {
        "localStorage": len(local),
        "sessionStorage": len(session),
        "cookies": len(cookies),
        "indexedDB": idb,
        "risks": [f.signal for f in out.findings if f.type == "risk"],
    }
    return out
