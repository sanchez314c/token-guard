# TokenGuard — Security & Privacy

## What TokenGuard Does and Doesn't See

This document explains exactly what data TokenGuard collects, what it logs, and what it explicitly does not touch.

---

## What Is Logged

### Connection Log (`~/.tokenguard/connections.jsonl`)

Every TCP connection to a monitored AI endpoint gets logged during a watchdog session. Each log entry contains:

- Timestamp (UTC ISO 8601)
- Remote hostname (e.g., `api.anthropic.com`)
- Remote IP address
- Remote port (almost always 443)
- Local port
- PID
- Process name
- Full command line of the process (truncated to 200 characters)
- Username
- Whether the connection was allowed or flagged as an alert
- Which allowlist rule matched (if allowed)

**This log tells you which processes connected to which AI APIs and when. It does not contain any API request or response content.**

### Kill Log (`~/.tokenguard/kills.jsonl`)

When enforce mode terminates a process, a log entry is written with:

- Timestamp
- `"action": "kill"`
- Whether the kill succeeded
- PID, process name, command line, and remote host (same fields as connection log)

### Proxy Tap Traffic Log (`~/.tokenguard/traffic.jsonl`)

Only written if you install the optional proxy tap addon (`addons/proxy-tap/`). Contains:

- Timestamp
- Provider and model name
- Token counts (request and response)
- Latency

No request content. No response content. Token counts only.

---

## What Is NOT Logged

**TokenGuard never reads, stores, or transmits:**

- API request bodies (your prompts, code, files sent to AI APIs)
- API response bodies (model outputs, completions)
- API keys or authentication tokens
- Session content from Claude Code conversations
- File contents from your projects

When the session analyzer reads Claude Code JSONL files, it extracts only the token count fields from `assistant` events (`input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`) and the model name. It does not read or display message content, tool calls, or any other fields.

The relevant code in `analyzer.py`:

```python
usage = msg.get("usage")
if not usage:
    continue

model = msg.get("model", "unknown")
inp = usage.get("input_tokens", 0)
out = usage.get("output_tokens", 0)
cc = usage.get("cache_creation_input_tokens", 0)
cr = usage.get("cache_read_input_tokens", 0)
```

Nothing else from the session file is read.

---

## Data Stays Local

TokenGuard has no network functionality of its own. It does not:

- Send data to any remote server
- Make outbound API calls
- Connect to any cloud service
- Check for updates remotely

All data lives in `~/.tokenguard/` on your local machine. The tool reads your local filesystem and your local network connections. Nothing leaves your machine.

---

## What TokenGuard Can See About Your System

Because TokenGuard monitors network connections, it has access to:

- Names and PIDs of all processes on your machine that connect to monitored endpoints
- Full command lines of those processes (which may include file paths, flags, usernames in paths)
- IP addresses of AI API providers your machine connects to

It does **not** need or use:

- Root access (runs as your user)
- Network packet inspection (works at the socket layer, not packet level)
- Access to TLS certificate contents
- Any ambient system permissions beyond what your user already has

**Note:** `psutil.net_connections()` on Linux may require elevated permissions to see connections from other users' processes. If running as a regular user, you'll see your own processes. If you run as root, you see everything. The tool functions correctly either way — it just may not catch processes running under different UIDs when not root.

---

## Enforce Mode Security Considerations

Enforce mode (`tokenguard watch --enforce`) kills unauthorized processes. Before using it:

1. **Review your allowlist.** Make sure every legitimate AI-using process in your environment is listed. An incomplete allowlist will kill processes you didn't intend.
2. **Test with `--dry-run` first.** This shows what would be killed without taking action.
3. **PID reuse race:** TokenGuard verifies the process name matches what was originally detected before sending a kill signal. If the PID has been recycled by a different process in the window between detection and kill, the kill is skipped. However, this window is short (3-second warning delay + process name check), not zero.
4. **Kill sequence:** SIGTERM first, 2-second grace, then SIGKILL. This gives cooperative processes time to clean up.
5. **No undo.** Once a process is killed, it's gone. Use enforce mode only when you're confident in your allowlist.

Enforce mode is logged. Every kill attempt (success or failure) is written to `~/.tokenguard/kills.jsonl`.

---

## Log File Security

The log files in `~/.tokenguard/` are owned by you and created with your user's default umask. On most Linux systems this means mode `644` (owner read/write, group/other read-only).

If you're on a shared machine or have concerns about other users reading your connection logs:

```bash
chmod 700 ~/.tokenguard
```

This restricts the directory to your user only.

---

## Audit Mode — What It Detects

The `tokenguard audit` command looks for these security signals:

| Signal | Severity | What it means |
|---|---|---|
| Unauthorized process connected to AI endpoint | CRITICAL | A process not in your allowlist made an AI API call |
| Token volume spike (>3x hourly average) | WARNING | Unusually high token usage in a one-hour window (requires proxy tap) |
| Session output ratio >99% (>10 turns) | WARNING | A session generated almost exclusively output tokens — possible prompt injection or runaway generation |

**What it does NOT detect:**

- API key exfiltration (the key leaving your machine in a request body — that requires packet inspection)
- Provider-side unauthorized usage (use the planned `tokenguard key-audit` feature for that)
- Prompt injection content (it only looks at token ratios, not content)

---

## Reporting Security Issues

If you find a security issue in TokenGuard itself (not a usage question), please open a GitHub Issue marked `[SECURITY]`. For anything sensitive, email the maintainer directly using the contact in `pyproject.toml`.

Don't include your session JSONL files in bug reports — those contain your conversation history.
