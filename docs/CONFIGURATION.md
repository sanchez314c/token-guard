# TokenGuard — Configuration Reference

Configuration lives at `~/.tokenguard/config.json`. It's created automatically on first run with default values. You only need to specify keys you want to change — unspecified keys fall back to defaults.

## Full Schema

```json
{
  "data_dir": "~/.tokenguard",
  "poll_interval": 5,
  "log_max_bytes": 52428800,
  "log_backup_count": 5,
  "ai_endpoints": [...],
  "allowlist_patterns": [...],
  "claude_projects_dir": "~/.claude/projects"
}
```

---

## Options

### `data_dir`

**Type:** string (path)
**Default:** `"~/.tokenguard"`

Directory where TokenGuard writes all its data files. Tilde expansion is supported.

Files created here:
- `config.json` — this config file itself
- `connections.jsonl` — connection log (all scanned connections, flagged if unauthorized)
- `kills.jsonl` — enforce-mode kill log

---

### `poll_interval`

**Type:** integer (seconds)
**Default:** `5`

How often the watchdog polls active TCP connections. Lower = more responsive alerts, higher CPU. The GUI uses this same value conceptually but polls on a fixed 5-second JavaScript interval independent of this setting.

---

### `log_max_bytes`

**Type:** integer (bytes)
**Default:** `52428800` (50 MB)

Maximum size of `connections.jsonl` before rotation. Log rotation is planned but not yet implemented — this value is stored for future use.

---

### `log_backup_count`

**Type:** integer
**Default:** `5`

Number of rotated log files to keep. Planned feature, not yet active.

---

### `ai_endpoints`

**Type:** array of strings (hostnames)
**Default:** 14 providers (see below)

List of AI API hostnames to monitor. TokenGuard resolves these to IP addresses at startup and matches them against live TCP connections.

**Default endpoint list:**

```json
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
]
```

To add a provider, append its API hostname. Hostnames are resolved via DNS at startup and re-resolved by the GUI on each poll cycle. IP changes (CDN rotation, etc.) are handled automatically.

To monitor only specific providers, replace the array entirely.

---

### `allowlist_patterns`

**Type:** array of rule objects
**Default:** 7 rules covering Claude Code and common MCP/proxy patterns

Defines which processes are permitted to connect to AI endpoints. Any connection not matching a rule generates an alert.

**Default allowlist:**

```json
"allowlist_patterns": [
  {"process": "claude", "note": "Claude Code CLI"},
  {"process": "bun", "cmdline": "cli.js", "note": "Claude Code via bun"},
  {"cmdline": "anthropic-gateway", "note": "Local AI proxy"},
  {"cmdline": "nero", "note": "NERO agent pool"},
  {"cmdline": "workspace-mcp", "note": "Google Workspace MCP"},
  {"cmdline": "mcp-server", "note": "MCP server"},
  {"cmdline": "searxng", "note": "SearXNG search"}
]
```

#### Rule Fields

| Field | Type | Description |
|---|---|---|
| `process` | string | Substring match against the process name (e.g., `"claude"`, `"node"`, `"python"`) |
| `cmdline` | string | Substring match against the full command line (e.g., `"my-proxy"`, `"cli.js"`) |
| `note` | string | Human-readable label shown in the dashboard and alert log |

Matching rules:
- If only `process` is specified — process name must contain the value (case insensitive)
- If only `cmdline` is specified — full command line must contain the value (case insensitive)
- If both are specified — both must match
- First matching rule wins; remaining rules are not checked

#### Example Rules

Allow a specific Python script by full path fragment:
```json
{"cmdline": "/opt/my-ai-tool/main.py", "note": "My AI tool"}
```

Allow any Node process running a specific package:
```json
{"process": "node", "cmdline": "my-proxy", "note": "My local proxy"}
```

Allow a process by name only (any command line):
```json
{"process": "my-app", "note": "My application"}
```

**Note:** `process` matching uses the process name (from `/proc/<pid>/comm`), not the executable path. For example, a Python script shows as `python3`, not its full path — use `cmdline` to match the script path.

---

### `claude_projects_dir`

**Type:** string (path)
**Default:** `"~/.claude/projects"`

Where to look for Claude Code session JSONL files. Change this if you've moved your Claude data directory or are analyzing sessions from another user.

The session analyzer recursively searches this path for all `*.jsonl` files.

---

## Example: Custom Config

Minimal config that adds a private endpoint and a custom allowlist entry:

```json
{
  "poll_interval": 10,
  "ai_endpoints": [
    "api.anthropic.com",
    "api.openai.com",
    "my-private-llm.example.com"
  ],
  "allowlist_patterns": [
    {"process": "claude", "note": "Claude Code CLI"},
    {"process": "bun", "cmdline": "cli.js", "note": "Claude Code via bun"},
    {"cmdline": "my-ai-app", "note": "My application"}
  ]
}
```

Unspecified keys (`data_dir`, `log_max_bytes`, etc.) fall back to defaults automatically.

---

## Connection Log Format (`connections.jsonl`)

Each line is a JSON object representing one observed connection.

```json
{
  "ts": "2026-04-01T12:34:56.789Z",
  "alert": false,
  "remote_host": "api.anthropic.com",
  "remote_ip": "1.2.3.4",
  "remote_port": 443,
  "local_port": 54321,
  "pid": 12345,
  "process": "bun",
  "cmdline": "/home/user/.bun/bin/bun /home/user/.nvm/...claude/cli.js",
  "user": "user",
  "matched_rule": "Claude Code via bun"
}
```

Alert entries have `"alert": true` and no `"matched_rule"`.

---

## Kill Log Format (`kills.jsonl`)

Written when enforce mode terminates a process.

```json
{
  "ts": "2026-04-01T12:35:01.123Z",
  "action": "kill",
  "success": true,
  "remote_host": "api.anthropic.com",
  "remote_ip": "1.2.3.4",
  "remote_port": 443,
  "local_port": 54999,
  "pid": 99999,
  "process": "python3",
  "cmdline": "/usr/bin/python3 /tmp/suspicious-script.py"
}
```

---

## Proxy Tap Traffic Log (`traffic.jsonl`)

Only present if the proxy tap addon is installed (`addons/proxy-tap/`). Each line represents one proxied API request.

```json
{
  "ts": "2026-04-01T12:00:00.000Z",
  "provider": "anthropic",
  "model": "claude-sonnet-4-6",
  "request_tokens": 15234,
  "response_tokens": 842,
  "latency_ms": 2341
}
```

The `tokenguard audit` command reads this file for hourly traffic spike detection.
