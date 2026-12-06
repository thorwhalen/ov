"""Load-timing and runtime-cost analysis of the recorded ``perf`` snapshots (#13).

Beyond the Core Web Vitals the ``cwv`` analyzer reads, a ``perf`` snapshot holds
Navigation Timing, paint entries and (on Chromium) ``Performance.getMetrics``. This
analyzer turns them into :class:`~ov.base.Finding`s: a slow load event or first
contentful paint (initial-load only, so provisional, as in ``cwv``), a large DOM, and
JS heap growth across the run's snapshots (a leak hint, needs human review).
"""

from __future__ import annotations

from typing import Any

from ...base import Finding
from .. import register_analyzer
from ..context import AnalysisContext, AnalyzerOutput
from .severity import make_severity

#: Load event end, in ms, past which the load is reported (a generous bound: ``cwv`` owns LCP).
LOAD_MS = 4000.0
#: First Contentful Paint, in ms: web.dev's "good" bound.
FCP_MS = 1800.0
#: DOM node count past which Lighthouse's ``dom-size`` audit fails.
DOM_NODES = 1400.0
#: Heap growth between the first and last snapshot (ratio) that is reported, with at least this many snapshots.
HEAP_GROWTH_RATIO = 2.0
HEAP_MIN_SNAPSHOTS = 3
#: A heap smaller than this (bytes) is not worth a finding whatever its growth.
HEAP_FLOOR_BYTES = 10_000_000


def timing_metrics(payload: dict[str, Any]) -> dict[str, float | None]:
    """``{load, fcp, dom_nodes, heap}`` from one perf payload (pure).

    >>> timing_metrics({"navigation": {"load": 5200}, "paints": {"first-contentful-paint": 900},
    ...                 "cdp_metrics": {"Nodes": 2000, "JSHeapUsedSize": 3e6}})
    {'load': 5200, 'fcp': 900, 'dom_nodes': 2000, 'heap': 3000000.0}
    >>> timing_metrics({})
    {'load': None, 'fcp': None, 'dom_nodes': None, 'heap': None}
    """
    nav = (payload or {}).get("navigation") or {}
    cdp = (payload or {}).get("cdp_metrics") or {}
    load = nav.get("load")
    return {
        "load": load if load else None,  # 0 means the load event had not fired
        "fcp": ((payload or {}).get("paints") or {}).get("first-contentful-paint"),
        "dom_nodes": cdp.get("Nodes"),
        "heap": cdp.get("JSHeapUsedSize"),
    }


def heap_growth(heaps: list[float]) -> float | None:
    """Last over first heap size when the series is long enough and big enough (pure).

    >>> heap_growth([20e6, 30e6, 50e6])
    2.5
    >>> heap_growth([20e6, 50e6]) is None
    True
    """
    heaps = [h for h in heaps if h]
    if len(heaps) < HEAP_MIN_SNAPSHOTS or heaps[-1] < HEAP_FLOOR_BYTES:
        return None
    return round(heaps[-1] / heaps[0], 3)


@register_analyzer("perf_timing", lens="ux", requires=("perf",), produces=("findings",))
def analyze_perf_timing(ctx: AnalysisContext) -> AnalyzerOutput:
    """Findings for a slow load, a large DOM and heap growth, from the recorded perf snapshots."""
    out = AnalyzerOutput()
    states = ctx.jsons("perf")
    if not states:
        return out
    refs = [a.artifact_id for a in ctx.artifacts("perf")[:1]]
    series = [timing_metrics(p) for p in states if isinstance(p, dict)]
    worst = {
        k: max((m[k] for m in series if m[k] is not None), default=None)
        for k in ("load", "fcp", "dom_nodes")
    }

    def add(
        signal: str,
        title: str,
        metric: str,
        value: float,
        limit: float,
        impact: str,
        *,
        provisional: bool,
        fix: str,
    ):
        out.findings.append(
            Finding(
                type="ux_issue",
                signal=signal,
                category="performance",
                title=title + (" (initial-load, provisional)" if provisional else ""),
                severity=make_severity(impact, nodes=1, journey_fraction=1.0),
                evidence_refs=refs or ["perf"],
                observed=f"{metric} measured at {value} (threshold {limit})",
                metric_detail={
                    "metric": metric,
                    "value": value,
                    "threshold": limit,
                    "initial_load_only": provisional,
                },
                suggested_fix=fix,
                source_layer="deterministic",
                confidence=1.0,
                needs_human_review=provisional,
            )
        )

    if worst["load"] is not None and worst["load"] > LOAD_MS:
        add(
            "perf.load",
            f"Load event at {worst['load']}ms exceeds {LOAD_MS}ms",
            "load",
            worst["load"],
            LOAD_MS,
            "moderate",
            provisional=True,
            fix="defer or split what blocks the load event",
        )
    if worst["fcp"] is not None and worst["fcp"] > FCP_MS:
        add(
            "perf.fcp",
            f"FCP {worst['fcp']}ms exceeds {FCP_MS}ms",
            "fcp",
            worst["fcp"],
            FCP_MS,
            "moderate",
            provisional=True,
            fix="shorten the critical rendering path",
        )
    if worst["dom_nodes"] is not None and worst["dom_nodes"] > DOM_NODES:
        add(
            "perf.dom_size",
            f"{int(worst['dom_nodes'])} DOM nodes exceeds {int(DOM_NODES)}",
            "dom_nodes",
            worst["dom_nodes"],
            DOM_NODES,
            "minor",
            provisional=False,
            fix="render less at once (virtualize long lists)",
        )
    growth = heap_growth([m["heap"] for m in series if m["heap"] is not None])
    if growth is not None and growth >= HEAP_GROWTH_RATIO:
        add(
            "perf.heap_growth",
            f"JS heap grew {growth}x across {len(series)} snapshots",
            "heap_growth",
            growth,
            HEAP_GROWTH_RATIO,
            "moderate",
            provisional=True,
            fix="look for listeners or caches that are never released",
        )
    out.summary = {
        "snapshots": len(series),
        **{k: v for k, v in worst.items()},
        "heap_growth": growth,
    }
    return out
