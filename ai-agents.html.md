# For AI agents

`ov` ships artifacts for coding agents alongside its code. This page lists
them, says where each lives in the repository, and points at the
machine-readable copies of this documentation.

## Skills

Skills are folders holding a `SKILL.md` (the [Agent Skills](https://agentskills.io) format): a description that tells an agent when to use it and a body with the procedure. Install one into your agent with `gh skill` (any host: `--agent claude-code`, `copilot`, `cursor`, `codex`, `gemini`), or use the copy bundled in the wheel.

### `ov-analyze-arch`

How to run ov’s deterministic architecture-reconstruction analyzers and turn the scored facts into a rebuild blueprint (reconstruct) or an architecture audit (review). Load this for the software-design lens: framework/rendering/state/routing detection, source-map recovery, API surface synthesis, dependency/CVE flags.

Source: [`.claude/skills/ov-analyze-arch`](https://github.com/thorwhalen/ov/tree/HEAD/.claude/skills/ov-analyze-arch).

### `ov-analyze-ux`

How to run ov’s deterministic UX + accessibility analyzers, assemble a grounded evidence bundle, and add narrative UX judgment as the host. Load this for the UX lens: accessibility audit, contrast, Core Web Vitals, form friction, Nielsen heuristics, and severity-ranked usability findings with fixes.

Source: [`.claude/skills/ov-analyze-ux`](https://github.com/thorwhalen/ov/tree/HEAD/.claude/skills/ov-analyze-ux).

### `ov-capture`

How to run an `ov` capture session against a web app — launch the browser, choose which probes to enable, and inspect the resulting artifact store. Load this when you are capturing a target with ov (step 1 of study-web-app), choosing probes, or looking at what was captured.

Source: [`.claude/skills/ov-capture`](https://github.com/thorwhalen/ov/tree/HEAD/.claude/skills/ov-capture).

### `ov-operate`

How to drive a web app with ov’s operate primitives — read affordances, choose and execute the next action, log per-step intent, and detect no-progress. Load this when you (the host) are driving a journey: crawling, pursuing a goal (signup/checkout), or replaying a script, and need the perceive→decide→act→record loop.

Source: [`.claude/skills/ov-operate`](https://github.com/thorwhalen/ov/tree/HEAD/.claude/skills/ov-operate).

### `ov-report`

How to render ov’s Markdown report sections and produce the single agent-consumable synopsis. Load this for the final step of study-web-app — turning analyzed findings into reports and a deduplicated synopsis.json + SYNOPSIS.md.

Source: [`.claude/skills/ov-report`](https://github.com/thorwhalen/ov/tree/HEAD/.claude/skills/ov-report).

### `study-web-app`

Study, audit, reverse-engineer, or review a web app or website end-to-end with the `ov` tool. Use whenever the user says things like “go study this app”, “audit this site’s UX”, “reconstruct this frontend”, “what’s this site built with”, “review our web app”, “analyze the accessibility of this page”, or hands you a URL to investigate. You (the host agent) are the manager: you plan the journey, call ov’s deterministic tools, reason over the grounded evidence, and assemble the report. ov supplies the hands (drive) and eyes (observe + analyze); you supply the control loop.

Source: [`.claude/skills/study-web-app`](https://github.com/thorwhalen/ov/tree/HEAD/.claude/skills/study-web-app).

## Instruction files

Files agents read before working in this repository.

- [`CLAUDE.md`](https://github.com/thorwhalen/ov/tree/HEAD/CLAUDE.md): read by Claude Code

## Machine-readable documentation

This site publishes the same documentation in forms that fit an agent’s context window:

- [`llms.txt`](https://thorwhalen.github.io/ov/llms.txt): an index of every page with a one-line description ([llms.txt](https://llmstxt.org) format)
- [`ov.md`](https://thorwhalen.github.io/ov/ov.md): the whole documentation as one Markdown file
- `<page>.html.md`: a rendered Markdown twin of every page, advertised from each page’s `<head>` with `<link rel="alternate" type="text/markdown">`
- [`objects.inv`](https://thorwhalen.github.io/ov/objects.inv): the Sphinx inventory: a symbol-to-URL index (`sphobjinv convert plain objects.inv -`)
