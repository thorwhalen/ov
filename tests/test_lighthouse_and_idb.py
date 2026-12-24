"""The opt-in Lighthouse probe and analyzer, and IndexedDB object-store depth (#13).

Lighthouse is never run here: the probe's seams take a fake CLI lookup and runner. The
IndexedDB test drives a real page (browser-gated) holding a database with two stores.
"""

import json
import sys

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


_PARENT = """
import signal, subprocess, sys, time
# like Lighthouse: a child in a process group of its own (Chrome), not sharing stdout, closed
# only on SIGINT (as older chrome-launcher versions do)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                         start_new_session=True, stdout=subprocess.DEVNULL)
def stop(*_):
    child.kill()
    sys.exit(0)
signal.signal(signal.SIGINT, stop)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
open(sys.argv[1], "w").write(str(child.pid))
time.sleep(600)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups and signal handlers")
def test_run_lighthouse_timeout_lets_lighthouse_close_its_detached_chrome(tmp_path):
    import os
    import subprocess
    import time

    from ov.capture.probes.lighthouse import KILL_GRACE_S, run_lighthouse

    pidfile = tmp_path / "child.pid"
    timeout = 5
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_lighthouse("http://t", command=[sys.executable, "-c", _PARENT, str(pidfile)], timeout=timeout)
    assert time.monotonic() - started < timeout + 2 * KILL_GRACE_S + 5  # never waits on the child
    child = int(pidfile.read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        os.kill(child, 9)
        pytest.fail("the detached child of the timed-out run is still alive")


def test_run_lighthouse_refuses_a_report_that_is_not_an_object():
    from ov.capture.probes.lighthouse import run_lighthouse

    with pytest.raises(RuntimeError):
        run_lighthouse("http://t", command=["sh", "-c", "echo '[]'", "sh"])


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


_STUCK = """(n) => new Promise(res => {  // n databases whose opens wait behind a blocked upgrade
    let left = n; window.__hold = [];
    for (let i = 0; i < n; i++) {
        const h = indexedDB.open('stuck' + i, 1);
        h.onupgradeneeded = () => h.result.createObjectStore('t');
        h.onsuccess = () => {
            window.__hold.push(h.result);  // no onversionchange, so the upgrade below stays blocked
            indexedDB.open('stuck' + i, 2);
            if (--left === 0) res();
        };
    }
})"""


def _idb_page(p, local_site):
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto(f"{local_site}/idb.html")
    page.wait_for_function("window.__idb_ready === true")
    return browser, page


@requires_browser
def test_storage_probe_counts_every_database_under_one_deadline(local_site):
    import time

    from playwright.sync_api import sync_playwright

    from ov.capture.probes.storage import _READ_JS

    with sync_playwright() as p:
        browser, page = _idb_page(p, local_site)
        try:
            page.evaluate(_STUCK, 4)
            started = time.monotonic()
            raw = page.evaluate(_READ_JS, [1500, 20])
            elapsed = time.monotonic() - started
            capped = page.evaluate(_READ_JS, [1500, 1])
        finally:
            browser.close()
    assert raw["indexedDBStores"] == {"notes-app": {"notes": 3, "tags": 0}, **{f"stuck{i}": None for i in range(4)}}
    assert elapsed < 3  # one 1.5 s deadline for all four stuck databases, not 1.5 s each
    assert len(capped["indexedDBStores"]) == 1 and len(capped["indexedDB"]) == 5  # the rest only listed


@requires_browser
def test_storage_probe_deadline_starts_after_a_slow_listing(local_site):
    from playwright.sync_api import sync_playwright

    from ov.capture.probes.storage import _READ_JS

    with sync_playwright() as p:
        browser, page = _idb_page(p, local_site)
        try:
            page.evaluate("""() => {  // a listing slower than the deadline
                const real = indexedDB.databases.bind(indexedDB);
                indexedDB.databases = () => new Promise(r => setTimeout(() => r(real()), 800));
            }""")
            raw = page.evaluate(_READ_JS, [500, 20])
        finally:
            browser.close()
    assert raw["indexedDBStores"] == {"notes-app": {"notes": 3, "tags": 0}}


@requires_browser
def test_storage_probe_never_blocks_the_page_upgrade_while_it_is_connected(local_site):
    from playwright.sync_api import sync_playwright

    from ov.capture.probes.storage import _READ_JS

    with sync_playwright() as p:
        browser, page = _idb_page(p, local_site)
        try:
            outcome = page.evaluate("""async ([probe, args]) => {
                // the moment the probe's connection opens, the page asks to upgrade the database
                const open = indexedDB.open.bind(indexedDB);
                let upgrade;
                indexedDB.open = (name, ...rest) => {
                    const req = open(name, ...rest);
                    if (!upgrade && rest.length === 0) req.addEventListener('success', () => {
                        upgrade = new Promise(res => {
                            const r = open(name, 7);
                            r.onblocked = () => res('blocked');
                            r.onerror = () => res('error');
                            r.onsuccess = () => { r.result.close(); res('ok'); };
                        });
                    });
                    return req;
                };
                await (eval(probe))(args);
                indexedDB.open = open;
                return await upgrade;
            }""", [_READ_JS, [1500, 20]])
        finally:
            browser.close()
    assert outcome == "ok"  # the probe let go at once: the page's upgrade was never blocked


def test_run_lighthouse_refuses_cmd_metacharacters_through_a_windows_cmd_shim(monkeypatch):
    import ov.capture.probes.lighthouse as lh

    monkeypatch.setattr(lh.os, "name", "nt")
    with pytest.raises(ValueError, match="cmd.exe"):
        lh.run_lighthouse("http://t/?a=1&calc", command=["C:/npm/lighthouse.CMD"])


def test_run_lighthouse_refuses_whitespace_and_control_characters():
    from ov.capture.probes.lighthouse import run_lighthouse

    for url in ("http://t/\n--config-path=x.js", "http://t/\ta"):
        with pytest.raises(ValueError, match="whitespace"):
            run_lighthouse(url, command=["false"])


def test_a_cmd_shim_with_its_script_beside_it_runs_through_node(tmp_path):
    from ov.capture.probes.lighthouse import _node_command_for_shim

    shim = tmp_path / "lighthouse.cmd"
    shim.write_text("@node ...")
    assert _node_command_for_shim(str(shim), node="node") is None  # no script: keep the shim
    script = tmp_path / "node_modules" / "lighthouse" / "cli" / "index.js"
    script.parent.mkdir(parents=True)
    script.write_text("")
    assert _node_command_for_shim(str(shim), node="node") == ["node", str(script)]
    assert _node_command_for_shim(str(shim), node=None) is None


def test_a_shim_finds_its_script_from_a_bin_folder_or_its_own_text(tmp_path):
    from ov.capture.probes.lighthouse import _node_command_for_shim

    bin_shim = tmp_path / "node_modules" / ".bin" / "lighthouse.cmd"
    bin_shim.parent.mkdir(parents=True)
    bin_shim.write_text("@node ...")
    script = tmp_path / "node_modules" / "lighthouse" / "cli" / "index.js"
    script.parent.mkdir(parents=True)
    script.write_text("")
    assert _node_command_for_shim(str(bin_shim), node="node") == ["node", str(script)]

    shim = tmp_path / "pnpm" / "lighthouse.CMD"
    shim.parent.mkdir()
    target = tmp_path / "pnpm" / "global" / "5" / "lighthouse" / "cli" / "index.js"
    target.parent.mkdir(parents=True)
    target.write_text("")
    shim.write_text('@"%~dp0\\node.exe" "%~dp0\\global\\5\\lighthouse\\cli\\index.js" %*\n')
    assert _node_command_for_shim(str(shim), node="node") == ["node", str(target)]
    (shim.parent / "node.exe").write_text("")
    assert _node_command_for_shim(str(shim), node="node")[0] == str(shim.parent / "node.exe")


def test_delete_is_refused_and_only_ov_refusals_are_quoted():
    from ov.capture.probes.lighthouse import LighthouseRefused, run_lighthouse

    with pytest.raises(LighthouseRefused, match="control"):
        run_lighthouse("http://t/\x7f", command=["false"])


def test_a_script_beside_an_ordinary_folder_is_not_taken(tmp_path):
    from ov.capture.probes.lighthouse import _node_command_for_shim

    shim = tmp_path / "bin" / "lighthouse.cmd"
    shim.parent.mkdir()
    shim.write_text("@node ...")
    stray = tmp_path / "lighthouse" / "cli" / "index.js"
    stray.parent.mkdir(parents=True)
    stray.write_text("")
    assert _node_command_for_shim(str(shim), node="node") is None


def test_plain_spaces_are_encoded_and_control_characters_still_refused(monkeypatch):
    from ov.capture.probes import lighthouse as lh

    seen = []

    def _popen(args, **kwargs):
        seen.append(args)
        raise OSError("stop here")

    monkeypatch.setattr(lh.subprocess, "Popen", _popen)
    for given, passed in (
        ("http://t/a b c", "http://t/a%20b%20c"),
        ("  http://t/a  ", "http://t/a"),
        ("http://t/a%20b c", "http://t/a%20b%20c"),
    ):
        with pytest.raises(OSError):
            lh.run_lighthouse(given, command=["lh"])
        assert passed in seen[-1]
    started = len(seen)
    for url in ("http://t/\n", "http://t/\ta", " http://t/\r", "http://t/ \x7f"):
        with pytest.raises(lh.LighthouseRefused, match="control"):
            lh.run_lighthouse(url, command=["lh"])
    with pytest.raises(lh.LighthouseRefused, match="http"):
        lh.run_lighthouse(" --config-path=x http://t", command=["lh"])
    assert len(seen) == started
