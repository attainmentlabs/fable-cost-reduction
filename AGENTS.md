# fable-cost-reduction

Context file for AI coding agents (Claude Code, Codex, Cursor, etc.) working
in this repo. Humans: see [README.md](README.md).

## What this is

A small set of Claude Code hooks, plus one skill file, that:

1. Guard against a real Claude Code `Read`-tool failure mode (silent partial
   reads on large files with no signal anything was missed).
2. Document, with sources, which Claude Code cost/quota-reduction techniques
   are real versus mythical.

Everything is scoped through `hooks/lib/model_terminal_gate.py` so it only
fires for a terminal CLI session on one specific model (configurable via the
`MODEL_GATE_PREFIX` env var, defaults to Claude "Fable 5") -- every other
surface/model is left untouched by design.

## Conventions

- Pure Python 3 standard library, no dependencies.
- Every hook fails open: any error, missing file, or gate-uncertainty means
  "do nothing," never "block."
- Changes here don't take effect on a live Claude Code install until synced --
  see [`docs/settings-json-snippet.md`](docs/settings-json-snippet.md).
- Normal PR workflow: branch, PR, review, merge. No direct pushes to `main`
  once a change touches existing content (this repo's own initial scaffold
  commit is the one exception, since there was nothing prior to protect).
