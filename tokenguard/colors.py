"""Shared ANSI colour codes for terminal output."""

# ANSI colour codes used throughout TokenGuard modules.
# Centralised here to avoid duplication across analyzer, watchdog, and audit.
C: dict[str, str] = {
    "r": "\033[91m",  # red
    "g": "\033[92m",  # green
    "y": "\033[93m",  # yellow
    "b": "\033[94m",  # blue
    "m": "\033[95m",  # magenta
    "c": "\033[96m",  # cyan
    "w": "\033[97m",  # white
    "d": "\033[2m",  # dim
    "B": "\033[1m",  # bold
    "0": "\033[0m",  # reset
}
