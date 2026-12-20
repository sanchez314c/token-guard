# TokenGuard — Product Requirements Document

**Version**: 0.1.0
**Author**: Jason Paul Michaels
**Date**: 2026-05-04
**Status**: Beta

---

## 1. Project Overview

### What It Is

TokenGuard is an AI API token security and traffic analyzer for developers who run AI coding tools, agents, and local proxies on their machines. It answers one question: **what is connecting to AI APIs from this machine, and is any of it unauthorized?**

It operates entirely locally. No cloud service, no account, no telemetry. It reads local network state and local session files.

### Why It Exists

AI coding tools — Claude Code, MCP servers, local proxies, open-source agents — all make outbound connections to AI provider APIs on behalf of the user. Some tools are auditable. Some are not. Any rogue script, malware, or poorly scoped background process could be burning tokens silently under a legitimate API key.

TokenGuard gives developers visibility into exactly which processes are making those connections, what they're sending and receiving (by volume), and whether usage matches what their local session history shows. It also detects behavioral anomalies like unusually high output ratios (possible prompt injection indicators) and traffic volume spikes.

---

## 2. Tech Stack

### Python Package (CLI)

| Component | Detail |
|-----------|--------|
| Language | Python 3.9+ |
| Build system | setuptools >= 64, wheel |
| Primary dependency | `psutil >= 5.9` |
| Fallback (no psutil) | `ss` CLI + `/proc` filesystem parsing |
| Package name | `tokenguard` |
| Entry point | `tokenguard.__main__:main` |
| Distribution | PyPI (`pip install tokenguard`) |
| License | MIT |

### Electron GUI

| Component | Detail |
|-----------|--------|
| Runtime | Electron 41.1.1 |
| Language | JavaScript (CommonJS) |
| Renderer | Single HTML file, no framework |
| IPC | contextBridge + ipcRenderer (secure context isolation) |
| Canvas | Native HTML5 Canvas for sparkline visualization |
| Process introspection | `ss -tnpi`, `ps aux`, `/proc/<pid>/comm`, `/proc/<pid>/cmdline` |
| DNS resolution | Node.js `dns.promises.resolve4` + `getent ahostsv4` |
| Package manager | npm |

---

## 3. Architecture

### Python CLI Package Structure

```
tokenguard/
  __init__.py      — version declaration (0.1.0)
  __main__.py      — CLI entry point, command routing
  config.py        — config load/save, data directory management
  watchdog.py      — network monitor, allowlist enforcement, kill logic
  analyzer.py      — JSONL session parsing, token distribution display
  audit.py         — cross-reference audit across all data sources
addons/
  proxy-tap/       — (planned) proxy instrumentation addon
```

### Electron GUI Structure

```
gui/
  package.json     — Electron app manifest, npm scripts
  main.js          — Main process: data collection, IPC handlers, window management
  preload.js       — contextBridge: tokenguard.getData + electronAPI.window{Minimize,Maximize,Close}
  index.html       — Renderer: all UI panels, CSS, and JS in one file
```

### Data Flow

**CLI (Python):**

```
[CLI invocation]
    → config.py loads ~/.tokenguard/config.json (or writes defaults)
    → watchdog.py resolves AI endpoint hostnames to IPs via socket.getaddrinfo
    → psutil (or ss fallback) enumerates all ESTABLISHED TCP connections
    → each connection filtered against resolved IP map
    → matching connections checked against allowlist_patterns
    → allowed: logged to connections.jsonl with matched_rule
    → denied: alert displayed + logged + optionally process killed
    → analyzer.py reads ~/.claude/projects/**/*.jsonl
    → parses assistant-type entries with usage fields
    → aggregates per model, per turn
    → audit.py joins connection log + traffic log + session data
```

**GUI (Electron):**

