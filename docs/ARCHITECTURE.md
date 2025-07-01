# TokenGuard — Architecture

## Overview

TokenGuard has two independent entry points that share state through the filesystem: a Python CLI and an Electron GUI dashboard. Neither requires the other to run.

```
┌─────────────────────────────────────────────────────────────┐
│                        USER                                 │
│                                                             │
│   tokenguard (CLI)              GUI (Electron)             │
│   python -m tokenguard          cd gui && npm start        │
└───────────┬─────────────────────────────┬───────────────────┘
            │                             │
            ▼                             ▼
┌─────────────────────┐       ┌──────────────────────┐
│   Python Package    │       │   Electron Main       │
│   tokenguard/       │       │   gui/main.js         │
│                     │       │                       │
│  __main__.py        │       │  IPC handlers         │
│  config.py          │       │  getConnections()     │
│  watchdog.py        │       │  getProcesses()       │
│  analyzer.py        │       │  getSessionStats()    │
│  audit.py           │       │  getAlertLog()        │
└─────────┬───────────┘       └──────────┬────────────┘
          │                              │
          └──────────┬───────────────────┘
                     │
                     ▼
            ┌─────────────────┐
            │  ~/.tokenguard/ │  (shared filesystem state)
            │                 │
            │  config.json    │
            │  connections.jsonl
            │  kills.jsonl    │
            │  traffic.jsonl  │  (proxy tap only)
            └─────────────────┘
```

## Python CLI Layers

### `__main__.py` — Command Router

Thin entry point. Parses `sys.argv`, initializes config and data directory, then delegates to the appropriate module. No business logic lives here.

```
tokenguard watch   →  watchdog.run_watchdog()
tokenguard audit   →  audit.run_audit()
tokenguard analyze →  analyzer.parse_session() + analyzer.display_session()
tokenguard top     →  analyzer.find_sessions() + analyzer.display_top()
tokenguard log     →  os.execvp("tail", ...)  # hands off to tail
```

### `config.py` — Configuration

Owns the default config schema and handles merging user overrides. Key responsibilities:

- `DEFAULT_CONFIG` — source of truth for all config keys and defaults
- `save_default_config()` — creates `~/.tokenguard/config.json` on first run if absent
- `load_config()` — reads user config, merges with defaults (user keys win)
- `get_data_dir()` — returns and creates `~/.tokenguard/` path

Config is read fresh at the start of each command invocation. The GUI reads the config file directly.

### `watchdog.py` — Network Monitor

Polls active TCP connections and matches them against known AI endpoint IPs.

**Startup flow:**
1. Load config
2. Resolve AI hostnames → IP addresses via `socket.getaddrinfo()` (builds `ip_to_host` map)
3. Enter polling loop

**Per-poll cycle:**
1. Enumerate established TCP connections (psutil preferred, `ss` fallback)
2. Filter to connections whose remote IP is in `ip_to_host`
3. Fetch process name, full cmdline, username for each (from psutil or `/proc/<pid>/comm`)
4. Deduplicate by `(pid, remote_host)` tuple
5. Run each connection through allowlist matching
6. Append every connection to `connections.jsonl` (allowed flag, timestamp)
7. For alerts: display prominently; optionally kill the process (enforce mode)

**Allowlist logic (`is_allowed`):**
- `process` key — substring match against process name (case insensitive)
- `cmdline` key — substring match against full command line (case insensitive)
- Both specified — both must match
- First matching rule wins; returns `(True, note)` or `(False, "")`

**Enforce mode kill sequence:**
1. Verify PID still matches expected process name (guards PID reuse race)
2. `SIGTERM` — 2 second grace period
3. `SIGKILL` if process still alive
4. Confirm dead via `os.kill(pid, 0)` (raises OSError if gone)
5. Log kill result to `kills.jsonl`

**psutil fallback (`get_connections_ss`):**
When psutil is unavailable, runs `ss -tnp state established`, parses output, reads process info from `/proc/<pid>/comm` and `/proc/<pid>/cmdline`. Slightly less detail (no username).

### `analyzer.py` — Session Parser

Reads Claude Code session JSONL files. Each file is a newline-delimited stream of conversation events.

**Data extraction:**
- Filters to `type == "assistant"` events (these carry token usage)
- Extracts `usage.input_tokens`, `usage.output_tokens`, `usage.cache_creation_input_tokens`, `usage.cache_read_input_tokens`
- Groups by `message.model` for per-model breakdown
- Collects per-turn event list for timeline visualization

**Session discovery (`find_sessions`):**
- Walks `~/.claude/projects/` recursively for `*.jsonl` files
- Filters to non-empty files
- Returns sorted by modification time descending (most recent first)

**Display (`display_session`):**
- Token totals with ASCII bar charts (input vs output vs cache write vs cache read)
- Output ratio and cache hit rate calculations
- Per-model breakdown ranked by total tokens
- Token flow timeline: last 40 turns with proportional color bars

**Top-N ranking (`display_top`):**
- Parses all sessions, sums total tokens per session
- Sorts descending, renders table with ASCII burn bars

### `audit.py` — Security Auditor

Aggregates data from three sources and flags anomalies.

**Connection analysis:**
- Reads `connections.jsonl`, filters to `alert == true`
- Groups alerts by `(process, pid)` string
- Reports count, targeted hosts, first/last seen timestamps

**Traffic analysis (proxy tap):**
- Reads `traffic.jsonl` (optional — only present if proxy tap is installed)
- Buckets requests by hour
- Flags any hour with total tokens >3x the hourly average as a spike

