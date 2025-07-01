"""Audit — cross-reference proxy logs, watchdog data, and session files."""

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .analyzer import find_sessions, fmt, parse_session
from .colors import C
from .config import get_data_dir

# Hours of history examined by the session audit.
_AUDIT_WINDOW_HOURS: int = 24

# Maximum number of recent sessions processed during an audit.
_SESSION_AUDIT_LIMIT: int = 50

# Multiplier above the hourly average that classifies a window as a spike.
_SPIKE_MULTIPLIER: float = 3.0

# Output ratio above which a session is flagged as unusual.
_HIGH_OUTPUT_RATIO: float = 0.99

# Minimum turn count before the output ratio check is applied.
_MIN_TURNS_FOR_RATIO_CHECK: int = 10


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Load all valid JSON objects from a JSONL file.

    Lines that are empty or fail JSON parsing are silently skipped.

    Args:
        path: Path to the JSONL file.

    Returns:
        List of parsed dicts. Returns an empty list if the file does not
        exist or cannot be opened.
    """
    entries: list[dict[str, Any]] = []
    if not path.exists():
        return entries
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    except OSError:
        return entries
    return entries


def audit_connections(
    data_dir: Path,
) -> tuple[list[dict[str, Any]], defaultdict]:
    """Analyse the connection log for alert entries.

    Args:
        data_dir: TokenGuard data directory containing ``connections.jsonl``.

    Returns:
        A ``(alerts, by_process)`` tuple where *alerts* is the list of
        alert entries and *by_process* groups them by process identifier.
        Returns ``([], defaultdict(...))`` when no connection data exists.
    """
    log_path = data_dir / "connections.jsonl"
    entries = load_jsonl(log_path)

    by_process: defaultdict = defaultdict(list)

    if not entries:
        print(f"  {C['d']}No connection data. Run 'tokenguard watch' first.{C['0']}")
        return [], by_process

    alerts = [e for e in entries if e.get("alert")]
    for alert in alerts:
        key = f"{alert.get('process', 'unknown')} (PID {alert.get('pid', '?')})"
        by_process[key].append(alert)

    return alerts, by_process


def audit_traffic(data_dir: Path) -> "dict[str, Any] | None":
    """Analyse proxy traffic logs for token-volume anomalies.

    Groups requests by hour and flags windows that exceed
    :data:`_SPIKE_MULTIPLIER` times the hourly average.

    Args:
        data_dir: TokenGuard data directory containing ``traffic.jsonl``.

    Returns:
        A dict with keys ``hourly``, ``spikes``, and ``total_requests``,
        or ``None`` if no traffic log exists.
    """
    log_path = data_dir / "traffic.jsonl"
    entries = load_jsonl(log_path)

    if not entries:
        return None

    # Group by hour (YYYY-MM-DDTHH prefix).
    hourly: defaultdict = defaultdict(
        lambda: {"requests": 0, "input_tokens": 0, "output_tokens": 0}
    )
    for entry in entries:
        ts = entry.get("ts", "")[:13]
        hourly[ts]["requests"] += 1
        hourly[ts]["input_tokens"] += entry.get("request_tokens", 0)
        hourly[ts]["output_tokens"] += entry.get("response_tokens", 0)

    spikes: list[tuple[str, int, float]] = []
    if len(hourly) > 2:
        avg_tokens = sum(h["input_tokens"] + h["output_tokens"] for h in hourly.values()) / len(
            hourly
        )
        for hour, data in sorted(hourly.items()):
            total = data["input_tokens"] + data["output_tokens"]
            if avg_tokens > 0 and total > avg_tokens * _SPIKE_MULTIPLIER:
                spikes.append((hour, total, total / avg_tokens))

    return {
        "hourly": dict(hourly),
        "spikes": spikes,
        "total_requests": len(entries),
    }


def audit_sessions(
    sessions: list[Path],
    hours: int = _AUDIT_WINDOW_HOURS,
) -> list[dict[str, Any]]:
    """Analyse recent session files for token-usage anomalies.

    Only sessions modified within the last *hours* hours are examined, and
    processing is capped at :data:`_SESSION_AUDIT_LIMIT` files.

    Args:
        sessions: Candidate session paths (e.g. from
            :func:`~tokenguard.analyzer.find_sessions`).
        hours: Lookback window in hours.

    Returns:
        List of per-session summary dicts for sessions with non-zero token
        counts.
    """
    cutoff = datetime.now().timestamp() - (hours * 3600)
    recent = [s for s in sessions if s.stat().st_mtime > cutoff]

    session_data: list[dict[str, Any]] = []
    for s in recent[:_SESSION_AUDIT_LIMIT]:
        try:
            events, models = parse_session(s)
            total = sum(e["total"] for e in events)
            total_out = sum(e["output"] for e in events)
            if total > 0:
                session_data.append(
                    {
                        "session_id": s.stem,
                        "total_tokens": total,
                        "output_tokens": total_out,
                        "turns": len(events),
                        "models": list(models.keys()),
                        "mtime": s.stat().st_mtime,
                    }
                )
        except (OSError, KeyError, TypeError, ValueError):
            continue

    return session_data


def run_audit() -> None:
    """Run a full security audit and display a structured findings report."""
    data_dir = get_data_dir()

    print()
    print(
        f"{C['B']}{C['c']}╔══════════════════════════════════════════════════════════════════╗{C['0']}"
    )
    header = "║  TOKENGUARD SECURITY AUDIT                                     ║"
    print(f"{C['B']}{C['c']}{header}{C['0']}")
    print(
        f"{C['B']}{C['c']}╚══════════════════════════════════════════════════════════════════╝{C['0']}"
    )
    print()

    findings: dict[str, list[str]] = {"critical": [], "warning": [], "info": []}

    # --- 1. Connection Alerts ---
    print(f"{C['B']}1. CONNECTION ANALYSIS{C['0']}")
    print(f"{'─' * 60}")

    conn_log = data_dir / "connections.jsonl"
    conn_entries = load_jsonl(conn_log)

    if not conn_entries:
        print(f"  {C['d']}No connection data. Run 'tokenguard watch' to collect.{C['0']}")
    else:
        alerts = [e for e in conn_entries if e.get("alert")]
        total_conns = len(conn_entries)

        if alerts:
            by_proc: defaultdict = defaultdict(
                lambda: {"count": 0, "hosts": set(), "first_seen": "", "last_seen": ""}
            )
            for alert in alerts:
                key = f"{alert.get('process', '?')} (PID {alert.get('pid', '?')})"
                by_proc[key]["count"] += 1
                by_proc[key]["hosts"].add(alert.get("remote_host", ""))
                ts = alert.get("ts", "")
                if not by_proc[key]["first_seen"] or ts < by_proc[key]["first_seen"]:
                    by_proc[key]["first_seen"] = ts
                if ts > by_proc[key]["last_seen"]:
                    by_proc[key]["last_seen"] = ts

            print(
                f"  {C['r']}{C['B']}⚠ {len(alerts)} UNAUTHORIZED CONNECTIONS "
                f"from {len(by_proc)} processes{C['0']}"
            )
            for proc, data in sorted(by_proc.items(), key=lambda x: -x[1]["count"]):
                hosts = ", ".join(data["hosts"])
                print(f"    {C['r']}{proc}{C['0']}: {data['count']}x → {hosts}")
                print(
                    f"    {C['d']}First: {data['first_seen'][:19]}  "
                    f"Last: {data['last_seen'][:19]}{C['0']}"
                )
                findings["critical"].append(f"Unknown process {proc} connected to {hosts}")
        else:
            print(
                f"  {C['g']}✓ No unauthorized connections detected "
                f"({total_conns} total scanned){C['0']}"
            )

    print()

    # --- 2. Traffic Analysis ---
    print(f"{C['B']}2. TRAFFIC ANALYSIS{C['0']}")
    print(f"{'─' * 60}")

    traffic = audit_traffic(data_dir)
    if traffic is None:
        print(f"  {C['d']}No proxy traffic data. Proxy tap not installed.{C['0']}")
        print(f"  {C['d']}See addons/proxy-tap/ for installation.{C['0']}")
    else:
        print(f"  Total requests logged: {traffic['total_requests']}")
        if traffic["spikes"]:
            print(f"  {C['y']}⚠ Token volume spikes detected:{C['0']}")
            for hour, tokens, ratio in traffic["spikes"]:
                print(f"    {C['y']}{hour}: {fmt(tokens)} tokens ({ratio:.1f}x average){C['0']}")
                findings["warning"].append(
                    f"Token spike at {hour}: {fmt(tokens)} ({ratio:.1f}x avg)"
                )
        else:
            print(f"  {C['g']}✓ No unusual traffic volume patterns{C['0']}")

    print()

    # --- 3. Session Analysis ---
    print(f"{C['B']}3. SESSION ANALYSIS (last {_AUDIT_WINDOW_HOURS}h){C['0']}")
    print(f"{'─' * 60}")

    sessions = find_sessions()
    session_data = audit_sessions(sessions, hours=_AUDIT_WINDOW_HOURS)

    if session_data:
        total_tokens = sum(s["total_tokens"] for s in session_data)
        total_sessions = len(session_data)
        print(f"  Sessions: {total_sessions}  |  Total tokens: {fmt(total_tokens)}")

        # Flag sessions with suspiciously high output ratios (>99% output
        # across many turns can indicate prompt injection / runaway generation).
        high_output = [
            s
            for s in session_data
            if (
                s["output_tokens"] / max(s["total_tokens"], 1) > _HIGH_OUTPUT_RATIO
                and s["turns"] > _MIN_TURNS_FOR_RATIO_CHECK
            )
        ]
        if high_output:
            print(
                f"  {C['y']}⚠ {len(high_output)} sessions with "
                f">{_HIGH_OUTPUT_RATIO:.0%} output ratio (unusual):{C['0']}"
            )
            for s in high_output[:5]:
                print(
                    f"    {C['d']}{s['session_id'][:36]}: "
                    f"{fmt(s['total_tokens'])} tokens, {s['turns']} turns{C['0']}"
                )
                findings["warning"].append(f"High output ratio in {s['session_id'][:12]}")
        else:
            print(f"  {C['g']}✓ Token ratios normal across all sessions{C['0']}")
    else:
        print(f"  {C['d']}No recent sessions found{C['0']}")

    print()

    # --- Summary ---
    print(f"{C['B']}FINDINGS SUMMARY{C['0']}")
    print(f"{'─' * 60}")

    for finding in findings["critical"]:
        print(f"  {C['r']}CRITICAL: {finding}{C['0']}")
    for finding in findings["warning"]:
        print(f"  {C['y']}WARNING:  {finding}{C['0']}")
    for finding in findings["info"]:
        print(f"  {C['b']}INFO:     {finding}{C['0']}")
    if not any(findings.values()):
        print(f"  {C['g']}✓ ALL CLEAR — No anomalies detected{C['0']}")

    total_findings = sum(len(v) for v in findings.values())
    print(
        f"\n  {C['d']}{total_findings} findings "
        f"({len(findings['critical'])} critical, {len(findings['warning'])} warnings){C['0']}"
    )
    print()
