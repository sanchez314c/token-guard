"""Session Analyzer — parse Claude Code JSONL files for token distribution."""

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .colors import C
from .config import load_config

# Block-element characters used to draw fractional bar segments.
BAR_CHARS = " ▏▎▍▌▋▊▉█"

# Number of recent turns to display in the timeline section.
_TIMELINE_MAX_TURNS: int = 40


def fmt(n: int) -> str:
    """Format a token count as a compact human-readable string.

    Examples::

        >>> fmt(1_500_000)
        '1.5M'
        >>> fmt(42_000)
        '42.0K'
        >>> fmt(7)
        '7'

    Args:
        n: Raw token count.

    Returns:
        Formatted string such as ``'1.5M'``, ``'42.0K'``, or ``'7'``.
    """
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def bar(value: int, max_val: int, width: int, color: str) -> str:
    """Render a coloured Unicode block-element progress bar.

    Args:
        value: Current value to represent.
        max_val: Maximum possible value (maps to full bar width).
        width: Target character width of the bar.
        color: ANSI escape code string to colour the filled portion.

    Returns:
        A string of exactly *width* printable characters (plus ANSI codes).
    """
    if max_val == 0:
        return " " * width
    ratio = min(1.0, value / max_val)
    full = int(ratio * width)
    remainder = (ratio * width) - full
    partial = int(remainder * 8)
    b = color + "█" * full
    if full < width and partial > 0:
        b += BAR_CHARS[partial]
        full += 1
    return b + C["0"] + " " * (width - full)


def parse_session(
    filepath: Path,
    max_events: int = 10000,
) -> tuple[list[dict[str, Any]], defaultdict]:
    """Extract per-turn token usage from a Claude Code session JSONL file.

    Lines that are not valid JSON or do not contain token usage data are
    silently skipped. Added robustness for large files and edge cases.

    Args:
        filepath: Path to the ``.jsonl`` session file.
        max_events: Safety limit to prevent memory exhaustion on huge sessions.

    Returns:
        A ``(events, models)`` tuple where *events* is a list of per-turn
        dicts and *models* is a ``defaultdict`` keyed by model name
        accumulating aggregate token counts.
    """
    events: list[dict[str, Any]] = []
    models: defaultdict = defaultdict(
        lambda: {"input": 0, "output": 0, "cache_create": 0, "cache_read": 0}
    )

    try:
        if filepath.stat().st_size > 50 * 1024 * 1024:  # 50MB safety
            size_mb = filepath.stat().st_size / 1024 / 1024
            print(
                f"{C['y']}Warning: Large session file {filepath} "
                f"({size_mb:.1f}MB) - limiting parse{C['0']}"
            )

        with open(filepath) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if obj.get("type") != "assistant":
                    continue

                msg = obj.get("message", {})
                if not isinstance(msg, dict):
                    continue

                usage = msg.get("usage")
                if not usage or not isinstance(usage, dict):
                    continue

                model: str = msg.get("model", "unknown")
                inp: int = usage.get("input_tokens", 0)
                out: int = usage.get("output_tokens", 0)
                cc: int = usage.get("cache_creation_input_tokens", 0)
                cr: int = usage.get("cache_read_input_tokens", 0)

                ts: str = obj.get("timestamp", "")
                req_id: str = obj.get("requestId", msg.get("id", ""))

                events.append(
                    {
                        "model": model,
                        "input": inp,
                        "output": out,
                        "cache_create": cc,
                        "cache_read": cr,
                        "total": inp + out + cc,
                        "timestamp": ts,
                        "request_id": req_id,
                    }
                )

                models[model]["input"] += inp
                models[model]["output"] += out
                models[model]["cache_create"] += cc
                models[model]["cache_read"] += cr

                if len(events) >= max_events:
                    print(f"{C['y']}Warning: Reached max_events limit for {filepath}{C['0']}")
                    break
    except OSError as exc:
        print(f"{C['y']}Warning: could not read session file {filepath}: {exc}{C['0']}")
    except (KeyError, TypeError, ValueError) as exc:
        print(f"{C['y']}Data error parsing {filepath}: {exc}{C['0']}")

    return events, models


