# TokenGuard — CLI Reference

Complete reference for all `tokenguard` commands.

---

## Commands

### `tokenguard` / `tokenguard status`

One-shot scan of current AI API connections.

```bash
tokenguard
tokenguard status
tokenguard status --json
```

Resolves configured AI endpoints, scans established TCP connections, checks each against the allowlist, and prints a summary. Returns the number of alert (unauthorized) connections as the exit status.

**Options:**
- `--json` — structured output (reserved, not yet implemented)

---

### `tokenguard watch`

Start the continuous network watchdog.

```bash
tokenguard watch
tokenguard watch --enforce
tokenguard watch --enforce --dry-run
tokenguard watch --daemon
tokenguard watch --quiet
```

Polls active TCP connections at the configured interval (default: 5 seconds). Displays a live terminal dashboard showing allowed and flagged connections.

**Options:**
- `--enforce` — automatically terminate unauthorized processes
- `--dry-run` — show what would be killed without taking action (use with `--enforce`)
- `--daemon` — suppress screen-clear escapes for log-friendly output
- `--quiet` — suppress output unless alerts are present

**Enforce mode behavior:**
1. Displays 3-second countdown before kill
2. Sends SIGTERM, waits 2 seconds
3. Sends SIGKILL if process still alive
4. Verifies process is dead
5. Logs to `~/.tokenguard/kills.jsonl`

Press `Ctrl+C` to stop.

---

### `tokenguard audit`

Run a security audit across all data sources.

```bash
tokenguard audit
```

Three-phase report:

1. **Connection Analysis** — groups unauthorized connections from `connections.jsonl` by process, shows count, targeted hosts, first/last seen
2. **Traffic Analysis** — detects hourly token volume spikes (>3x average) from proxy tap logs
3. **Session Analysis** — flags sessions with >99% output ratio across >10 turns in the last 24 hours

Findings classified as CRITICAL, WARNING, or INFO.

---

### `tokenguard analyze [session-id]`

Analyze token distribution for a session.

```bash
tokenguard analyze                    # latest session
tokenguard analyze abc123             # session matching "abc123"
```

Displays:
- Session metadata (ID, modified date, file size, turn count)
- Token totals with bar charts (input, output, cache write, cache read)
- Output ratio and cache hit rate
- Per-model breakdown ranked by total tokens
- Token flow timeline (last 40 turns)

**Arguments:**
- `session-id` — partial session ID match (optional, defaults to most recent)

---

### `tokenguard top [N]`

Show top N sessions by total token burn.

```bash
tokenguard top          # top 10
tokenguard top 25       # top 25
```

Parses all session files, ranks by total tokens (input + output + cache_create), displays table with burn bars. Shows grand total across all sessions.

**Arguments:**
- `N` — number of sessions to display (default: 10, minimum: 1)

---

### `tokenguard all`

Show all sessions ranked by token burn.

```bash
tokenguard all
```

Same as `tokenguard top` but displays every session with non-zero tokens.

---

### `tokenguard log [N]`

Tail the connection log.

```bash
tokenguard log          # last 50 lines, live
tokenguard log 100      # last 100 lines, live
```

Hands off to `tail -N -f` on `~/.tokenguard/connections.jsonl`. Press `Ctrl+C` to stop.

**Arguments:**
- `N` — number of lines to show initially (default: 50)

---

### `tokenguard help`

Show usage summary.

```bash
tokenguard help
tokenguard --help
tokenguard -h
```

---

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success / no alerts |
| 1 | Invalid argument or command |
| N | `status` command: number of alert connections found |

---

## Python API

TokenGuard can also be used as a library:

```python
from tokenguard.analyzer import find_sessions, parse_session, display_session
from tokenguard.watchdog import run_watchdog, run_status
from tokenguard.audit import run_audit
from tokenguard.config import load_config, get_data_dir

# Find all sessions
sessions = find_sessions()

# Parse a session
events, models = parse_session(sessions[0])

# Load config
config = load_config()
```

### Key Functions

| Module | Function | Purpose |
|--------|----------|---------|
| `analyzer` | `find_sessions(projects_dir)` | Locate all session JSONL files |
| `analyzer` | `parse_session(filepath, max_events)` | Extract per-turn token usage |
| `analyzer` | `display_session(filepath, events, models)` | Print session analysis |
| `analyzer` | `display_top(sessions, n)` | Print top-N session ranking |
| `watchdog` | `run_watchdog(daemon, verbose, enforce, dry_run)` | Start continuous monitor |
| `watchdog` | `run_status(json_output)` | One-shot connection check |
| `watchdog` | `resolve_ai_hosts(endpoints)` | Resolve hostnames to IPs |
| `watchdog` | `is_allowed(conn, allowlist)` | Check connection against rules |
| `watchdog` | `kill_process(conn, dry_run, log_path)` | Terminate unauthorized process |
| `audit` | `run_audit()` | Run full security audit |
| `audit` | `audit_connections(data_dir)` | Analyze connection alerts |
| `audit` | `audit_traffic(data_dir)` | Analyze traffic volume |
| `audit` | `audit_sessions(sessions, hours)` | Analyze session anomalies |
| `config` | `load_config()` | Load merged configuration |
| `config` | `save_default_config()` | Write defaults if absent |
| `config` | `get_data_dir()` | Get/create data directory |
