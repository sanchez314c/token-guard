# System Dependencies

External binaries TokenGuard uses at runtime. These are standard on Ubuntu/Debian but may need installing on minimal systems.

## Required

| Binary | Package | Used By | Purpose |
|--------|---------|---------|---------|
| `python3` | python3 | CLI | Python 3.9+ runtime |
| `ss` | iproute2 | GUI, CLI fallback | TCP connection enumeration |
| `ps` | procps | GUI | Process listing |

## Optional

| Binary | Package | Used By | Purpose |
|--------|---------|---------|---------|
| `node` | nodejs | GUI | Electron runtime (18+) |
| `notify-send` | libnotify-bin | CLI watchdog | Desktop alert notifications |
| `tail` | coreutils | CLI `tokenguard log` | Log file tailing |
| `getent` | libc-bin | GUI | DNS hostname resolution |

## Install (Ubuntu/Debian)

```bash
# All required + optional
sudo apt install python3 python3-venv iproute2 procps nodejs npm libnotify-bin coreutils
```

Most of these are pre-installed on standard Ubuntu 24.04+.
