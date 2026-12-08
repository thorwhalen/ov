"""The opt-in Lighthouse probe and analyzer, and IndexedDB object-store depth (#13).

Lighthouse is never run here: the probe's seams take a fake CLI lookup and runner. The
IndexedDB test drives a real page (browser-gated) holding a database with two stores.
"""

import json

from _browser import requires_browser
from ov.analysis.context import AnalysisContext
from ov.analysis.ux.lighthouse import POOR, analyze_lighthouse
from ov.base import CaptureRun
from ov.capture.probes import PROBE_REGISTRY, ProbeContext
from ov.capture.probes.lighthouse import LighthouseProbe, summarize_lighthouse
from ov.config import DEFAULT_PROBES, OvConfig
from ov.util import check_requirements

REPORT = {
    "lighthouseVersion": "12.1.0",
    "categories": {
        "performance": {"title": "Performance", "score": 0.31, "auditRefs": [{"id": "largest-contentful-paint"}, {"id": "dom-size"}]},
        "accessibility": {"title": "Accessibility", "score": 0.97, "auditRefs": [{"id": "image-alt"}]},
        "seo": {"title": "SEO", "score": None, "auditRefs": []},
    },
    "audits": {
        "largest-contentful-paint": {"title": "Largest Contentful Paint", "score": 0.05, "scoreDisplayMode": "numeric", "displayValue": "7.9 s"},
        "dom-size": {"title": "Avoid an excessive DOM size", "score": 0.5, "scoreDisplayMode": "numeric"},
        "image-alt": {"title": "Image elements have [alt] attributes", "score": 0, "scoreDisplayMode": "binary"},
        "diagnostics": {"title": "Diagnostics", "score": None, "scoreDisplayMode": "informative"},
        "manual": {"title": "Manual check", "score": 0, "scoreDisplayMode": "manual"},
    },
}


def _ctx(store, url="http://t.example/"):
    return ProbeContext(store=store, run=CaptureRun(target_url=url), config=OvConfig())


def test_summary_keeps_scores_and_scored_failing_audits_only():
    s = summarize_lighthouse(REPORT)
    assert s["categories"]["performance"] == {"title": "Performance", "score": 0.31}
    assert [a["id"] for a in s["failing"]] == ["image-alt", "largest-contentful-paint", "dom-size"]
    assert s["failing"][0]["categories"] == ["accessibility"]
    assert "audits" not in s and s["runtimeError"] is None  # never the full report


def test_probe_is_opt_in_and_listed_by_check_requirements():
    assert "lighthouse" in PROBE_REGISTRY and "lighthouse" not in DEFAULT_PROBES
    names = [r.name for r in check_requirements(components=["clis"], verbose=False)]
    assert "lighthouse" in names


def test_probe_without_the_cli_notes_it_and_records_nothing(tmp_store):
    probe, ctx = LighthouseProbe(), _ctx(tmp_store)
    probe.find_command = lambda: None
    assert probe.finalize(ctx) == []
    assert any("lighthouse CLI is not installed" in n for n in ctx.run.notes)


def test_probe_records_the_summary_and_survives_a_failed_run(tmp_store):
    calls = []
    probe, ctx = LighthouseProbe(), _ctx(tmp_store, "http://t.example/?token=abc")
    probe.find_command = lambda: ["lighthouse"]
    probe.runner = lambda url, *, command: calls.append((url, command)) or REPORT
    (art,) = probe.finalize(ctx)
    assert calls == [("http://t.example/?token=abc", ["lighthouse"])]
    assert art.kind == "lighthouse" and "abc" not in json.dumps(art.meta)  # the stored URL is redacted
    assert json.loads(tmp_store.artifact_bytes(art))["categories"]["performance"]["score"] == 0.31

    def boom(url, *, command):
        raise TimeoutError("slow")

    probe.runner, ctx2 = boom, _ctx(tmp_store)
    assert probe.finalize(ctx2) == []
    assert ctx2.run.notes == ["lighthouse probe failed: TimeoutError"]


def test_analyzer_reports_only_poor_categories_naming_their_worst_audits(tmp_store):
    art = tmp_store.put_artifact(json.dumps(summarize_lighthouse(REPORT)).encode(), kind="lighthouse", content_type="application/json")
    out = analyze_lighthouse(AnalysisContext(run=CaptureRun(target_url="http://t", artifacts=[art]), store=tmp_store))
    (f,) = out.findings  # performance only: accessibility passes, seo has no score
    assert (f.signal, f.category, f.engine_rule_id) == ("lighthouse.performance", "performance", "lighthouse:performance")
    assert f.metric_detail["value"] == 0.31 < POOR and f.evidence_refs == [art.artifact_id]
    assert f.metric_detail["failing_audits"] == ["largest-contentful-paint", "dom-size"]
    assert f.needs_human_review
    assert out.summary["scores"] == {"performance": 0.31, "accessibility": 0.97, "seo": None}


def test_analyzer_without_a_lighthouse_artifact_says_nothing(tmp_store):
    out = analyze_lighthouse(AnalysisContext(run=CaptureRun(target_url="http://t"), store=tmp_store))
    assert out.findings == []


@requires_browser
def test_storage_probe_reads_indexeddb_stores_and_counts_never_records(local_site, tmp_store):
    from playwright.sync_api import sync_playwright

    from ov.capture.probes.storage import StorageProbe

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(f"{local_site}/idb.html")
            page.wait_for_function("window.__idb_ready === true")
            ctx = ProbeContext(store=tmp_store, run=CaptureRun(target_url=page.url), config=OvConfig(), page=page)
            (art,) = StorageProbe().capture(ctx)
            dbs = page.evaluate("async () => (await indexedDB.databases()).map(d => d.name)")
        finally:
            browser.close()
    raw = tmp_store.artifact_bytes(art).decode()
    payload = json.loads(raw)
    assert payload["indexedDB"] == ["notes-app"]
    assert payload["indexedDBStores"] == {"notes-app": {"notes": 3, "tags": 0}}
    assert "secret" not in raw  # shape only: no record is read
    assert dbs == ["notes-app"]  # probing created no database
