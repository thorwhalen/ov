# ov.analysis.ux.lighthouse

Lighthouse scores -> findings, from the `lighthouse` probe’s summary (#13).

A Lighthouse category scoring below [`POOR`](#ov.analysis.ux.lighthouse.POOR) (Lighthouse’s own red band) becomes one
[`Finding`](ov.base.html.md#ov.base.Finding), citing the summary and naming its worst failing audits. A lab
audit of an anonymous first visit, so every finding is marked for human review.

### Module Attributes

| [`POOR`](#ov.analysis.ux.lighthouse.POOR)      | Lighthouse colours 0-0.49 red.              |
|------------------------------------------------------------|---------------------------------------------|
| [`MAX_NAMED`](#ov.analysis.ux.lighthouse.MAX_NAMED) | Failing audits named in a finding.          |
| [`CATEGORY`](#ov.analysis.ux.lighthouse.CATEGORY)  | Lighthouse category -> ov finding category. |

### Functions

| [`analyze_lighthouse`](#ov.analysis.ux.lighthouse.analyze_lighthouse)(ctx)   | One finding per Lighthouse category scoring below [`POOR`](#ov.analysis.ux.lighthouse.POOR).   |
|----------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|

### ov.analysis.ux.lighthouse.CATEGORY *= {'accessibility': 'a11y', 'best-practices': 'robustness', 'performance': 'performance', 'seo': 'ux'}*

Lighthouse category -> ov finding category.

### ov.analysis.ux.lighthouse.MAX_NAMED *= 5*

Failing audits named in a finding.

### ov.analysis.ux.lighthouse.POOR *= 0.5*

Lighthouse colours 0-0.49 red.

* **Type:**
  A category score below this (0-1) is reported

### ov.analysis.ux.lighthouse.analyze_lighthouse(ctx)

One finding per Lighthouse category scoring below [`POOR`](#ov.analysis.ux.lighthouse.POOR).

* **Return type:**
  [`AnalyzerOutput`](ov.analysis.context.html.md#ov.analysis.context.AnalyzerOutput)
