# Changelog

All notable changes to TokenGuard will be documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.0.0/)
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html)

---

## [0.1.1] — 2026-04-03

### Security

- **CRITICAL**: Fixed command injection in `gui/main.js` `refreshDns()` where user-editable config values (ai_endpoints) were interpolated directly into a shell command via `execSync`. Replaced with `execFileSync` (no shell) and added hostname validation regex (`SAFE_HOSTNAME_RE`)
- Added PID validation (positive integer check) before `/proc/{pid}` filesystem reads in both `gui/main.js` `getConnections()` and `tokenguard/watchdog.py` `get_connections_ss()`
- Fixed `gui/main.js` `loadConfig()` to validate parsed JSON is an object (not null/array) and removed broken `require('./default-config.json')` fallback that would throw on missing file

### Fixed

- Replaced overly broad `except Exception` in `tokenguard/analyzer.py` `parse_session()` with specific `(KeyError, TypeError, ValueError)` to avoid masking unexpected errors
- Replaced `except Exception` in `tokenguard/audit.py` `audit_sessions()` with specific `(OSError, KeyError, TypeError, ValueError)`
- Added error logging to 5 silent empty `catch {}` blocks in `gui/main.js` (getConnections, getSessionStats, getProcesses, getProxyStatus) — previously swallowed all errors with no diagnostics

### Changed

- Extracted duplicated ANSI color dict `C` from `analyzer.py`, `watchdog.py`, and `audit.py` into shared `tokenguard/colors.py` module (DRY fix)
- All three modules now import from `tokenguard.colors` instead of defining their own copy

### Added

- New `tokenguard/colors.py` shared ANSI colour code module
- New `tests/test_colors.py` with 7 tests verifying the shared color dict and that all consuming modules reference the same object

---

## [0.1.0] — 2026-04-01

Initial release.

### Added

**Network Watchdog (`tokenguard watch`)**
- Real-time polling of outbound TCP connections to 14 AI API endpoints
- Process-to-endpoint mapping via psutil (primary) and `ss` fallback
- Configurable allowlist with process name and command line matching rules
- Alert display with PID, process name, full command line, and remote host
- Connection log written to `~/.tokenguard/connections.jsonl` (append-only JSONL)
- Enforce mode (`--enforce`) — unauthorized processes receive SIGTERM then SIGKILL with 2s grace period
- Dry-run mode (`--dry-run`) — shows what would be killed without taking action
- Kill log written to `~/.tokenguard/kills.jsonl` with success/failure status
- Safety check: verifies process name still matches before killing (guards against PID reuse)
- Daemon mode (`--daemon`) — disables screen clear for log-friendly output

**Session Analyzer (`tokenguard analyze`, `tokenguard top`, `tokenguard all`)**
- Parses Claude Code session JSONL files from `~/.claude/projects/`
- Per-session token distribution: input, output, cache write, cache read
- Per-model breakdown within a session
- Token flow timeline visualization (last 40 turns, ASCII bar charts)
- Output ratio calculation (flags unusual output-heavy sessions)
- Cache hit rate calculation
- Top-N sessions ranked by total token burn
- Grand total across all sessions

**Security Audit (`tokenguard audit`)**
- Connection analysis: groups unauthorized connections by process, first/last seen, host targets
- Traffic analysis: spike detection (>3x hourly average) from proxy tap logs if present
- Session analysis: flags sessions with >99% output ratio across last 24 hours (prompt injection signal)
- Findings summary with CRITICAL / WARNING severity levels

**Configuration (`~/.tokenguard/config.json`)**
- Auto-created on first run with sensible defaults
- Configurable poll interval, log size limits, endpoint list, allowlist rules, session directory
- User overrides merged with defaults (no need to specify every field)

**CLI (`tokenguard` command)**
- `tokenguard` — one-shot status check
- `tokenguard watch` — live watchdog
- `tokenguard watch --enforce` — enforce mode
- `tokenguard watch --dry-run` — dry-run mode
- `tokenguard audit` — security audit report
- `tokenguard analyze [session-id]` — session token breakdown
- `tokenguard top [N]` — top sessions by token burn
- `tokenguard all` — all sessions ranked
- `tokenguard log [N]` — tail connection log (last N lines, live)
- `tokenguard help` — usage reference

**Electron GUI Dashboard**
- 8-panel neo-noir glass interface (frameless, transparent background)
- Live connection monitor: allowed vs alert connections with byte transfer and RTT data
- AI process list: Claude Code, MCP servers, infrastructure processes with CPU/memory
- Session statistics: total sessions, tokens, estimated cost, provider breakdown
- Recent sessions table: top 30 sessions with input/output/cache/cost breakdown
- Alert log: last 50 unauthorized connection alerts from `connections.jsonl`
- Kill log: last 20 enforce-mode kills with success status
- Proxy status: claude-proxy running state, PID, port
- Auto-refresh every 5 seconds via IPC
- Session parse cache: avoids re-reading large files on every poll cycle
- Custom window controls (minimize, maximize, close) — no OS chrome

**Proxy Tap Addon (`addons/proxy-tap/`)**
- Optional instrumentation for local AI proxies
- Logs API traffic with token counts to `~/.tokenguard/traffic.jsonl`
- Feeds the audit module's traffic spike detection

**Pip Package**
- `pip install tokenguard`
- `tokenguard` entry point via `pyproject.toml`
- Requires Python 3.9+, `psutil>=5.9`
- Linux only (uses `/proc` filesystem and `ss`/`psutil` for network inspection)

### Monitored Endpoints (Default)

| Provider | Domain |
|---|---|
| Anthropic | api.anthropic.com |
| OpenAI | api.openai.com |
| Google | generativelanguage.googleapis.com |
| xAI | api.x.ai |
| Z.AI / GLM | api.z.ai |
| Moonshot | api.moonshot.ai |
| MiniMax | api.minimaxi.chat |
| Grok Web | grok.com |
| OpenRouter | openrouter.ai |
| DeepSeek | api.deepseek.com |
| Together | api.together.xyz |
| Groq | api.groq.com |
| Mistral | api.mistral.ai |
| Cohere | api.cohere.ai |

---

## [Unreleased]

### Added

- Desktop notifications for alerts via `notify-send` (Linux)
- Neo-Noir Glass Monitor design system applied to Electron GUI
- `electronAPI` bridge in preload.js for Neo-Noir window controls
- Session parse caching in GUI (mtime-based, avoids re-reading large files)
- TCP info parsing in GUI connections (bytes sent/recv, RTT, delivery rate)
- Cost estimation with per-model pricing table (Opus, Sonnet, Haiku)
- Provider detection and color coding in GUI
- Size toggle (S/M/L) in GUI title bar
- About modal in GUI

### Changed

- GUI connections now use `ss -tnpi` with TCP info line parsing
- Config validation with sanitization and fallback to defaults
- Added type hints and docstrings across all Python modules
- Improved error handling in session parser (50MB safety limit, max_events cap)

### Planned

- `tokenguard key-audit` — compare local token usage against provider billing APIs to detect key compromise
- Provider usage API adapters (OpenAI, Google Cloud Billing, OpenRouter)
- macOS support (replace `ss`/`/proc` with `lsof`/`netstat`)
- Log rotation implementation (config exists, rotation not yet active)
