# ov.capture.probes.lighthouse

Lighthouse probe: one Lighthouse audit of the run’s entry page, behind `check_requirements` (#13).

Opt-in: only `probes=[..., "lighthouse"]` runs it (`"all"` leaves opt-in probes out).
Skipped with a note under `read_only`. Lighthouse launches its own headless Chrome, so it audits the target URL as an anonymous first visit (not the
session’s logged-in state) and takes tens of seconds; it runs once, at the end of the
run. The probe keeps a small summary – category scores and the failing audits – never
the full report, which embeds screenshots and every request URL.

When the `lighthouse` CLI is not on `PATH` (`npm install -g lighthouse`; `ov check`
says so) the probe adds a note to the run and records nothing. Chrome is found by
Lighthouse itself; set `CHROME_PATH` to point it at a particular one.

### Module Attributes

| [`TIMEOUT_S`](#ov.capture.probes.lighthouse.TIMEOUT_S)    | Seconds one Lighthouse run may take.                                                     |
|---------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`KILL_GRACE_S`](#ov.capture.probes.lighthouse.KILL_GRACE_S) | Seconds Lighthouse gets to close its Chrome after SIGINT, before SIGKILL.                |
| [`PASS_SCORE`](#ov.capture.probes.lighthouse.PASS_SCORE)   | An audit scoring below this is listed as failing (Lighthouse shows < 0.9 as not passed). |
| [`MAX_AUDITS`](#ov.capture.probes.lighthouse.MAX_AUDITS)   | Most failing audits kept per category in the summary.                                    |

### Functions

| [`lighthouse_command`](#ov.capture.probes.lighthouse.lighthouse_command)()                           | The command that runs Lighthouse, or `None` when the CLI is not installed.                                 |
|-------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| [`run_lighthouse`](#ov.capture.probes.lighthouse.run_lighthouse)(url, \*, command[, timeout])    | Run Lighthouse on `url` and return its JSON report.                                                        |
| [`summarize_lighthouse`](#ov.capture.probes.lighthouse.summarize_lighthouse)(report, \*[, max_audits]) | Category scores and the failing audits of a Lighthouse report, the worst `max_audits` per category (pure). |

### Classes

| [`LighthouseProbe`](#ov.capture.probes.lighthouse.LighthouseProbe)()   | Audit the run's target URL once with Lighthouse, at the end of the run.   |
|----------------------------------------------------------------------|---------------------------------------------------------------------------|

### Exceptions

| [`LighthouseRefused`](#ov.capture.probes.lighthouse.LighthouseRefused)   | ov's own refusal to run Lighthouse; its message is quoted in the run's note.   |
|----------------------------------------------------------------------|--------------------------------------------------------------------------------|

### ov.capture.probes.lighthouse.KILL_GRACE_S *= 5*

Seconds Lighthouse gets to close its Chrome after SIGINT, before SIGKILL.

### *class* ov.capture.probes.lighthouse.LighthouseProbe

Bases: [`Probe`](ov.capture.probes.html.md#ov.capture.probes.Probe)

Audit the run’s target URL once with Lighthouse, at the end of the run.

#### finalize(ctx)

Flush accumulated state into artifacts at run end. Default: nothing.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Artifact`](ov.base.html.md#ov.base.Artifact)]

#### *static* find_command()

Seams (tests inject fakes): how to find the CLI, and how to run it.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### *static* runner(url, `*`, command, timeout=180)

Run Lighthouse on `url` and return its JSON report.

Only an `http(s)` URL is audited (anything else could be read as a flag). Lighthouse
runs in its own process group; on timeout the group gets SIGINT first, so Lighthouse
closes the Chrome it launched (which sits in a group of its own), then SIGKILL. A
run that exits non-zero but still printed a report (a `runtimeError`, such as a page
that did not load) returns that report; any other failure raises.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *exception* ov.capture.probes.lighthouse.LighthouseRefused

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

ov’s own refusal to run Lighthouse; its message is quoted in the run’s note.

### ov.capture.probes.lighthouse.MAX_AUDITS *= 10*

Most failing audits kept per category in the summary.

### ov.capture.probes.lighthouse.PASS_SCORE *= 0.9*

An audit scoring below this is listed as failing (Lighthouse shows < 0.9 as not passed).

### ov.capture.probes.lighthouse.TIMEOUT_S *= 180*

Seconds one Lighthouse run may take.

### ov.capture.probes.lighthouse.lighthouse_command()

The command that runs Lighthouse, or `None` when the CLI is not installed.

On Windows npm installs a `lighthouse.cmd` shim, which runs through cmd.exe and would
reparse the URL; when the CLI script can be found from it, `node` runs that script directly.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ov.capture.probes.lighthouse.run_lighthouse(url, `*`, command, timeout=180)

Run Lighthouse on `url` and return its JSON report.

Only an `http(s)` URL is audited (anything else could be read as a flag). Lighthouse
runs in its own process group; on timeout the group gets SIGINT first, so Lighthouse
closes the Chrome it launched (which sits in a group of its own), then SIGKILL. A
run that exits non-zero but still printed a report (a `runtimeError`, such as a page
that did not load) returns that report; any other failure raises.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ov.capture.probes.lighthouse.summarize_lighthouse(report, `*`, max_audits=10)

Category scores and the failing audits of a Lighthouse report, the worst
`max_audits` per category (pure).

```pycon
>>> rep = {"lighthouseVersion": "12.0.0",
...        "categories": {"performance": {"title": "Performance", "score": 0.42,
...                                       "auditRefs": [{"id": "lcp"}, {"id": "fcp"}]}},
...        "audits": {"lcp": {"title": "LCP", "score": 0.1, "scoreDisplayMode": "numeric", "displayValue": "6 s"},
...                   "fcp": {"title": "FCP", "score": 0.95, "scoreDisplayMode": "numeric"}}}
>>> s = summarize_lighthouse(rep)
>>> s["categories"], [a["id"] for a in s["failing"]], s["failing"][0]["categories"]
({'performance': {'title': 'Performance', 'score': 0.42}}, ['lcp'], ['performance'])
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
