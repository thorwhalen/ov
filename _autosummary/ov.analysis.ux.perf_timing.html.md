# ov.analysis.ux.perf_timing

Load-timing and runtime-cost analysis of the recorded `perf` snapshots (#13).

Beyond the Core Web Vitals the `cwv` analyzer reads, a `perf` snapshot holds
Navigation Timing, paint entries and (on Chromium) `Performance.getMetrics`. This
analyzer turns them into `Finding`s: a slow load event or first
contentful paint (initial-load only, so provisional, as in ``cwv``), a large DOM, and
JS heap growth across the run’s snapshots (a leak hint, needs human review).

### Module Attributes

| [`LOAD_MS`](#ov.analysis.ux.perf_timing.LOAD_MS)           | `cwv` owns LCP).                                                                                             |
|--------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`FCP_MS`](#ov.analysis.ux.perf_timing.FCP_MS)            | web.dev's "good" bound.                                                                                      |
| [`DOM_NODES`](#ov.analysis.ux.perf_timing.DOM_NODES)         | DOM node count past which Lighthouse's `dom-size` audit fails.                                               |
| [`HEAP_GROWTH_RATIO`](#ov.analysis.ux.perf_timing.HEAP_GROWTH_RATIO) | Heap growth between the first and last snapshot (ratio) that is reported, with at least this many snapshots. |
| [`HEAP_FLOOR_BYTES`](#ov.analysis.ux.perf_timing.HEAP_FLOOR_BYTES)  | A heap smaller than this (bytes) is not worth a finding whatever its growth.                                 |

### Functions

| [`analyze_perf_timing`](#ov.analysis.ux.perf_timing.analyze_perf_timing)(ctx)   | Findings for a slow load, a large DOM and heap growth, from the recorded perf snapshots.   |
|-----------------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| [`heap_growth`](#ov.analysis.ux.perf_timing.heap_growth)(heaps)         | Last over first heap size when the series is long enough and big enough (pure).            |
| [`timing_metrics`](#ov.analysis.ux.perf_timing.timing_metrics)(payload)    | `{load, fcp, dom_nodes, heap}` from one perf payload (pure).                               |

### ov.analysis.ux.perf_timing.DOM_NODES *= 1400.0*

DOM node count past which Lighthouse’s `dom-size` audit fails.

### ov.analysis.ux.perf_timing.FCP_MS *= 1800.0*

web.dev’s “good” bound.

* **Type:**
  First Contentful Paint, in ms

### ov.analysis.ux.perf_timing.HEAP_FLOOR_BYTES *= 10000000*

A heap smaller than this (bytes) is not worth a finding whatever its growth.

### ov.analysis.ux.perf_timing.HEAP_GROWTH_RATIO *= 2.0*

Heap growth between the first and last snapshot (ratio) that is reported, with at least this many snapshots.

### ov.analysis.ux.perf_timing.LOAD_MS *= 4000.0*

`cwv` owns LCP).

* **Type:**
  Load event end, in ms, past which the load is reported (a generous bound

### ov.analysis.ux.perf_timing.analyze_perf_timing(ctx)

Findings for a slow load, a large DOM and heap growth, from the recorded perf snapshots.

* **Return type:**
  [`AnalyzerOutput`](ov.analysis.context.html.md#ov.analysis.context.AnalyzerOutput)

### ov.analysis.ux.perf_timing.heap_growth(heaps)

Last over first heap size when the series is long enough and big enough (pure).

```pycon
>>> heap_growth([20e6, 30e6, 50e6])
2.5
>>> heap_growth([20e6, 50e6]) is None
True
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ov.analysis.ux.perf_timing.timing_metrics(payload)

`{load, fcp, dom_nodes, heap}` from one perf payload (pure).

```pycon
>>> timing_metrics({"navigation": {"load": 5200}, "paints": {"first-contentful-paint": 900},
...                 "cdp_metrics": {"Nodes": 2000, "JSHeapUsedSize": 3e6}})
{'load': 5200, 'fcp': 900, 'dom_nodes': 2000, 'heap': 3000000.0}
>>> timing_metrics({})
{'load': None, 'fcp': None, 'dom_nodes': None, 'heap': None}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]
