"""Lighthouse probe: one Lighthouse audit of the run's entry page, behind ``check_requirements`` (#13).

Opt-in (``probes=[..., "lighthouse"]``, or ``probes="all"``). Lighthouse launches its own
headless Chrome, so it audits the target URL as an anonymous first visit (not the
session's logged-in state) and takes tens of seconds; it runs once, at the end of the
run. The probe keeps a small summary -- category scores and the failing audits -- never
the full report, which embeds screenshots and every request URL.

When the ``lighthouse`` CLI is not on ``PATH`` (``npm install -g lighthouse``; ``ov check``
says so) the probe adds a note to the run and records nothing. Chrome is found by
Lighthouse itself; set ``CHROME_PATH`` to point it at a particular one.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any, Callable

from ...base import Artifact
from . import Probe, ProbeContext, register_probe

#: Seconds one Lighthouse run may take.
TIMEOUT_S = 180
#: An audit scoring below this is listed as failing (Lighthouse shows < 0.9 as not passed).
PASS_SCORE = 0.9
#: Most failing audits kept in the summary.
MAX_AUDITS = 30


def lighthouse_command() -> list[str] | None:
    """The command that runs Lighthouse, or ``None`` when the CLI is not installed."""
    path = shutil.which("lighthouse")
    return [path] if path else None


def run_lighthouse(url: str, *, command: list[str], timeout: float = TIMEOUT_S) -> dict[str, Any]:
    """Run Lighthouse on ``url`` and return its JSON report (raises on failure)."""
    out = subprocess.run(
        [*command, url, "--output=json", "--output-path=stdout", "--quiet", "--chrome-flags=--headless=new"],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
    )
    return json.loads(out.stdout)


def summarize_lighthouse(report: dict[str, Any], *, max_audits: int = MAX_AUDITS) -> dict[str, Any]:
    """Category scores and the failing audits of a Lighthouse report (pure).

    >>> rep = {"lighthouseVersion": "12.0.0",
    ...        "categories": {"performance": {"title": "Performance", "score": 0.42,
    ...                                       "auditRefs": [{"id": "lcp"}, {"id": "fcp"}]}},
    ...        "audits": {"lcp": {"title": "LCP", "score": 0.1, "scoreDisplayMode": "numeric", "displayValue": "6 s"},
    ...                   "fcp": {"title": "FCP", "score": 0.95, "scoreDisplayMode": "numeric"}}}
    >>> s = summarize_lighthouse(rep)
    >>> s["categories"], [a["id"] for a in s["failing"]], s["failing"][0]["categories"]
    ({'performance': {'title': 'Performance', 'score': 0.42}}, ['lcp'], ['performance'])
    """
    audits = report.get("audits") or {}
    categories: dict[str, dict[str, Any]] = {}
    audit_categories: dict[str, list[str]] = {}
    for cat_id, cat in (report.get("categories") or {}).items():
        categories[cat_id] = {"title": cat.get("title", cat_id), "score": cat.get("score")}
        for ref in cat.get("auditRefs") or []:
            audit_categories.setdefault(ref.get("id"), []).append(cat_id)
    failing = [
        {
            "id": audit_id,
            "title": audit.get("title", audit_id),
            "score": audit.get("score"),
            "displayValue": audit.get("displayValue"),
            "categories": audit_categories.get(audit_id, []),
        }
        for audit_id, audit in audits.items()
        if isinstance(audit.get("score"), (int, float))
        and audit.get("scoreDisplayMode") in ("binary", "numeric", "metricSavings")
        and audit["score"] < PASS_SCORE
    ]
    failing.sort(key=lambda a: (a["score"], a["id"]))
    return {
        "lighthouseVersion": report.get("lighthouseVersion"),
        "categories": categories,
        "failing": failing[:max_audits],
        "runtimeError": (report.get("runtimeError") or {}).get("code"),
    }


@register_probe("lighthouse", produces=("lighthouse",))
class LighthouseProbe(Probe):
    """Audit the run's target URL once with Lighthouse, at the end of the run."""

    name = "lighthouse"
    #: Seams (tests inject fakes): how to find the CLI, and how to run it.
    find_command: Callable[[], list[str] | None] = staticmethod(lighthouse_command)
    runner: Callable[..., dict[str, Any]] = staticmethod(run_lighthouse)

    def finalize(self, ctx: ProbeContext) -> list[Artifact]:
        url = ctx.run.target_url
        if not url:
            return []
        command = self.find_command()
        if command is None:
            ctx.run.notes.append(
                "lighthouse probe skipped: the lighthouse CLI is not installed (npm install -g lighthouse; see `ov check`)"
            )
            return []
        try:
            summary = summarize_lighthouse(self.runner(url, command=command))
        except Exception as error:  # noqa: BLE001 (a failed audit must not fail the run)
            ctx.run.notes.append(f"lighthouse probe failed: {type(error).__name__}")
            return []
        art = ctx.store.put_artifact(
            json.dumps(summary, indent=2).encode("utf-8"),
            kind="lighthouse",
            content_type="application/json",
            meta={"url": ctx.url(url)},
        )
        return [art]