```
[app ready]
    → DNS resolve all endpoints → ipToHost map
    → BrowserWindow loaded
    → setInterval 5000ms → ipcRenderer.invoke('get-data')
    → main process: getConnections() + getProcesses() + getSessionStats() + getAlertLog() + getKillLog() + getProxyStatus()
    → data returned as single JSON payload
    → renderer updates all 8 panels + sparkline canvas
```

### Config and Data Locations

| Path | Purpose |
|------|---------|
| `~/.tokenguard/config.json` | User configuration |
| `~/.tokenguard/connections.jsonl` | All connection scan results (append-only) |
| `~/.tokenguard/kills.jsonl` | Kill events log (enforce mode) |
| `~/.tokenguard/traffic.jsonl` | Proxy tap traffic log (if addon installed) |
| `~/.claude/projects/` | Claude Code session JSONL files (read-only) |

---

## 4. Features

### 4.1 Network Watchdog (`tokenguard watch`)

Continuous monitoring loop polling at a configurable interval (default: 5 seconds).

**What it does:**
- Resolves all configured AI endpoint hostnames to IP addresses at startup
- Enumerates all ESTABLISHED TCP connections using psutil (or `ss` fallback)
- Filters connections to those whose remote IP matches a resolved AI endpoint
- Deduplicates by (PID, remote_host) to avoid noise from multiple connections per process
- Checks each connection against the configured allowlist
- Displays live terminal dashboard with ANSI color formatting
- Appends every connection (allowed or not) to `connections.jsonl`
- Clears and redraws terminal on each poll cycle

**Alert output includes:**
- Process name and PID
- Full command line (truncated to 200 chars)
- Remote endpoint
- Timestamp

**Allowlist matching logic:**
- Each rule specifies `process` (matches process name), `cmdline` (matches anywhere in full command line), or both
- When both specified, both must match
- Case-insensitive comparison

**Default allowlist includes:**
- `claude` — Claude Code CLI
- `bun` + `cli.js` — Claude Code running via bun
- `anthropic-gateway` — local AI proxy
- `nero` — NERO persistent agent pool
- `workspace-mcp` — Google Workspace MCP server
- `mcp-server` — generic MCP servers
- `searxng` — SearXNG search MCP

### 4.2 Enforce Mode (`tokenguard watch --enforce`)

Automatic termination of unauthorized processes.

**Behavior:**
- On alert detection, waits 3 seconds (giving user time to observe)
- Sends SIGTERM to the unauthorized process
- Waits 2 seconds for graceful exit
- If process still alive, sends SIGKILL
- Verifies process is dead via `os.kill(pid, 0)`
- Logs every kill attempt (success or failure) to `kills.jsonl`
- Tracks killed PIDs in-session to avoid duplicate kill attempts
- Refuses to kill PID <= 1 (system processes)
- Verifies PID still belongs to same process name before killing (race condition guard)

### 4.3 Dry Run Mode (`tokenguard watch --dry-run`)

Shows what enforce mode would kill without taking action. Used with `--enforce --dry-run` together.

### 4.4 One-Shot Status (`tokenguard` / `tokenguard status`)

Single scan of current AI connections with pass/fail per connection against allowlist. Returns alert count. No continuous loop.

### 4.5 Session Analyzer (`tokenguard analyze [session-id]`)

Parses Claude Code session JSONL files to show token distribution.

**Displays:**
- Session ID, last-modified timestamp, file size, turn count
- Total tokens: input, output, cache write (creation), cache read
- Output ratio (output / (input + output) as %)
- Cache hit rate (cache_read / (cache_read + cache_create) as %)
- Per-model breakdown with visual bar charts (supports multiple models per session)
- Token flow timeline: last 40 turns shown as stacked bar visualization (input/output/cache_write per turn)

**Session selection:**
- Default: most recently modified session
- By partial ID: matches `session-id` substring against session file stem

### 4.6 Top Sessions (`tokenguard top [N]` / `tokenguard all`)

Ranks all sessions by total token burn (input + output + cache_create).

**Displays:**
- Ranked table with session ID, total tokens, turn count, burn bar
- Grand total across all sessions

