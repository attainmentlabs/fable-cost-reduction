#!/usr/bin/env python3
"""PreToolUse hook (Read): block/warn on huge full-file reads, gated model+terminal only.

Fires ONLY when both gates hold (terminal CLI + the gated model, via
model_terminal_gate.py, defaulting to Claude "Fable 5"); every other
surface/model reads files exactly as before, untouched.

Why this exists: Claude Code's Read tool has a documented ~2,000-line cap that does
NOT reliably self-enforce (confirmed bug, upstream issue #6910: a 20,010-line file
was attempted whole and errored instead of auto-truncating). Worse, a separate
confirmed bug (#28783) shows a file can land in an "ambiguous preview" tier where
Claude reads only PART of it with NO signal anything is missing, and proceeds as if
it read everything -- instructions/guardrails in the unread tail silently vanish.

This hook is a genuine MITIGATION for that failure mode, not just a cost lever: it
forces an EXPLICIT decision point (search first, or confirm the full read is really
needed) instead of a silent partial read. Mirrors the community `smart-read` plugin
pattern (corca-ai/claude-plugins): warn above WARN_LINES, deny above DENY_LINES
unless the call already specifies an offset/limit (meaning the agent is already
being deliberate, not blindly reading top-to-bottom).

Residual risk: if the agent's follow-up targeted search misses the right term,
content is still missed -- just with an explicit prompt to search rather than a
silent gap. Documented in fable-cost-reduction-mdc skill.

Fully fail-open: any error, missing file, or gate-uncertainty -> allow the read
unmodified. Never blocks outside the gated terminal+model combination.

Runs second in the Read hook list, after logs_to_sqlite.py: a large log file
gets its own db-conversion deny message from that hook first, so this one
backs off (via _already_converted_to_sqlite below) rather than piling a
second, conflicting deny reason ("go query SQLite" vs "go Grep this") onto
the same file."""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

WARN_LINES = 500
DENY_LINES = 2000
LOGS_TO_SQLITE_CACHE_DIR = os.path.expanduser("~/.claude/.logs-to-sqlite-cache")


def _already_converted_to_sqlite(file_path):
    """True if logs_to_sqlite.py already built (or would find cached) a db for
    this exact file+size+mtime. Mirrors that hook's own cache-key formula so
    this stays a read-only check with no import coupling between the two
    hooks. Fail-open to False (i.e. still apply this hook's own logic) on any
    error -- worst case is a redundant warn/deny, never a missed one."""
    try:
        st = os.stat(file_path)
        raw = f"{os.path.abspath(file_path)}:{st.st_size}:{st.st_mtime_ns}"
        key = hashlib.sha1(raw.encode("utf-8")).hexdigest()
        return os.path.exists(os.path.join(LOGS_TO_SQLITE_CACHE_DIR, f"{key}.db"))
    except Exception:
        return False


def _count_lines(path, cap):
    """Count lines up to cap+1 (we only need to know if it EXCEEDS the threshold,
    not the exact count for huge files) so this stays fast even on giant files."""
    n = 0
    try:
        with open(path, "rb") as f:
            for _ in f:
                n += 1
                if n > cap:
                    return n
    except Exception:
        return -1
    return n


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    try:
        import model_terminal_gate as gate
        if not gate.should_apply_gated_behavior(data):
            sys.exit(0)
    except Exception:
        sys.exit(0)  # fail-open: any gate error -> do nothing

    try:
        tool_input = data.get("tool_input") or {}
        file_path = tool_input.get("file_path") or ""
        if not file_path or not os.path.exists(file_path):
            sys.exit(0)
        # Already deliberate (offset/limit set) -> the agent is already being
        # targeted, not blindly reading top-to-bottom. Don't interfere.
        if tool_input.get("offset") or tool_input.get("limit"):
            sys.exit(0)
        if _already_converted_to_sqlite(file_path):
            sys.exit(0)  # logs_to_sqlite.py already denied+redirected this one

        line_count = _count_lines(file_path, DENY_LINES)
        if line_count < 0:
            sys.exit(0)  # couldn't read it ourselves -> let the real Read tool try

        if line_count > DENY_LINES:
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": (
                        f"[model-terminal-gate] {file_path} is over {DENY_LINES} lines. "
                        "A full read here has a confirmed Claude Code failure mode: "
                        "large reads can silently truncate with no signal anything "
                        "was missed. Use Grep to find the relevant section, then Read "
                        "with an explicit offset/limit around it -- or re-invoke Read "
                        "with offset=1,limit=<N> if you specifically need the full "
                        "file and accept the cost."
                    ),
                }
            }))
        elif line_count > WARN_LINES:
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "additionalContext": (
                        f"[model-terminal-gate] {file_path} is {line_count}+ lines. "
                        "Consider Grep for the relevant section instead of a full "
                        "read if you don't need the whole file."
                    ),
                }
            }))
        # else: small file, no output, allow silently.
    except Exception:
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