**Session analysis:**
- Analyzes sessions modified in the last 24 hours (up to 50)
- Flags sessions where `output_tokens / total_tokens > 99%` with more than 10 turns
- High output ratio is a signal for potential prompt injection or runaway generation

---

## Electron GUI Architecture

### Process Model

```
┌────────────────────────────────────┐
│  Main Process (gui/main.js)        │
│                                    │
│  - Config loading                  │
│  - DNS resolution                  │
│  - ss connection polling           │
│  - ps aux process enumeration      │
│  - JSONL session parsing + cache   │
│  - IPC handler: 'get-data'         │
└──────────────┬─────────────────────┘
               │ contextBridge
               ▼
┌────────────────────────────────────┐
│  Preload (gui/preload.js)          │
│                                    │
│  Exposes window.api to renderer:   │
│  - getData()  → IPC 'get-data'     │
│  - minimize() → IPC               │
│  - maximize() → IPC               │
│  - close()    → IPC               │
└──────────────┬─────────────────────┘
               │ window.api
               ▼
┌────────────────────────────────────┐
│  Renderer (gui/index.html)         │
│                                    │
│  8-panel dashboard                 │
│  Auto-refresh every 5 seconds      │
│  Neo-noir glass visual theme       │
└────────────────────────────────────┘
```

### Security Model

- `nodeIntegration: false` — renderer cannot access Node.js APIs directly
- `contextIsolation: true` — renderer runs in isolated V8 context
- All system access goes through the context bridge (preload.js)
- Preload exposes only four explicit methods, nothing else

### Main Process Data Collection

The main process runs all data collection synchronously on IPC request (every 5 seconds from the renderer):

| Function | Source | Method |
|---|---|---|
| `getConnections()` | Live network | `ss -tnpi state established` + DNS resolution |
| `getProcesses()` | Live system | `ps aux --no-headers` |
| `getSessionStats()` | `~/.claude/projects/` | Direct JSONL file reads with mtime cache |
| `getAlertLog()` | `~/.tokenguard/connections.jsonl` | Last 50 alert entries |
| `getKillLog()` | `~/.tokenguard/kills.jsonl` | Last 20 entries |
| `getProxyStatus()` | `ps aux` | Pattern match for `anthropic-gateway` |

### Session Parse Cache

The GUI parses up to 30 recent session files per poll cycle. Since session files can be 50MB+, the main process maintains a `Map<filepath, {mtime, stats}>`. A file is only re-parsed if its `mtimeMs` has changed. This keeps the 5-second refresh cycle from becoming a file I/O bottleneck.

### Dashboard Panels

| Panel | Data Source | Content |
|---|---|---|
| Active Connections | `getConnections()` | Endpoint, IP, process, bytes sent/recv, RTT, allowed/alert status |
| AI Processes | `getProcesses()` | Claude Code, MCP servers, infrastructure processes with CPU/memory |
| Session Overview | `getSessionStats()` | Totals, estimated cost, provider breakdown |
| Recent Sessions | `getSessionStats().recentSessions` | Per-session input/output/cache/cost table |
| Alert Log | `getAlertLog()` | Last 50 unauthorized connection alerts |
| Kill Log | `getKillLog()` | Last 20 enforce-mode termination events |
| Proxy Status | `getProxyStatus()` | claude-proxy running state, port, PID |
| Token Timeline | `getSessionStats()` | Provider-level token breakdown across recent sessions |

---

## Data Flow

```
Network Layer
  TCP connections → psutil / ss → ip_to_host lookup → allowlist check
       │                                                     │
       ▼                                                     ▼
  connections.jsonl  ←──────────── append every connection (alert flag)
       │
       ▼
  audit.py reads connections.jsonl
  audit.py reads traffic.jsonl (proxy tap, optional)
  audit.py reads session JSONL files
       │
       ▼
  Audit report (terminal)

Session Layer
  ~/.claude/projects/**/*.jsonl → parse_session() → token events + model map
       │
       ├──► display_session()  (CLI analyze command)
       ├──► display_top()      (CLI top/all commands)
       └──► getSessionStats()  (GUI main process)
```

## Shared State (Filesystem)

Both the CLI and GUI treat `~/.tokenguard/` as shared state. There is no IPC or socket between them — they coordinate through files.

| File | Written by | Read by |
|---|---|---|
| `config.json` | CLI first run, user edits | CLI (every command), GUI (every poll) |
| `connections.jsonl` | CLI watchdog, GUI main process | CLI audit, CLI log, GUI alert panel |
| `kills.jsonl` | CLI watchdog (enforce mode) | GUI kill panel |
| `traffic.jsonl` | Proxy tap addon | CLI audit, GUI (not yet) |

The JSONL format is append-only. Neither the CLI nor GUI truncates these files. Log rotation is configured via `log_max_bytes` and `log_backup_count` in config (50MB / 5 backups by default), but rotation is not yet implemented — this is a known gap.

---

## Dependency Graph

```
tokenguard/
  __main__.py
    → config.py
    → watchdog.py → config.py, psutil (optional)
    → analyzer.py → config.py
    → audit.py    → config.py, analyzer.py

gui/
  main.js  (no npm runtime dependencies beyond Electron)
  preload.js
  index.html
```

The Python package has one runtime dependency: `psutil>=5.9`. The GUI has no runtime npm dependencies beyond Electron itself.