### 4.7 Security Audit (`tokenguard audit`)

Three-phase cross-reference report.

**Phase 1 — Connection Analysis:**
- Loads all entries from `connections.jsonl`
- Groups alert entries by process name + PID
- Shows unauthorized processes, how many times each connected, which endpoints, first/last seen timestamps
- Classifies as CRITICAL findings

**Phase 2 — Traffic Analysis (if proxy tap installed):**
- Loads `traffic.jsonl` (populated by proxy-tap addon)
- Groups requests by hour
- Detects volume spikes: any hour with > 3x the average token volume
- Classifies spikes as WARNING findings

**Phase 3 — Session Analysis (last 24 hours):**
- Finds sessions modified within the last 24 hours
- Aggregates token totals
- Detects sessions with > 99% output ratio across > 10 turns (possible prompt injection indicator)
- Classifies as WARNING findings

**Output:** Structured findings summary with CRITICAL / WARNING / INFO levels, or "ALL CLEAR" if nothing found.

### 4.8 Connection Log Tail (`tokenguard log [N]`)

Tails the `connections.jsonl` file using `tail -f`. Defaults to last 50 entries.

### 4.9 GUI Dashboard (Electron)

A frameless desktop application with a dark glass aesthetic (Neo-Noir palette: teal accents, dark backgrounds, ANSI-style monospace typography).

**Panels (8 total in a 4-column grid layout):**

| Panel | Location | Content |
|-------|----------|---------|
| Active Connections | Row 1, col 1-2 | Live connections table: PID, process, host, bytes sent/received, RTT, allow/alert status |
| Process Map | Row 1, col 3-4 | AI-related processes grouped by type (Claude, MCP, Infrastructure): PID, name, CPU%, memory, TTY |
| Token Flow | Row 2, col 1 | Canvas sparkline of token delta over last 60 data points; burn rate in tokens/min |
| Token Usage | Row 2, col 2 | Aggregated input/output/cache-write/cache-read bars; estimated cost |
| By Provider | Row 2, col 3 | Horizontal bar chart of token usage by AI provider |
| Sessions | Row 2, col 4 | Most recent 15 sessions: ID, model, token total, turn count; active session highlighted |
| Activity Log | Row 3, col 1-2 | Rolling event log: new connections, alerts, kills with timestamps |
| Alerts | Row 3, col 3-4 | Persistent alert list from `connections.jsonl` + kill events |

**Additional GUI features:**
- Auto-refresh every 5 seconds
- Session parse caching: avoids re-reading unchanged JSONL files (keyed by mtime)
- Proxy status indicator: detects if local AI proxy (`anthropic-gateway`) is running
- Size toggle: S/M/L zoom presets (persisted in localStorage)
- Custom window controls (minimize, maximize, close) via IPC
- DNS re-resolution on every scan cycle to handle IP changes
- Provider color coding: distinct colors per AI provider (Anthropic=teal, OpenAI=green, Google=blue, xAI=red, Z.AI=yellow, etc.)
- Estimated cost calculation using hardcoded pricing table (Opus, Sonnet, Haiku variants)
- Active session detection: sessions modified within last 30 seconds marked as live
- Top burner session highlighted in red

**Process classification patterns (GUI):**
| Pattern | Type |
|---------|------|
| `claude` or `bun.*cli.js` | claude |
| `workspace-mcp`, `zai-mcp`, `mcp-server`, `searxng.*mcp`, `playwright.*mcp` | mcp |
| `nero.*index.ts`, `claude-proxy`, `anthropic-gateway`, `voice-daemon`, `claude-talk`, `tokenguard` | infrastructure |

### 4.10 Proxy Tap Addon (`addons/proxy-tap/`)

Optional instrumentation for local AI proxies. When installed, logs every API request/response with token counts to `~/.tokenguard/traffic.jsonl`. Enables Phase 2 of the security audit (traffic spike detection).

---

## 5. Data Sources

