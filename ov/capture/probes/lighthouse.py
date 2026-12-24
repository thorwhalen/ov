"""Lighthouse probe: one Lighthouse audit of the run's entry page, behind ``check_requirements`` (#13).

Opt-in: only ``probes=[..., "lighthouse"]`` runs it (``"all"`` leaves opt-in probes out).
Skipped with a note under ``read_only``. Lighthouse launches its own headless Chrome, so it audits the target URL as an anonymous first visit (not the
session's logged-in state) and takes tens of seconds; it runs once, at the end of the
run. The probe keeps a small summary -- category scores and the failing audits -- never
the full report, which embeds screenshots and every request URL.

When the ``lighthouse`` CLI is not on ``PATH`` (``npm install -g lighthouse``; ``ov check``
says so) the probe adds a note to the run and records nothing. Chrome is found by
Lighthouse itself; set ``CHROME_PATH`` to point it at a particular one.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
from typing import Any, Callable
from urllib.parse import urlsplit

from ...base import Artifact
from . import Probe, ProbeContext, register_probe

#: Seconds one Lighthouse run may take.
TIMEOUT_S = 180
#: Characters cmd.exe gives a meaning to, refused in a URL when Lighthouse is an npm ``.cmd`` shim.
_CMD_META = frozenset('&|<>^%"!()')
_SHIM_SUFFIXES = (".cmd", ".bat")
#: ``"%~dp0\\<path>\\lighthouse\\cli\\index.js"`` (or ``%dp0%``) as a shim spells it.
_SHIM_SCRIPT = re.compile(
    r'"%(?:~dp0|dp0%)\\?([^"%]*?lighthouse[\\/]cli[\\/]index\.js)"', re.IGNORECASE
)
_SHIM_READ_CHARS = 20_000
#: Seconds Lighthouse gets to close its Chrome after SIGINT, before SIGKILL.
KILL_GRACE_S = 5
#: An audit scoring below this is listed as failing (Lighthouse shows < 0.9 as not passed).
PASS_SCORE = 0.9
#: Most failing audits kept per category in the summary.
MAX_AUDITS = 10


class LighthouseRefused(ValueError):
    """ov's own refusal to run Lighthouse; its message is quoted in the run's note."""


def lighthouse_command() -> list[str] | None:
    """The command that runs Lighthouse, or ``None`` when the CLI is not installed.

    On Windows npm installs a ``lighthouse.cmd`` shim, which runs through cmd.exe and would
    reparse the URL; when the CLI script can be found from it, ``node`` runs that script directly.
    """
    path = shutil.which("lighthouse")
    if not path:
        return None
    return _node_command_for_shim(path, node=shutil.which("node")) or [path]


def _node_command_for_shim(path: str, *, node: str | None) -> list[str] | None:
    """``[node, <the CLI script>]`` for a ``.cmd``/``.bat`` shim whose script is found, else None.

    Looked for: beside the shim (npm's global layout), at the path
    the shim's own text names (pnpm), then beside a ``node_modules/.bin`` folder.
    A ``node.exe`` beside the shim is preferred, as the shim itself does.

    >>> _node_command_for_shim("/usr/bin/lighthouse", node="node") is None
    True
    """
    if not node or not path.lower().endswith(_SHIM_SUFFIXES):
        return None
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    candidates = [
        os.path.join(folder, "node_modules", "lighthouse", "cli", "index.js"),
        *_scripts_named_in(path),
    ]
    if (
        os.path.basename(folder) == ".bin"
    ):  # node_modules/.bin: the package is beside it
        candidates.append(
            os.path.join(os.path.dirname(folder), "lighthouse", "cli", "index.js")
        )
    script = next((c for c in candidates if os.path.isfile(c)), None)
    if script is None:
        return None
    local_node = os.path.join(folder, "node.exe")
    return [local_node if os.path.isfile(local_node) else node, script]


def _scripts_named_in(shim: str) -> list[str]:
    """The Lighthouse CLI scripts a shim's text points at, relative to its own folder."""
    try:
        with open(shim, encoding="utf-8", errors="replace") as handle:
            text = handle.read(_SHIM_READ_CHARS)
    except OSError:
        return []
    return [
        os.path.normpath(
            os.path.join(os.path.dirname(shim), *found.replace("\\", "/").split("/"))
        )
        for found in _SHIM_SCRIPT.findall(text)
    ]


def _unsafe_for_shim(url: str, command: list[str], *, windows: bool) -> bool:
    """Whether ``url`` would be reparsed by cmd.exe: a Windows ``.cmd``/``.bat`` command and a URL
    with characters cmd.exe gives a meaning to.

    >>> _unsafe_for_shim("http://t/?a=1&b=2", ["lighthouse.CMD"], windows=True)
    True
    >>> _unsafe_for_shim("http://t/a%20b", ["lighthouse.cmd"], windows=True)
    True
    >>> _unsafe_for_shim("http://t/?a=1", ["lighthouse.cmd"], windows=True)
    False
    >>> _unsafe_for_shim("http://t/?a=1&b=2", ["node", "index.js"], windows=True)
    False
    >>> _unsafe_for_shim("http://t/?a=1&b=2", ["lighthouse.cmd"], windows=False)
    False
    """
    return (
        windows
        and command[0].lower().endswith(_SHIM_SUFFIXES)
        and bool(set(url) & _CMD_META)
    )


def run_lighthouse(
    url: str, *, command: list[str], timeout: float = TIMEOUT_S
) -> dict[str, Any]:
    """Run Lighthouse on ``url`` and return its JSON report.

    Only an ``http(s)`` URL is audited (anything else could be read as a flag). Lighthouse
    runs in its own process group; on timeout the group gets SIGINT first, so Lighthouse
    closes the Chrome it launched (which sits in a group of its own), then SIGKILL. A
    run that exits non-zero but still printed a report (a ``runtimeError``, such as a page
    that did not load) returns that report; any other failure raises.
    """
    # As a browser does: spaces at the ends are dropped, spaces inside are encoded.
    url = url.strip(" ").replace(" ", "%20")
    if urlsplit(url).scheme not in ("http", "https"):
        raise LighthouseRefused("lighthouse audits only http(s) URLs")
    if any(
        ord(c) <= 0x20 or ord(c) == 0x7F for c in url
    ):  # urlsplit drops tabs and newlines; the argv would not
        raise LighthouseRefused(
            "lighthouse audits only URLs without whitespace or control characters"
        )
    if _unsafe_for_shim(url, command, windows=os.name == "nt"):
        # only when the CLI script was not found beside npm's .cmd shim (see lighthouse_command)
        raise LighthouseRefused(
            "on Windows, a URL with cmd.exe metacharacters cannot go through lighthouse.cmd"
        )
    proc = subprocess.Popen(
        [
            *command,
            url,
            "--output=json",
            "--output-path=stdout",
            "--quiet",
            "--chrome-flags=--headless=new",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        start_new_session=os.name != "nt",  # POSIX: its own process group, ended as one
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _end_process_tree(proc)
        try:
            proc.communicate(timeout=KILL_GRACE_S)
        except subprocess.TimeoutExpired:  # a descendant outside the group holds stdout
            pass
        raise
    try:
        report = json.loads(out)
    except ValueError:
        raise RuntimeError(
            f"lighthouse exited {proc.returncode} without a report"
        ) from None
    if not isinstance(report, dict):
        raise RuntimeError(
            f"lighthouse printed a {type(report).__name__}, not a report"
        )
    if proc.returncode != 0 and not report.get("runtimeError"):
        raise RuntimeError(f"lighthouse exited {proc.returncode}")
    return report


def _end_process_tree(proc: subprocess.Popen) -> None:
    """End ``proc`` and what it launched. On POSIX its process group gets SIGINT, which every
    chrome-launcher version handles by closing the Chrome it started (in a group of its own), then,
    after ``KILL_GRACE_S``, SIGKILL whatever is left in the group. On Windows ``taskkill /T /F``
    ends the whole tree."""
    if os.name == "nt":
        try:
            done = subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
                timeout=KILL_GRACE_S,
            )
            if done.returncode != 0:
                proc.kill()
        except (subprocess.TimeoutExpired, OSError):
            proc.kill()
        return
    try:
        os.killpg(proc.pid, signal.SIGINT)
        proc.wait(timeout=KILL_GRACE_S)
    except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def summarize_lighthouse(
    report: dict[str, Any], *, max_audits: int = MAX_AUDITS
) -> dict[str, Any]:
    """Category scores and the failing audits of a Lighthouse report, the worst
    ``max_audits`` per category (pure).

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
        categories[cat_id] = {
            "title": cat.get("title", cat_id),
            "score": cat.get("score"),
        }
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
    kept, per_category = [], {}
    for audit in failing:  # the worst ``max_audits`` of each category
        cats = audit["categories"] or [""]
        if any(per_category.get(c, 0) < max_audits for c in cats):
            kept.append(audit)
        for c in cats:
            per_category[c] = per_category.get(c, 0) + 1
    return {
        "lighthouseVersion": report.get("lighthouseVersion"),
        "categories": categories,
        "failing": kept,
        "runtimeError": (report.get("runtimeError") or {}).get("code"),
    }


@register_probe("lighthouse", produces=("lighthouse",), opt_in=True)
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
        if ctx.read_only:
            ctx.run.notes.append(
                "lighthouse probe skipped: read_only is on, and Lighthouse's own Chrome is outside its request blocking"
            )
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
            reason = (
                f": {error}" if isinstance(error, LighthouseRefused) else ""
            )  # our own refusals say why
            ctx.run.notes.append(
                f"lighthouse probe failed: {type(error).__name__}{reason}"
            )
            return []
        if summary["runtimeError"]:
            ctx.run.notes.append(
                f"lighthouse reported a runtime error: {summary['runtimeError']}"
            )
        art = ctx.store.put_artifact(
            json.dumps(summary, indent=2).encode("utf-8"),
            kind="lighthouse",
            content_type="application/json",
            meta={"url": ctx.url(url)},
        )
        return [art]
