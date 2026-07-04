# fable-cost-reduction

Cross-tool brief lives at `~/AGENTS.md` (top of the parent chain) -- read that
first. This file adds only what's specific to this project.

## What this is

A small set of Claude Code hooks + one skill that trim Claude Max-plan quota
consumption, scoped narrowly to **terminal CLI sessions running the Fable 5
model** -- every other surface/model is untouched by design.

- `hooks/lib/fable_terminal_gate.py` -- shared detection: is this a terminal
  entrypoint (`CLAUDE_CODE_ENTRYPOINT`), and is the current model Fable 5
  (parsed from the live transcript `.jsonl`, since no hook payload carries the
  active model directly)?
- `hooks/block-huge-reads.py` -- `PreToolUse` guard on `Read`: warns above 500
  lines, denies above 2000, gated fully off unless `fable_terminal_gate`
  returns true. Deliberate reads (explicit `offset`/`limit`) always pass.
- `skills/fable-cost-reduction-mdc/SKILL.md` -- the full accounting of what's a
  real lever vs a debunked myth (1M context has no price premium; MCP schemas
  are deferred by default), and why RTK and a logs-to-SQLite layer were
  deliberately **not** built (see SKILL.md for the bug list and reasoning).

See `docs/settings-json-snippet.md` for the one `settings.json` hook
registration this depends on, and the deploy/sync steps.

## Status

Built, unit-tested (all gate on/off/warn/deny/bypass combinations), and live
on `~/.claude/hooks/` + `~/.claude/skills/` as of 2026-07-04. This repo is the
new source-of-truth copy; sync changes both ways per the docs file.
