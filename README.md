> **IN PROGRESS. USE AT YOUR OWN RISK.**
> This project is unfinished and changes without notice.

# TokenGuard

AI API token security and traffic analyzer. Monitors every outbound connection from your machine to AI provider endpoints, correlates with Claude Code session data, and alerts you when something doesn't look right.

Built because nobody else has, and you should know exactly where your tokens are going.

## What It Does

- **Network Watchdog** — Monitors all outbound TCP connections to known AI API endpoints (Anthropic, OpenAI, Gemini, xAI, etc). Maps every connection to a PID and process name. Flags anything not in your allowlist.
- **Session Analyzer** — Parses Claude Code session JSONL files. Shows token distribution per session, per model, per turn. Input vs output vs cache. Finds your highest burn sessions.
- **Security Audit** — Cross-references connection logs with session data. Detects unauthorized API callers, volume spikes, unusual output ratios, and ghost traffic that doesn't match any known session.

## Install

```bash
pip install tokenguard
```

Or from source:

```bash
git clone https://github.com/sanchez314c/tokenguard.git
cd tokenguard
pip install -e .
```

Requires Python 3.9+ and `psutil`. Falls back to parsing `ss` output if psutil is unavailable.

## Usage

```bash
# One-shot: show all current AI API connections with PID mapping
tokenguard

# Live monitor: watch connections in real-time, alert on unknowns
tokenguard watch

# Security audit: cross-reference connections + sessions for anomalies
tokenguard audit

# Analyze current session's token distribution
tokenguard analyze

# Analyze a specific session
tokenguard analyze <session-id>

# Top 10 sessions by token burn
tokenguard top 10

# Tail the connection log
tokenguard log
```

## What It Monitors

These AI API endpoints are checked by default (configurable in `~/.tokenguard/config.json`):

| Provider | Endpoint |
|----------|----------|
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

## How Alerts Work

TokenGuard maintains an allowlist of known-good processes. Default allowlist includes Claude Code, common MCP servers, and local AI proxies. Any process connecting to an AI endpoint that doesn't match the allowlist gets flagged.

You get:
- The process name and PID
- Full command line
- Which endpoint it's connecting to
- Timestamp
- Log entry in `~/.tokenguard/connections.jsonl`

### Example Alert

```
⚠ ALERTS (1)
  ⚠  api.anthropic.com                    PID 99999  python
       /usr/bin/python3 /tmp/sketchy-script.py
```

## Configuration

First run creates `~/.tokenguard/config.json`. Edit to customize:

```json
{
  "poll_interval": 5,
  "ai_endpoints": ["api.anthropic.com", "api.openai.com", "..."],
  "allowlist_patterns": [
    {"process": "claude", "note": "Claude Code CLI"},
    {"cmdline": "my-custom-tool", "note": "My AI tool"}
  ],
  "claude_projects_dir": "~/.claude/projects"
}
```

### Allowlist Rules

Each rule matches by process name, command line substring, or both:

```json
{"process": "node", "cmdline": "my-proxy", "note": "My local proxy"}
```

- `process` — matches the process name (e.g., "node", "python", "claude")
- `cmdline` — matches anywhere in the full command line
- Both specified — both must match
- `note` — label shown in the dashboard

## Proxy Tap (Advanced)

If you run a local AI proxy, TokenGuard can instrument it to log every API request/response with token counts. See `addons/proxy-tap/` for details.

## Why This Exists

People are installing AI coding tools that make API calls on their behalf. Some of those tools are open-source and auditable. Some aren't. Some might be making calls you didn't ask for.

You should be able to see exactly which processes on your machine are talking to AI APIs, how many tokens they're burning, and whether any of that traffic looks wrong.

This tool gives you that visibility. No cloud service. No account. No telemetry. Just a Python script that watches your network and reads your local session files.

## License

MIT
