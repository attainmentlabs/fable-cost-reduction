"""Shared gate: is this turn running in the TERMINAL, on FABLE 5?

Built 2026-07-04 for the Fable-cost-reduction hooks (RTK, block-huge-reads, lean
reminders). Both conditions must hold before any of those behavioral levers fire;
everything else (Claude Desktop app, any other model, any other surface) is
untouched.

Terminal detection: CLAUDE_CODE_ENTRYPOINT is NOT in Anthropic's official env-var
docs (confirmed via research 2026-07-04) -- treat as moderate-confidence, not a
guaranteed-stable API across versions. Directly observed values: "claude-desktop"
in the Desktop app. Terminal CLI is expected to read "cli" (per the related,
officially-documented OTEL attribute app.entrypoint enum: cli, sdk-cli, sdk-ts,
sdk-py, claude-vscode). Fail-open to "not terminal" on anything unexpected, so an
unrecognized value never accidentally triggers a Fable-only behavior elsewhere.

Model detection: no PreToolUse/UserPromptSubmit hook payload includes the current
model (confirmed 2026-07-04) -- only SessionStart's stdin does, and that goes stale
after a mid-session /model switch. The only way to stay correct is re-parsing the
transcript .jsonl (path given to every hook call as transcript_path) for the most
recent assistant message's message.model field, scanning from the end of file.

Fully fail-open: any error anywhere -> both checks return False (never apply a
Fable-only behavior on uncertain/missing data)."""
import json
import os

TERMINAL_ENTRYPOINTS = {"cli"}
FABLE_MODEL_PREFIX = "claude-fable-5"


def is_terminal_entrypoint(entrypoint=None):
    try:
        val = entrypoint if entrypoint is not None else os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
        return str(val).strip().lower() in TERMINAL_ENTRYPOINTS
    except Exception:
        return False


def current_model_from_transcript(transcript_path, max_lines_from_end=400):
    """Scan the transcript .jsonl from the end for the most recent assistant
    message's model field. Bounded scan (max_lines_from_end) so a huge transcript
    doesn't make every hook call slow. Returns "" on any error or if not found."""
    try:
        if not transcript_path or not os.path.exists(transcript_path):
            return ""
        with open(transcript_path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            # Read a bounded tail chunk; average line length assumption is generous
            chunk_size = min(size, max(65536, max_lines_from_end * 400))
            f.seek(max(0, size - chunk_size))
            tail = f.read()
        lines = tail.decode("utf-8", errors="replace").splitlines()
        for line in reversed(lines[-max_lines_from_end:]):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if obj.get("type") != "assistant":
                continue
            model = (obj.get("message") or {}).get("model")
            if model:
                return str(model)
        return ""
    except Exception:
        return ""


def is_fable_model(transcript_path):
    try:
        model = current_model_from_transcript(transcript_path)
        return model.startswith(FABLE_MODEL_PREFIX)
    except Exception:
        return False


def should_apply_fable_terminal_behavior(data):
    """data: the hook's parsed stdin JSON dict. Returns True only when BOTH the
    terminal entrypoint and the Fable model are confirmed. Fail-open to False."""
    try:
        data = data or {}
        if not is_terminal_entrypoint():
            return False
        tp = data.get("transcript_path")
        return is_fable_model(tp)
    except Exception:
        return False