| Source | Location | How Accessed | Used By |
|--------|----------|-------------|---------|
| Live TCP connections | Kernel via psutil / `ss -tnpi` | psutil.net_connections() or subprocess | watchdog, status, GUI |
| Process info | `/proc/<pid>/comm`, `/proc/<pid>/cmdline` | Direct file read | watchdog (fallback), GUI |
| DNS resolution | System resolver | socket.getaddrinfo / dns.promises.resolve4 / getent | watchdog, GUI |
| Claude Code sessions | `~/.claude/projects/**/*.jsonl` | Direct file read | analyzer, audit, GUI |
| Connection log | `~/.tokenguard/connections.jsonl` | JSONL append/read | watchdog writes, audit reads, GUI reads |
| Kill log | `~/.tokenguard/kills.jsonl` | JSONL append/read | enforce mode writes, GUI reads |
| Proxy traffic log | `~/.tokenguard/traffic.jsonl` | JSONL read | audit (Phase 2), if addon installed |
| TokenGuard config | `~/.tokenguard/config.json` | JSON read | all modules |

### Claude Code Session JSONL Format

TokenGuard reads entries of type `"assistant"` with a `message.usage` object containing:
- `input_tokens` — direct input token count
- `output_tokens` — output token count
- `cache_creation_input_tokens` — tokens written to prompt cache
- `cache_read_input_tokens` — tokens read from prompt cache
- `message.model` — model identifier used for this turn
- `timestamp` — ISO 8601 timestamp

### Connection Log Schema

Each entry in `connections.jsonl`:
```json
{
  "ts": "2026-04-01T12:00:00Z",
  "alert": false,
  "remote_host": "api.anthropic.com",
  "remote_ip": "1.2.3.4",
  "remote_port": 443,
  "local_port": 54321,
  "pid": 12345,
  "process": "claude",
  "cmdline": "/path/to/claude ...",
  "user": "heathen-admin",
  "matched_rule": "Claude Code CLI"
}
```

---

## 6. Target Audience

**Primary: Power developers running AI coding toolchains**

Specifically people who:
- Run Claude Code, Cursor, or similar AI-assisted development tools daily
- Have multiple AI API keys across providers (Anthropic, OpenAI, xAI, etc.)
- Use local AI proxies, MCP servers, or agent pools (NERO, custom orchestrators)
- Are technically sophisticated enough to understand process/connection data
- Operate on Linux (Ubuntu 24.04+) as their primary development machine

**Secondary: Security-conscious developers**

People who:
- Audit open-source AI tools before trusting them
- Want to verify no AI tool is making calls outside its stated scope
- Are concerned about API key theft or unauthorized usage

**Not for:**
- Casual users who just use ChatGPT in a browser
- Non-technical users (requires comfort with CLI and JSONL concepts)
- Windows users (Linux-only; uses `/proc` filesystem and Linux socket tools)
- macOS users (partial: psutil works, but `ss` fallback and `/proc` do not)

---

## 7. Configuration

### First Run

On first invocation, TokenGuard creates `~/.tokenguard/config.json` with defaults. Subsequent runs merge user config over defaults (user keys win).

### Full Configuration Schema

```json
{
  "data_dir": "~/.tokenguard",
  "poll_interval": 5,
  "log_max_bytes": 52428800,
  "log_backup_count": 5,
  "ai_endpoints": [
    "api.anthropic.com",
    "api.openai.com",
    "generativelanguage.googleapis.com",
    "api.x.ai",
    "api.z.ai",
    "api.moonshot.ai",
    "api.minimaxi.chat",
    "grok.com",
    "openrouter.ai",
    "api.deepseek.com",
    "api.together.xyz",
    "api.groq.com",
    "api.mistral.ai",
    "api.cohere.ai"
  ],
  "allowlist_patterns": [
    {"process": "claude", "note": "Claude Code CLI"},
    {"process": "bun", "cmdline": "cli.js", "note": "Claude Code via bun"},
    {"cmdline": "anthropic-gateway", "note": "Local AI proxy"},
    {"cmdline": "nero", "note": "NERO agent pool"},
    {"cmdline": "workspace-mcp", "note": "Google Workspace MCP"},
    {"cmdline": "mcp-server", "note": "MCP server"},
    {"cmdline": "searxng", "note": "SearXNG search"},
    {"process": "electron", "cmdline": "list-forge", "note": "ListForge app"}
  ],
  "claude_projects_dir": "~/.claude/projects"
}
```

