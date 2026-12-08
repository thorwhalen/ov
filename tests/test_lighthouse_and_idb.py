"""The opt-in Lighthouse probe and analyzer, and IndexedDB object-store depth (#13).

Lighthouse is never run here: the probe's seams take a fake CLI lookup and runner. The
IndexedDB test drives a real page (browser-gated) holding a database with two stores.
"""

import json

import pytest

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


def test_all_leaves_the_opt_in_lighthouse_probe_out():
    from ov.capture.session import _resolve_probe_names

    names, unknown = _resolve_probe_names("all", OvConfig())
    assert "lighthouse" not in names and "storage" in names and not unknown
    assert _resolve_probe_names(["lighthouse"], OvConfig())[0] == ["lighthouse"]


def test_probe_skips_under_read_only(tmp_store):
    probe = LighthouseProbe()
    probe.find_command = lambda: ["lighthouse"]
    probe.runner = lambda url, *, command: pytest.fail("Lighthouse must not run under read_only")
    ctx = ProbeContext(store=tmp_store, run=CaptureRun(target_url="http://t"), config=OvConfig(), read_only=True)
    assert probe.finalize(ctx) == [] and "read_only" in ctx.run.notes[0]


def test_run_lighthouse_audits_only_http_urls():
    from ov.capture.probes.lighthouse import run_lighthouse

    for url in ("--config-path=evil.js", "file:///etc/passwd", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            run_lighthouse(url, command=["false"])


def test_run_lighthouse_keeps_a_runtime_error_report_and_refuses_a_bare_failure():
    from ov.capture.probes.lighthouse import run_lighthouse

    report = run_lighthouse("http://t", command=["sh", "-c", 'echo \'{"runtimeError": {"code": "NO_FCP"}}\'; exit 1', "sh"])
    assert summarize_lighthouse(report)["runtimeError"] == "NO_FCP"
    with pytest.raises(RuntimeError):
        run_lighthouse("http://t", command=["sh", "-c", "echo '{}'; exit 1", "sh"])
    with pytest.raises(RuntimeError):
        run_lighthouse("http://t", command=["sh", "-c", "echo oops", "sh"])


def test_run_lighthouse_timeout_ends_the_whole_process_group(tmp_path):
    import os
    import subprocess
    import time

    from ov.capture.probes.lighthouse import run_lighthouse

    pidfile = tmp_path / "child.pid"
    command = ["sh", "-c", f"sleep 30 & echo $! > {pidfile}; wait", "sh"]  # a child, like Lighthouse's Chrome
    with pytest.raises(subprocess.TimeoutExpired):
        run_lighthouse("http://t", command=command, timeout=1)
    child = int(pidfile.read_text())
    for _ in range(20):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("the child of the timed-out run is still alive")


def test_summary_caps_failing_audits_per_category():
    audits = {f"a{i}": {"title": "", "score": 0, "scoreDisplayMode": "binary"} for i in range(15)}
    audits["p"] = {"title": "", "score": 0.5, "scoreDisplayMode": "numeric"}
    rep = {"categories": {"accessibility": {"score": 0.2, "auditRefs": [{"id": f"a{i}"} for i in range(15)]},
                          "performance": {"score": 0.3, "auditRefs": [{"id": "p"}]}},
           "audits": audits}
    failing = summarize_lighthouse(rep, max_audits=10)["failing"]
    assert sum("accessibility" in a["categories"] for a in failing) == 10
    assert [a["id"] for a in failing if "performance" in a["categories"]] == ["p"]  # not crowded out


@requires_browser
def test_storage_probe_never_creates_a_listed_database_that_is_gone(local_site, tmp_store):
    from playwright.sync_api import sync_playwright

    from ov.capture.probes.storage import StorageProbe

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(f"{local_site}/idb.html")
            page.wait_for_function("window.__idb_ready === true")
            page.evaluate("""() => {  // list a database that no longer exists
                const real = indexedDB.databases.bind(indexedDB);
                window.__realDatabases = real;
                indexedDB.databases = async () => [...await real(), {name: 'ghost', version: 1}];
            }""")
            ctx = ProbeContext(store=tmp_store, run=CaptureRun(target_url=page.url), config=OvConfig(), page=page)
            (art,) = StorageProbe().capture(ctx)
            dbs = page.evaluate("async () => (await window.__realDatabases()).map(d => d.name)")
        finally:
            browser.close()
    payload = json.loads(tmp_store.artifact_bytes(art))
    assert payload["indexedDBStores"] == {"notes-app": {"notes": 3, "tags": 0}, "ghost": None}
    assert dbs == ["notes-app"]  # the probe did not create 'ghost'
