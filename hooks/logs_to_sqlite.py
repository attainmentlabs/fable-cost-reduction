#!/usr/bin/env python3
"""PreToolUse hook (Read): convert large log files to a queryable SQLite db
instead of dumping every line into context. Gated model+terminal only, via
model_terminal_gate (see hooks/lib/) -- every other surface/model reads log
files exactly as before, untouched.

Why this exists: reading a multi-thousand-line log file into context to find
a handful of errors is expensive and mostly noise. Converting it to SQLite
once (cached by file path + size + mtime, so an unchanged file is never
re-parsed) lets the agent run a targeted query instead of reading everything.

Scope, deliberately narrow: only fires on files that look like logs (a
`.log` extension, or a common log-ish filename like app.log/access.log/
error.log/debug.log/server.log) AND exceed LINE_THRESHOLD lines. Small logs
just get read normally -- converting a 40-line log to SQLite is pure
overhead for no benefit.

Parsing is a best-effort generic pattern (leading timestamp + level word),
with every line still captured verbatim in a `raw` column when the pattern
doesn't match -- so nothing is silently dropped, unlike a hand-tailored
single-format parser. This is NOT a universal log parser: a log format wildly
unlike "timestamp level message" will just populate `raw` for every row,
which is still fully queryable (LIKE / substring search), just without
structured ts/level columns.

Known residual risk (documented, not solved): a bad or overly narrow SQL
query can silently return zero rows and look like a clean "no errors found"
answer. The denial message below tells the agent to sanity-check
`SELECT COUNT(*) FROM log_lines` before trusting a targeted query's result.

Fully fail-open: any error, missing sqlite3 module, or parse failure -> do
nothing, let the real Read tool handle the file normally."""
import hashlib
import json
import os
import re
import sqlite3
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

LINE_THRESHOLD = 1000
LOG_EXT = {".log"}
# Substrings, not suffixes: catches rotated/suffixed variants (app.log.1,
# access.log.gz, app.log.2026-07-04) and no-dot Apache-style names
# (error_log, access_log) that the plain ".log" extension check above misses.
# A pure endswith() check here would be redundant with LOG_EXT, since every
# hint here already ends in ".log" -- `in` is what actually broadens coverage.
LOG_NAME_HINTS = (
    "app.log", "access.log", "error.log", "debug.log", "server.log",
    "access_log", "error_log",
)
CACHE_DIR = os.path.expanduser("~/.claude/.logs-to-sqlite-cache")
CACHE_STALE_SECS = 7 * 86400  # prune cached dbs untouched for a week

# timestamp (ISO-ish or common syslog-ish) + optional level word + rest of line
LINE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})?"
    r"\s*(?:\[?(?P<level>DEBUG|INFO|WARN(?:ING)?|ERROR|FATAL|TRACE)\]?)?\s*(?P<msg>.*)$"
)


def _looks_like_log(file_path):
    base = os.path.basename(file_path).lower()
    _, ext = os.path.splitext(base)
    if ext in LOG_EXT:
        return True
    return any(hint in base for hint in LOG_NAME_HINTS)


def _count_lines(path, cap):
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


def _cache_key(path):
    try:
        st = os.stat(path)
        raw = f"{os.path.abspath(path)}:{st.st_size}:{st.st_mtime_ns}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()
    except Exception:
        return None


def _ensure_cache_dir():
    """Create the cache dir with owner-only permissions (log content can carry
    secrets/PII) and prune dbs untouched for a week, so this doesn't grow
    unbounded. Mirrors the stale-pruning pattern used elsewhere in this repo's
    sibling hooks (e.g. the skill-signal-drain cursor dir)."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    try:
        os.chmod(CACHE_DIR, 0o700)
    except Exception:
        pass
    try:
        now = time.time()
        for fn in os.listdir(CACHE_DIR):
            fp = os.path.join(CACHE_DIR, fn)
            try:
                if now - os.path.getmtime(fp) > CACHE_STALE_SECS:
                    os.remove(fp)
            except Exception:
                pass
    except Exception:
        pass


def _build_db(path, db_path):
    """Parse the file into log_lines(line_no, ts, level, message, raw).
    Every line lands in `raw` regardless of whether the pattern matched, so
    nothing is silently dropped even on an unrecognized log format.

    tmp_path is unique per process (pid-suffixed): two concurrent hook
    invocations building the same db (e.g. two Fable-terminal sessions
    reading the same log file at once) must never share one temp file --
    that would interleave writes into a corrupted db, exactly the kind of
    silent-wrong-answer failure mode this hook exists to avoid. Last
    successful os.replace() wins; that's fine, both builds parse the same
    source file to the same result."""
    tmp_path = f"{db_path}.{os.getpid()}.tmp"
    if os.path.exists(tmp_path):
        os.remove(tmp_path)
    conn = sqlite3.connect(tmp_path)
    try:
        conn.execute(
            "CREATE TABLE log_lines (line_no INTEGER, ts TEXT, level TEXT, "
            "message TEXT, raw TEXT)"
        )
        rows = []
        with open(path, "r", errors="replace") as f:
            for i, line in enumerate(f, start=1):
                raw = line.rstrip("\n")
                m = LINE_RE.match(raw)
                ts = m.group("ts") if m else None
                level = m.group("level") if m else None
                msg = m.group("msg") if m else raw
                rows.append((i, ts, level, msg, raw))
                if len(rows) >= 5000:
                    conn.executemany(
                        "INSERT INTO log_lines VALUES (?, ?, ?, ?, ?)", rows
                    )
                    rows = []
        if rows:
            conn.executemany("INSERT INTO log_lines VALUES (?, ?, ?, ?, ?)", rows)
        conn.execute("CREATE INDEX idx_level ON log_lines(level)")
        conn.commit()
    finally:
        conn.close()
    os.replace(tmp_path, db_path)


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
        sys.exit(0)

    try:
        tool_input = data.get("tool_input") or {}
        file_path = tool_input.get("file_path") or ""
        if not file_path or not os.path.exists(file_path):
            sys.exit(0)
        if tool_input.get("offset") or tool_input.get("limit"):
            sys.exit(0)  # already a deliberate targeted read, don't interfere
        if not _looks_like_log(file_path):
            sys.exit(0)  # not a log file -> leave it to block-huge-reads.py

        line_count = _count_lines(file_path, LINE_THRESHOLD)
        if line_count < 0 or line_count <= LINE_THRESHOLD:
            sys.exit(0)  # small enough, just read it normally

        key = _cache_key(file_path)
        if not key:
            sys.exit(0)
        _ensure_cache_dir()
        db_path = os.path.join(CACHE_DIR, f"{key}.db")
        if not os.path.exists(db_path):
            _build_db(file_path, db_path)

        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    f"[model-terminal-gate] {file_path} looks like a log file "
                    f"with {line_count}+ lines. Converted to a queryable SQLite "
                    f"db instead of reading it raw: {db_path}\n"
                    "Query it (e.g. `sqlite3 " + db_path + " \"SELECT COUNT(*) "
                    "FROM log_lines;\"` first to sanity-check the row count, "
                    "THEN a targeted query like `WHERE level='ERROR'` or "
                    "`WHERE message LIKE '%pattern%'`). A query that's too "
                    "narrow can silently return zero rows and look like a "
                    "clean result -- always check the total count first."
                ),
            }
        }))
    except Exception:
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