def find_sessions(projects_dir: "str | None" = None) -> list[Path]:
    """Locate all non-empty session JSONL files under *projects_dir*.

    Args:
        projects_dir: Root directory to search. When ``None`` the path is
            taken from the TokenGuard configuration
            (``claude_projects_dir``).

    Returns:
        List of :class:`~pathlib.Path` objects sorted by modification time,
        most-recent first.
    """
    if projects_dir is None:
        config = load_config()
        projects_dir = config.get("claude_projects_dir", "~/.claude/projects")

    import os

    projects_path = Path(os.path.expanduser(projects_dir))
    if not projects_path.exists():
        return []

    sessions = []
    for jsonl in projects_path.rglob("*.jsonl"):
        try:
            if jsonl.stat().st_size > 0:
                sessions.append(jsonl)
        except OSError:
            continue

    def _mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    return sorted(sessions, key=_mtime, reverse=True)


def display_session(
    filepath: Path,
    events: list[dict[str, Any]],
    models: defaultdict,
) -> None:
    """Print a full token-distribution analysis for a single session.

    Args:
        filepath: Path to the session file (used for metadata display).
        events: Per-turn event list returned by :func:`parse_session`.
        models: Per-model aggregate dict returned by :func:`parse_session`.
    """
    sid = filepath.stem
    _st = filepath.stat()
    mtime = datetime.fromtimestamp(_st.st_mtime)
    fsize = _st.st_size

    total_in = sum(e["input"] for e in events)
    total_out = sum(e["output"] for e in events)
    total_cc = sum(e["cache_create"] for e in events)
    total_cr = sum(e["cache_read"] for e in events)
    total_all = total_in + total_out + total_cc

    print()
    print(
        f"{C['B']}{C['c']}╔══════════════════════════════════════════════════════════════════╗{C['0']}"
    )
    header = "║  TOKEN DISTRIBUTION ANALYSIS                                   ║"
    print(f"{C['B']}{C['c']}{header}{C['0']}")
    print(
        f"{C['B']}{C['c']}╚══════════════════════════════════════════════════════════════════╝{C['0']}"
    )
    print()
    print(f"  {C['d']}Session:{C['0']}  {C['w']}{sid}{C['0']}")
    print(f"  {C['d']}Modified:{C['0']} {mtime.strftime('%Y-%m-%d %H:%M')}")
    print(f"  {C['d']}Size:{C['0']}     {fsize / 1024 / 1024:.1f} MB")
    print(f"  {C['d']}Turns:{C['0']}    {len(events)}")
    print()

    print(f"  {C['B']}TOTALS{C['0']}")
    print(f"  {'─' * 50}")
    mx = max(total_in, total_out, total_cc, 1)
    bw = 35
    print(f"  {C['g']}▼ Input:{C['0']}        {fmt(total_in):>8}  {bar(total_in, mx, bw, C['g'])}")
    print(
        f"  {C['r']}▲ Output:{C['0']}       {fmt(total_out):>8}  {bar(total_out, mx, bw, C['r'])}"
    )
    print(f"  {C['y']}◆ Cache Write:{C['0']}  {fmt(total_cc):>8}  {bar(total_cc, mx, bw, C['y'])}")
    print(f"  {C['b']}◇ Cache Read:{C['0']}   {fmt(total_cr):>8}  {bar(total_cr, mx, bw, C['b'])}")
    print(f"  {'─' * 50}")
    print(f"  {C['B']}{C['w']}  Total Burn:    {fmt(total_all):>8}{C['0']}")

    if total_in + total_out > 0:
        ratio = total_out / (total_in + total_out) * 100
        print(f"  {C['d']}  Output ratio: {ratio:.1f}%{C['0']}")
    if total_cr > 0 and total_cc > 0:
        hit = total_cr / (total_cr + total_cc) * 100
        print(f"  {C['d']}  Cache hit:    {hit:.1f}%{C['0']}")
    print()

    # Per-model breakdown.
    if models:
        print(f"  {C['B']}BY MODEL{C['0']}")
        print(f"  {'─' * 50}")
        model_totals: dict[str, int] = {
            m: c["input"] + c["output"] + c["cache_create"] for m, c in models.items()
        }
        mx_m = max(model_totals.values()) if model_totals else 1

        for model in sorted(model_totals, key=model_totals.get, reverse=True):  # type: ignore[arg-type]
            c = models[model]
            total = model_totals[model]
            short = model.replace("claude-", "").replace("-20", "")
            print(f"  {C['m']}{short:>25}{C['0']}  {fmt(total):>8}  {bar(total, mx_m, bw, C['m'])}")
            print(
                f"  {' ' * 25}  {C['d']}in:{fmt(c['input'])} "
                f"out:{fmt(c['output'])} cache:{fmt(c['cache_create'])}{C['0']}"
            )
        print()

    # Token flow timeline (last _TIMELINE_MAX_TURNS turns).
    display_events = events[-_TIMELINE_MAX_TURNS:] if len(events) > _TIMELINE_MAX_TURNS else events
    if len(display_events) > 1:
        print(f"  {C['B']}TOKEN FLOW (last {len(display_events)} turns){C['0']}")
        print(f"  {'─' * 62}")
        print(f"  {C['d']}  Turn  {'Input':>8} {'Output':>8}  Distribution{C['0']}")
        print(f"  {'─' * 62}")

        for idx, e in enumerate(display_events):
            turn = len(events) - len(display_events) + idx + 1
            inp, out, cc = e["input"], e["output"], e["cache_create"]
            total = inp + out + cc
            if total == 0:
                continue

            bw2 = 30
            iw = int(inp / max(total, 1) * bw2)
            ow = int(out / max(total, 1) * bw2)
            cw = bw2 - iw - ow

            b = C["g"] + "█" * iw + C["r"] + "█" * ow + C["y"] + "█" * max(0, cw) + C["0"]
            ms = e["model"].replace("claude-", "")[:12]
            print(
                f"  {C['d']}{turn:>5}{C['0']}  "
                f"{C['g']}{fmt(inp):>8}{C['0']} {C['r']}{fmt(out):>8}{C['0']}  "
                f"{b}  {C['d']}{ms}{C['0']}"
            )

        print(f"  {'─' * 62}")
        legend = (
            f"  {C['d']}  Legend: {C['g']}█ input{C['0']} "
            f"{C['r']}█ output{C['0']} {C['y']}█ cache write{C['0']}"
        )
        print(legend)
        print()


