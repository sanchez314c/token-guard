# Proxy Tap Addon

Optional instrumentation for local AI proxies (e.g., claude-proxy).

When installed, intercepts API requests flowing through your local proxy and logs token counts to `~/.tokenguard/traffic.jsonl`. This enables the traffic spike detection phase of `tokenguard audit`.

## Status

Planned. Not yet implemented.

## Expected Log Format

Each proxied request writes one JSONL entry:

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

## Integration

The `tokenguard audit` command already reads `~/.tokenguard/traffic.jsonl` when present. No configuration needed beyond generating the file.
