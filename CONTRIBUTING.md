# Contributing to TokenGuard

Thanks for your interest. TokenGuard is a focused security tool — contributions that keep it tight, local-first, and dependency-light are welcome.

## What We're Looking For

- New AI endpoint detections (providers, domains)
- Allowlist rule improvements
- Platform support (macOS, BSD)
- Audit signal improvements (new anomaly detection patterns)
- Bug fixes
- GUI panel additions or improvements

## What We're Not Looking For

- Cloud sync features
- Account/authentication systems
- Telemetry of any kind
- Heavy dependency additions

## Dev Setup

You need Python 3.9+ and Node.js 18+ for the GUI.

```bash
git clone https://github.com/sanchez314c/tokenguard.git
cd tokenguard

# Python CLI
pip install -e ".[dev]"

# Electron GUI (optional)
cd gui
npm install
npm start
```

Requires `psutil` for full process visibility. Falls back to parsing `ss` output if unavailable.

## Project Layout

```
tokenguard/          Python package
  __main__.py        CLI entry point, command routing
  config.py          Config load/save, defaults, data dir management
  watchdog.py        Network monitor, connection polling, enforce mode
  analyzer.py        JSONL session parser, token distribution display
  audit.py           Cross-reference audit, anomaly detection
gui/                 Electron dashboard
  main.js            Main process: IPC handlers, data collection
  preload.js         Context bridge (IPC exposure to renderer)
  index.html         8-panel dashboard UI (neo-noir glass theme)
addons/
  proxy-tap/         Optional local proxy instrumentation
```

## Making Changes

1. Fork the repo and create a branch off `main`.
2. Keep changes focused. One feature or fix per PR.
3. Test your change locally before submitting.
4. For new AI endpoints, add the domain to `DEFAULT_CONFIG["ai_endpoints"]` in `tokenguard/config.py` and the equivalent in `gui/main.js`'s `getDefaultConfig()`. Both must stay in sync.
5. For allowlist rule changes, update both `config.py` defaults and `main.js` defaults.

## Running the CLI Locally

```bash
# One-shot status
python -m tokenguard

# Watchdog
python -m tokenguard watch

# Dry-run enforce mode (no actual kills)
python -m tokenguard watch --enforce --dry-run

# Session analysis
python -m tokenguard top 10

# Security audit
python -m tokenguard audit
```

## Running the GUI Locally

```bash
cd gui
npm start
```

The GUI reads the same `~/.tokenguard/config.json` and data files as the CLI. They share state via the filesystem.

## Submitting a PR

- Title: short imperative description ("Add Groq endpoint", "Fix ss fallback parsing on BSD")
- Body: what it does, why, and how you tested it
- Keep diffs readable — don't reformat unrelated code

## Reporting Issues

Use GitHub Issues. Include:
- OS and Python version
- Whether psutil is installed
- The output of `tokenguard` or `tokenguard audit`
- Any relevant lines from `~/.tokenguard/connections.jsonl`

Don't include your session JSONL files — those contain your conversation history.