def display_top(sessions: list[Path], n: int = 10) -> list[tuple[Path, int, int]]:
    """Print the top *n* sessions ranked by total token burn.

    Sessions with zero tokens are excluded from the ranking.

    Args:
        sessions: List of session file paths (e.g. from :func:`find_sessions`).
        n: Maximum number of sessions to display.

    Returns:
        Full ranked list of ``(path, total_tokens, turn_count)`` tuples
        (may be longer than *n*; display is limited to *n* rows).
    """
    print()
    print(
        f"{C['B']}{C['c']}╔══════════════════════════════════════════════════════════════════╗{C['0']}"
    )
    header = "║  TOP SESSIONS BY TOKEN BURN                                    ║"
    print(f"{C['B']}{C['c']}{header}{C['0']}")
    print(
        f"{C['B']}{C['c']}╚══════════════════════════════════════════════════════════════════╝{C['0']}"
    )
    print()

    stats: list[tuple[Path, int, int]] = []
    for s in sessions:
        try:
            events, _ = parse_session(s)
            total = sum(e["total"] for e in events)
            if total > 0:
                stats.append((s, total, len(events)))
        except Exception:  # noqa: BLE001
            continue

    stats.sort(key=lambda x: -x[1])
    mx = stats[0][1] if stats else 1

    print(f"  {'#':>3}  {'Session ID':>40}  {'Tokens':>10}  {'Turns':>6}  {'Burn':>30}")
    print(f"  {'─' * 95}")

    for i, (path, total, turns) in enumerate(stats[:n]):
        sid = path.stem[:40]
        print(
            f"  {i + 1:>3}  {C['w']}{sid:>40}{C['0']}  "
            f"{fmt(total):>10}  {turns:>6}  {bar(total, mx, 30, C['r'])}"
        )

    print()
    grand = sum(t for _, t, _ in stats)
    print(
        f"  {C['B']}Grand total across {len(stats)} sessions: {C['c']}{fmt(grand)}{C['0']} tokens"
    )
    print()
    return stats
