# TokenGuard — Development Guide

## Prerequisites

- Python 3.9+
- Node.js 18+ (for GUI only)
- npm (for GUI only)
- `psutil` Python package (auto-installed, optional fallback to `ss`)
- Linux (Ubuntu 24.04+ tested)

## Setup

### Python CLI

```bash
git clone https://github.com/sanchez314c/tokenguard.git
cd tokenguard
pip install -e .
```

Verify:
```bash
tokenguard help
tokenguard status
```

### Electron GUI

```bash
cd gui
npm install
npm run dev       # runs with --no-sandbox
```

Or use the convenience script from project root:
```bash
./run-source-linux.sh
```

## Project Structure

```
tokenguard/
  __init__.py          Version declaration
  __main__.py          CLI entry point, command routing
  config.py            Config management, defaults, validation
  watchdog.py          Network monitor, allowlist, enforce mode
  analyzer.py          Session JSONL parser, token analysis
  audit.py             Cross-reference security audit

gui/
  main.js              Electron main process, IPC, data collection
  preload.js           Context bridge (secure IPC exposure)
  index.html           8-panel dashboard (all UI in one file)
  package.json         Electron app manifest

addons/
  proxy-tap/           Optional proxy instrumentation (planned)

docs/                  Documentation
archive/               Backup zip files
```

## How the Two Sides Work

The Python CLI and Electron GUI are independent. They share state through `~/.tokenguard/`:

- `config.json` — both read it
- `connections.jsonl` — CLI watchdog writes, GUI reads
- `kills.jsonl` — CLI enforce mode writes, GUI reads

Neither requires the other to run. You can use just the CLI, just the GUI, or both.

## Making Changes

### Python CLI

All source in `tokenguard/`. Key rules:

1. Keep `__main__.py` thin — it routes commands, nothing else
2. Config defaults live in `config.py:DEFAULT_CONFIG` — update both Python and GUI defaults in sync
3. ANSI color codes use the `C` dict pattern across all modules
4. `psutil` is optional — every psutil call must have a fallback path

Run the CLI during development:
```bash
python -m tokenguard status
python -m tokenguard watch --dry-run
python -m tokenguard audit
python -m tokenguard analyze
```

### Electron GUI

All source in `gui/`. Key rules:

1. `main.js` handles all data collection synchronously on IPC request
2. `preload.js` exposes only the IPC bridge — no Node APIs leak to renderer
3. `index.html` contains all CSS and JS inline — no bundler, no framework
4. Session files are cached by mtime to avoid re-reading on every poll cycle
5. DNS is re-resolved every poll cycle to handle CDN IP changes

Run the GUI:
```bash
cd gui && npm run dev
```

### Keeping CLI and GUI in Sync

When changing defaults, update both:
- `tokenguard/config.py` → `DEFAULT_CONFIG`
- `gui/main.js` → `getDefaultConfig()`

When adding new AI endpoints or allowlist rules, both files must match.

## Linux Sandbox Note

Electron on Linux needs either `--no-sandbox` or:
```bash
sudo sysctl -w kernel.unprivileged_userns_clone=1
```

The `npm run dev` script and `run-source-linux.sh` both pass `--no-sandbox`.

## Data Files

During development, TokenGuard creates files in `~/.tokenguard/`:

```bash
ls -la ~/.tokenguard/
# config.json        — auto-created on first run
# connections.jsonl   — written by watchdog
# kills.jsonl         — written by enforce mode
```

To reset to clean state:
```bash
rm -rf ~/.tokenguard/
```

Next run of `tokenguard` recreates the directory and default config.
