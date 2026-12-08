"""Lighthouse scores -> findings, from the ``lighthouse`` probe's summary (#13).

A Lighthouse category scoring below :data:`POOR` (Lighthouse's own red band) becomes one
:class:`~ov.base.Finding`, citing the summary and naming its worst failing audits. A lab
audit of an anonymous first visit, so every finding is marked for human review.
"""

from __future__ import annotations

from ...base import Finding
from .. import register_analyzer
from ..context import AnalysisContext, AnalyzerOutput
from .severity import make_severity

#: A category score below this (0-1) is reported: Lighthouse colours 0-0.49 red.
POOR = 0.5
#: Failing audits named in a finding.
MAX_NAMED = 5
#: Lighthouse category -> ov finding category.
CATEGORY = {
    "performance": "performance",
    "accessibility": "a11y",
    "best-practices": "robustness",
    "seo": "ux",
}


@register_analyzer(
    "lighthouse", lens="ux", requires=("lighthouse",), produces=("findings",)
)
def analyze_lighthouse(ctx: AnalysisContext) -> AnalyzerOutput:
    """One finding per Lighthouse category scoring below :data:`POOR`."""
    out = AnalyzerOutput()
    art = ctx.latest("lighthouse")
    summary = ctx.json(art) if art is not None else None
    if not isinstance(summary, dict):
        return out
    for cat_id, cat in (summary.get("categories") or {}).items():
        score = cat.get("score")
        if not isinstance(score, (int, float)) or score >= POOR:
            continue
        worst = [
            a
            for a in summary.get("failing") or []
            if cat_id in (a.get("categories") or [])
        ][:MAX_NAMED]
        out.findings.append(
            Finding(
                type="ux_issue",
                signal=f"lighthouse.{cat_id}",
                category=CATEGORY.get(cat_id, "ux"),
                title=f"Lighthouse {cat.get('title', cat_id)} score {round(score * 100)} (below {round(POOR * 100)})",
                engine_rule_id=f"lighthouse:{cat_id}",
                severity=make_severity("moderate", nodes=1, journey_fraction=1.0),
                evidence_refs=[art.artifact_id],
                observed=f"Lighthouse scored {cat_id} at {score} (threshold {POOR})",
                metric_detail={
                    "metric": f"lighthouse.{cat_id}",
                    "value": score,
                    "threshold": POOR,
                    "failing_audits": [a.get("id") for a in worst],
                },
                suggested_fix="fix the worst failing audits first: "
                + ", ".join(str(a.get("title")) for a in worst)
                if worst
                else None,
                source_layer="deterministic",
                confidence=1.0,
                needs_human_review=True,  # a lab run of an anonymous first visit
            )
        )
    out.summary = {
        "scores": {
            k: (v or {}).get("score")
            for k, v in (summary.get("categories") or {}).items()
        },
        "failing_audits": len(summary.get("failing") or []),
    }
    return out
