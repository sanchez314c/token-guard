"""TokenGuard CLI — AI API Token Security & Traffic Analyzer.

Usage:
  tokenguard                  Show current status (one-shot)
  tokenguard watch            Start network watchdog (live monitor)
  tokenguard watch --enforce  Kill unauthorized processes automatically
  tokenguard watch --dry-run  Show what would be killed (no action)
  tokenguard audit            Run security audit
  tokenguard analyze          Analyze current/latest session tokens
  tokenguard analyze <id>     Analyze specific session
  tokenguard top [N]          Top N sessions by token burn
  tokenguard all              All sessions ranked
  tokenguard log              Tail connection log
  tokenguard help             Show this help
"""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

from .config import get_data_dir, save_default_config

# Default number of log lines to tail when no count is specified.
DEFAULT_LOG_LINES: int = 50

# Default number of top sessions to display.
DEFAULT_TOP_N: int = 10


def _parse_int_arg(value: str, name: str, minimum: int = 1) -> int:
    """Parse a CLI integer argument, exiting with a useful message on failure.

    Args:
        value: The raw string value supplied by the user.
        name: Argument name used in the error message.
        minimum: The smallest value considered valid (inclusive).

    Returns:
        The parsed integer.
    """
    try:
        n = int(value)
    except ValueError:
        print(f"Error: '{value}' is not a valid integer for {name}.")
        sys.exit(1)

    if n < minimum:
        print(f"Error: {name} must be at least {minimum}, got {n}.")
        sys.exit(1)

    return n


def main() -> None:
    """Entry point for the TokenGuard CLI."""
    save_default_config()
    data_dir: Path = get_data_dir()

    args = sys.argv[1:]
    cmd = args[0] if args else "status"
    json_output = "--json" in args

    if cmd in ("help", "--help", "-h"):
        print(__doc__)
        return

    if cmd == "watch":
        from .watchdog import run_watchdog

        enforce = "--enforce" in args
        dry_run = "--dry-run" in args
        run_watchdog(
            daemon="--daemon" in args,
            verbose="--quiet" not in args,
            enforce=enforce,
            dry_run=dry_run,
        )

    elif cmd == "status":
        from .watchdog import run_status

        run_status(json_output=json_output)

    elif cmd == "audit":
        from .audit import run_audit

        run_audit()

    elif cmd == "analyze":
        from .analyzer import display_session, find_sessions, parse_session

        sessions = find_sessions()
        if not sessions:
            print("No session files found.")
            return

        target = args[1] if len(args) > 1 else None
        if target:
            matches = [s for s in sessions if target in s.stem]
            if not matches:
                print(f"No session matching '{target}'")
                return
            filepath = matches[0]
        else:
            filepath = sessions[0]

        events, models = parse_session(filepath)
        if not events:
            print(f"No token data in {filepath.stem}")
            return
        display_session(filepath, events, models)

    elif cmd == "top":
        from .analyzer import display_top, find_sessions

        n = _parse_int_arg(args[1], "N") if len(args) > 1 else DEFAULT_TOP_N
        sessions = find_sessions()
        display_top(sessions, n)

    elif cmd == "all":
        from .analyzer import display_top, find_sessions

        sessions = find_sessions()
        display_top(sessions, len(sessions))

    elif cmd == "log":
        log_path = data_dir / "connections.jsonl"
        if not log_path.exists():
            print("No connection log. Run 'tokenguard watch' first.")
            return
        n = _parse_int_arg(args[1], "N") if len(args) > 1 else DEFAULT_LOG_LINES
        try:
            os.execvp("tail", ["tail", f"-{n}", "-f", str(log_path)])
        except OSError as exc:
            print(f"Error: could not exec tail: {exc}")
            sys.exit(1)

    else:
        print(f"Unknown command: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
