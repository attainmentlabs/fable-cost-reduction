# settings.json wiring

`~/.claude/settings.json` is per-machine config and is not tracked in this
repo. The only change this project requires there is one `PreToolUse` entry on
the `Read` matcher, merged into the existing hooks array (idempotent -- skip if
already present):

```json
{
  "matcher": "Read",
  "hooks": [
    {
      "type": "command",
      "command": "python3 $HOME/.claude/hooks/logs_to_sqlite.py"
    },
    {
      "type": "command",
      "command": "python3 $HOME/.claude/hooks/block-huge-reads.py"
    }
  ]
}
```

Order matters: `logs_to_sqlite.py` runs first so it gets first crack at
log-shaped files; everything else falls through to `block-huge-reads.py`
untouched.

## Deploy / sync

Files in `hooks/` and `skills/` here are the source of truth. Copy them to the
live locations after any edit:

```bash
cp hooks/block-huge-reads.py ~/.claude/hooks/block-huge-reads.py
cp hooks/lib/model_terminal_gate.py ~/.claude/hooks/lib/model_terminal_gate.py
cp skills/fable-cost-reduction-mdc/SKILL.md ~/.claude/skills/fable-cost-reduction-mdc/SKILL.md
```

Back up the live file first if it has since diverged from this repo.

## If you have other hooks on the same events

If you already have your own `PreToolUse`/`UserPromptSubmit` hooks (e.g. a
reminder-injection hook), gate any behavior you only want on your target model
through `model_terminal_gate.should_apply_gated_behavior(data)` rather than
duplicating its detection logic -- import it from `hooks/lib/` the same way
`block-huge-reads.py` does.
