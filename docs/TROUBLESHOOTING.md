# TokenGuard — Troubleshooting

## Common Issues

### "No AI API connections detected"

TokenGuard only detects connections to monitored endpoints. Check:

1. Is the process actually making API calls right now? Check `ss -tnp | grep 443`.
2. Are the endpoints in your config? Check `~/.tokenguard/config.json` → `ai_endpoints`.
3. DNS resolution might have failed silently. Run `getent ahostsv4 api.anthropic.com` to test.

### psutil not found / using ss fallback

Install psutil for better process visibility:
```bash
pip install psutil
```

Without psutil, TokenGuard falls back to parsing `ss -tnp` output. This works but provides less detail (no username, limited process info).

### "Permission denied" errors when scanning connections

`psutil.net_connections()` on Linux may not see connections from other users' processes when running as a regular user. Options:

- Run as your user (sees your processes only — usually sufficient)
- Run with `sudo` to see all users' connections
- Check `/proc/net/tcp` permissions: `ls -la /proc/net/tcp`

### Electron GUI won't start

**"credentials.cc: Permission denied":**
```bash
sudo sysctl -w kernel.unprivileged_userns_clone=1
```
Or run with `--no-sandbox` (the default dev scripts already do this).

**Blank/black window:**
Transparent windows on Linux require compositing. The GUI disables `gpu-compositing` to work around this, but some window managers may still have issues. Try:
```bash
cd gui && electron . --no-sandbox --disable-gpu
```

**"Cannot find module 'electron'":**
```bash
cd gui && npm install
```

### GUI shows no data

The GUI collects data independently from the CLI — it runs `ss` and reads session files directly. If panels are empty:

1. Check if `ss -tnpi state established` returns data
2. Check if `~/.claude/projects/` exists and has `.jsonl` files
3. Open DevTools (`Ctrl+Shift+I`) and check the console for errors

### Enforce mode killed the wrong process

If your allowlist is incomplete, enforce mode will kill legitimate processes. Recover:

1. Check `~/.tokenguard/kills.jsonl` to see what was killed
2. Restart the killed process
3. Add the process to your allowlist in `~/.tokenguard/config.json`
4. Test with `--dry-run` before re-enabling enforce mode

### Connection log is huge

`connections.jsonl` grows with every poll cycle. Log rotation is planned but not yet implemented. To manage size manually:

```bash
# Check size
ls -lh ~/.tokenguard/connections.jsonl

# Truncate to last 10000 lines
tail -10000 ~/.tokenguard/connections.jsonl > /tmp/tg-trim.jsonl
mv /tmp/tg-trim.jsonl ~/.tokenguard/connections.jsonl
```

### tokenguard command not found

Make sure the package is installed in your active Python environment:
```bash
pip install -e .
# or
pip install tokenguard

# Verify
which tokenguard
python -m tokenguard help
```

### Audit shows no traffic data

Traffic analysis requires the proxy tap addon (`addons/proxy-tap/`). Without it, Phase 2 of the audit is skipped. The connection and session analyses still run.

### Sessions show 0 tokens

TokenGuard reads only `assistant` type entries from session JSONL files. If a session has no assistant responses (e.g., an empty or aborted session), it shows 0 tokens. This is expected.
