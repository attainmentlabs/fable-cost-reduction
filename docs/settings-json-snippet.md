# settings.json wiring

`~/.claude/settings.json` is personal machine config and is not tracked in this
repo. The only change this project requires there is one `PreToolUse` entry on
the `Read` matcher, appended to the existing hooks list (idempotent -- skip if
already present):

```json
{
  "matcher": "Read",
  "hooks": [
    {
      "type": "command",
      "command": "python3 /Users/marcuscyrus/.claude/hooks/block-huge-reads.py"
    }
  ]
}
```

## Deploy / sync

Files in `hooks/` and `skills/` here are the source of truth. Copy them to the
live locations after any edit:

```bash
cp hooks/block-huge-reads.py ~/.claude/hooks/block-huge-reads.py
cp hooks/lib/fable_terminal_gate.py ~/.claude/hooks/lib/fable_terminal_gate.py
cp skills/fable-cost-reduction-mdc/SKILL.md ~/.claude/skills/fable-cost-reduction-mdc/SKILL.md
```

Back up the live file first if it has since diverged.

## Relationship to `hermes-style-learning-brain`

`~/.claude/hooks/brief-reminder.py` also carries a small Fable-in-terminal
condensed-reminder branch (gated through `fable_terminal_gate`), but that file's
canonical home is the `attainmentlabs/hermes-style-learning-brain` repo, not
this one. Don't duplicate it here -- any future edit to that branch goes
through a PR on that repo.