### Configuration Fields

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `data_dir` | string | `~/.tokenguard` | Where logs and config are stored |
| `poll_interval` | integer | `5` | Seconds between watchdog scans |
| `log_max_bytes` | integer | `52428800` | Max size of connections.jsonl before rotation (50MB) |
| `log_backup_count` | integer | `5` | Number of rotated log files to keep |
| `ai_endpoints` | array | 14 providers | Hostnames to monitor |
| `allowlist_patterns` | array | 8 rules | Processes/commands allowed to connect |
| `claude_projects_dir` | string | `~/.claude/projects` | Where to look for session files |

### Allowlist Rule Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `process` | string | No | Process name substring match (case-insensitive) |
| `cmdline` | string | No | Command line substring match (case-insensitive) |
| `note` | string | No | Human label shown in dashboard |

At least one of `process` or `cmdline` must be present. If both, both must match.

---

## 8. Distribution

### Python CLI

**Install from PyPI:**
```bash
pip install tokenguard
```

**Install from source:**
```bash
git clone https://github.com/sanchez314c/tokenguard.git
cd tokenguard
pip install -e .
```

**Requirements:**
- Python 3.9+
- `psutil >= 5.9` (auto-installed by pip; falls back to `ss` if unavailable)

**Package metadata:**
- PyPI name: `tokenguard`
- Version: `0.1.0`
- Classifiers: Beta, Console, Developers, Linux/POSIX, Python 3, Security, Monitoring

### Electron GUI

**Run in development:**
```bash
cd gui
npm install
npm run dev           # runs with --no-sandbox (for Linux environments)
npm start             # standard start
```

**Requirements:**
- Node.js (compatible with Electron 41)
- npm

**Note on Linux sandboxing:** Electron on Linux requires either `--no-sandbox` flag or `sudo sysctl -w kernel.unprivileged_userns_clone=1` to enable the renderer sandbox.

**Distribution format:** Not yet packaged for distribution (no electron-builder or similar configured). Current state is developer-run via npm.

---

## 9. Planned Features

From `IMPLEMENT.md`, the next major feature is API Key Compromise Detection (`tokenguard key-audit`):

**Concept:** Compare locally logged token usage against provider-reported billing API usage for the same time window. A delta above threshold means someone else is using your key.

**Provider API readiness:**
| Provider | Usage API Available |
|----------|-------------------|
| OpenAI | Yes — `/v1/organization/usage` |
| Google Gemini | Yes — Cloud Billing API (requires service account) |
| Anthropic | Unknown — needs research |
| xAI | Unknown — needs research |
| OpenRouter | Likely yes — needs research |
| Moonshot | Unknown |
| MiniMax | Unknown |

**Detection signals without provider API:**
- Rate limit errors when local usage is low
- Unknown model usage in billing vs local session model list
- Token consumption during machine-off hours
- Sudden billing spikes with no local session match
- Geographic origin mismatches if provider exposes them

---

## 10. Security Considerations

- TokenGuard reads from `/proc` and system network state, which may require elevated permissions for full process visibility on some Linux configurations
- Enforce mode sends SIGTERM/SIGKILL to processes — should only be used when the allowlist is fully tuned to avoid accidental termination of legitimate processes
- The connection log (`connections.jsonl`) captures process names and truncated command lines; command lines may contain sensitive arguments — treat the log directory as sensitive
- All data stays local; TokenGuard makes no outbound network connections of its own
- Session JSONL files are read-only from TokenGuard's perspective; no writes to `~/.claude/`
