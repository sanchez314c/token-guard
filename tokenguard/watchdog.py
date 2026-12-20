"""Network Watchdog — monitors outbound connections to AI API endpoints."""

import contextlib
import json
import os
import signal
import socket
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

try:
    import psutil
except ImportError:
    psutil = None  # type: ignore[assignment]

from .colors import C
from .config import get_data_dir, load_config

# Seconds to wait for graceful SIGTERM before escalating to SIGKILL.
_SIGTERM_GRACE_PERIOD: float = 2.0

# Seconds to wait before killing an unauthorized process in enforce mode.
_ENFORCE_COUNTDOWN: float = 3.0

# Maximum length (chars) captured from a process cmdline.
_CMDLINE_MAX_LEN: int = 200

# PID values at or below this threshold are considered system processes.
_MIN_KILLABLE_PID: int = 1


def send_notification(title: str, message: str) -> None:
    """Send desktop notification on Linux using notify-send (best effort)."""
    with contextlib.suppress(FileNotFoundError, subprocess.SubprocessError, OSError):
        subprocess.run(
            ["notify-send", "--app-name=TokenGuard", title, message],
            check=False,
            timeout=5,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def resolve_ai_hosts(endpoints: list[str]) -> dict[str, str]:
    """Resolve AI endpoint hostnames to IP addresses.

    Args:
        endpoints: List of hostnames to resolve.

    Returns:
        Mapping of IP address strings to their originating hostname.
    """
    ip_to_host: dict[str, str] = {}
    for host in endpoints:
        try:
            ips = socket.getaddrinfo(host, 443, socket.AF_INET)
            for info in ips:
                ip = str(info[4][0])
                ip_to_host[ip] = host
        except socket.gaierror:
            pass
    return ip_to_host


def get_connections_psutil(ip_to_host: dict[str, str]) -> list[dict[str, Any]]:
    """Return AI-bound TCP connections using psutil.

    Args:
        ip_to_host: Mapping of remote IP to hostname produced by
            :func:`resolve_ai_hosts`.

    Returns:
        List of connection detail dictionaries.
    """
    results: list[dict[str, Any]] = []
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status != "ESTABLISHED" or not conn.raddr:
            continue
        remote_ip = conn.raddr.ip
        if remote_ip not in ip_to_host:
            continue

        proc_name = ""
        cmdline = ""
        user = ""
        try:
            proc = psutil.Process(conn.pid)
            proc_name = proc.name()
            cmdline = " ".join(proc.cmdline())[:_CMDLINE_MAX_LEN]
            user = proc.username()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            proc_name = f"<pid:{conn.pid}>"

        results.append(
            {
                "remote_host": ip_to_host[remote_ip],
                "remote_ip": remote_ip,
                "remote_port": conn.raddr.port,
                "local_port": conn.laddr.port if conn.laddr else 0,
                "pid": conn.pid or 0,
                "process": proc_name,
                "cmdline": cmdline,
                "user": user,
            }
        )
    return results


def get_connections_ss(ip_to_host: dict[str, str]) -> list[dict[str, Any]]:
    """Return AI-bound TCP connections by parsing ``ss`` output.

    Used as a fallback when psutil is unavailable.

    Args:
        ip_to_host: Mapping of remote IP to hostname produced by
            :func:`resolve_ai_hosts`.

    Returns:
        List of connection detail dictionaries.
    """
    import subprocess

    results: list[dict[str, Any]] = []
    try:
        out = subprocess.check_output(
            ["ss", "-tnp", "state", "established"],
            text=True,
            timeout=5,
        )
    except (
        subprocess.CalledProcessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return results

    for line in out.strip().split("\n")[1:]:
        parts = line.split()
        if len(parts) < 5:
            continue
        remote = parts[4]
        if ":" not in remote:
            continue
        remote_ip, remote_port_str = remote.rsplit(":", 1)
        remote_ip = remote_ip.strip("[]")

        if remote_ip not in ip_to_host:
            continue

        local = parts[3]
        try:
            local_port = int(local.rsplit(":", 1)[1]) if ":" in local else 0
        except ValueError:
            local_port = 0

        pid = 0
        proc_name = ""
        cmdline = ""
        proc_info = parts[5] if len(parts) > 5 else ""
        if "pid=" in proc_info:
            try:
                pid = int(proc_info.split("pid=")[1].split(",")[0].split(")")[0])
                # Validate PID is a positive integer before /proc access
                if pid > 0:
                    with open(f"/proc/{pid}/comm") as f:
                        proc_name = f.read().strip()
                    with open(f"/proc/{pid}/cmdline") as f:
                        cmdline = f.read().replace("\x00", " ").strip()[:_CMDLINE_MAX_LEN]
            except (FileNotFoundError, PermissionError, ValueError):
                pass

        try:
            remote_port = int(remote_port_str)
        except ValueError:
            remote_port = 0

        results.append(
            {
                "remote_host": ip_to_host[remote_ip],
                "remote_ip": remote_ip,
                "remote_port": remote_port,
                "local_port": local_port,
                "pid": pid,
                "process": proc_name,
                "cmdline": cmdline,
                "user": "",
            }
        )
    return results


def is_allowed(
    conn: dict[str, Any],
    allowlist: list[dict[str, str]],
) -> tuple[bool, str]:
    """Check whether a connection matches any allowlist rule.

    Args:
        conn: Connection detail dictionary.
        allowlist: List of allowlist rule dicts (from config).

    Returns:
        A ``(allowed, note)`` tuple where *allowed* is ``True`` when the
        connection matches a rule and *note* is the rule's human-readable
        description.
    """
    proc = conn.get("process", "").lower()
    cmd = conn.get("cmdline", "").lower()

    for rule in allowlist:
        proc_match = rule.get("process", "").lower()
        cmd_match = rule.get("cmdline", "").lower()

        if proc_match and proc_match in proc:
            if cmd_match:
                if cmd_match in cmd:
                    return True, rule.get("note", "")
            else:
                return True, rule.get("note", "")
        elif cmd_match and cmd_match in cmd:
            return True, rule.get("note", "")

    return False, ""


def format_connection(
    conn: dict[str, Any],
    allowed: bool,
    note: str,
    compact: bool = False,
) -> str:
    """Format a connection dict for terminal display.

    Args:
        conn: Connection detail dictionary.
        allowed: Whether the connection is on the allowlist.
        note: Human-readable rule note (empty string when not allowed).
        compact: When ``True`` emit a single-line summary; otherwise include
            the full cmdline on a second line.

    Returns:
        Formatted string ready for ``print()``.
    """
    status = f"{C['g']}✓{C['0']}" if allowed else f"{C['r']}⚠ ALERT{C['0']}"
    host = conn["remote_host"]
    pid = conn["pid"]
    proc = conn["process"] or "unknown"

    if compact:
        label = note if allowed else f"{C['r']}{proc} (PID {pid}){C['0']}"
        return (
            f"  {C['d']}PID {pid:>7}{C['0']}  {proc:<16} → {host:<35} "
            f"{status}  {C['d']}{label}{C['0']}"
        )

    return (
        f"  {status}  {C['w']}{host:<35}{C['0']}  "
        f"PID {C['c']}{pid}{C['0']}  {C['m']}{proc}{C['0']}\n"
        f"       {C['d']}{conn['cmdline'][:100]}{C['0']}"
    )


def log_connection(
    conn: dict[str, Any],
    allowed: bool,
    note: str,
    log_path: os.PathLike,
) -> None:
    """Append a connection event to the JSONL connection log.

    Args:
        conn: Connection detail dictionary.
        allowed: Whether the connection matched the allowlist.
        note: Matched rule note (empty string when not matched).
        log_path: Path to the JSONL log file.
    """
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "alert": not allowed,
        **conn,
    }
    if note:
        entry["matched_rule"] = note
    try:
        with open(log_path, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as exc:
        print(f"{C['y']}Warning: could not write to connection log: {exc}{C['0']}")


def log_kill(
    conn: dict[str, Any],
    success: bool,
    log_path: os.PathLike,
) -> None:
    """Append a process kill event to the JSONL kill log.

    Args:
        conn: Connection detail dictionary for the killed process.
        success: Whether the kill succeeded.
        log_path: Path to the JSONL log file.
    """
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "action": "kill",
        "success": success,
        **conn,
    }
    try:
        with open(log_path, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as exc:
        print(f"{C['y']}Warning: could not write to kill log: {exc}{C['0']}")


def kill_process(
    conn: dict[str, Any],
    dry_run: bool = False,
    log_path: "os.PathLike | None" = None,
) -> bool:
    """Terminate an unauthorized process by PID.

    Sends SIGTERM first, waits :data:`_SIGTERM_GRACE_PERIOD` seconds, then
    escalates to SIGKILL if the process is still alive.

    Args:
        conn: Connection detail dictionary containing at least ``pid`` and
            ``process`` keys.
        dry_run: When ``True`` only print what would happen; do not kill.
        log_path: Optional path to the kill JSONL log.

    Returns:
        ``True`` if the process was successfully terminated, ``False``
        otherwise.
    """
    pid: int = conn.get("pid", 0)
    proc_name: str = conn.get("process", "unknown")
    host: str = conn.get("remote_host", "?")

    if pid <= _MIN_KILLABLE_PID:
        print(f"  {C['r']}Cannot kill PID {pid} (system process){C['0']}")
        return False

    if dry_run:
        print(f"  {C['y']}[DRY RUN] Would kill PID {pid} ({proc_name}) → {host}{C['0']}")
        return False

    # Verify the process still exists and name still matches before killing.
    if psutil is not None:
        try:
            p = psutil.Process(pid)
            current_name = p.name()
            if current_name != proc_name:
                print(
                    f"  {C['y']}PID {pid} changed from {proc_name} to "
                    f"{current_name}, skipping{C['0']}"
                )
                return False
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False
    else:
        if not os.path.exists(f"/proc/{pid}"):
            return False

    print(f"  {C['r']}{C['B']}KILLING PID {pid} ({proc_name}) → {host}{C['0']}")

    kill_attempted = False
    try:
        os.kill(pid, signal.SIGTERM)
        kill_attempted = True
        time.sleep(_SIGTERM_GRACE_PERIOD)
        try:
            os.kill(pid, 0)  # Probe: raises OSError if already dead.
            os.kill(pid, signal.SIGKILL)
            print(f"  {C['r']}Force killed PID {pid}{C['0']}")
        except OSError:
            pass  # Already dead after SIGTERM — expected path.
    except OSError as exc:
        print(f"  {C['r']}Failed to kill PID {pid}: {exc}{C['0']}")

    # Final liveness check determines actual success.
    success = False
    try:
        os.kill(pid, 0)
        print(f"  {C['r']}WARNING: PID {pid} still alive after kill attempt{C['0']}")
    except OSError:
        if kill_attempted:
            print(f"  {C['g']}PID {pid} terminated{C['0']}")
            success = True

    if log_path is not None:
        log_kill(conn, success, log_path)

    return success


def _collect_connections(ip_to_host: dict[str, str]) -> list[dict[str, Any]]:
    """Collect connections via psutil when available, falling back to ``ss``.

    Args:
        ip_to_host: IP-to-hostname mapping from :func:`resolve_ai_hosts`.

    Returns:
        List of connection detail dictionaries.
    """
    if psutil is not None:
        return get_connections_psutil(ip_to_host)
    return get_connections_ss(ip_to_host)


def run_watchdog(
    daemon: bool = False,
    verbose: bool = True,
    enforce: bool = False,
    dry_run: bool = False,
) -> None:
    """Start the continuous network watchdog loop.

    Polls for AI-bound TCP connections at the configured interval, logs them,
    optionally prints a live dashboard, and optionally kills unauthorized
    processes in enforce mode.

    Args:
        daemon: When ``True`` suppress the screen-clear escape sequence so
            output is suitable for redirection.
        verbose: When ``False`` suppress output unless alerts are present.
        enforce: When ``True`` kill unauthorized processes (subject to
            *dry_run*).
        dry_run: When ``True`` print kill actions without executing them.
            Only meaningful when *enforce* is also ``True``.
    """
    config = load_config()
    data_dir = get_data_dir()
    log_path = data_dir / "connections.jsonl"
    kill_log = data_dir / "kills.jsonl"
    poll_interval: float = config.get("poll_interval", 5)
    endpoints: list[str] = config.get("ai_endpoints", [])
    allowlist: list[dict[str, str]] = config.get("allowlist_patterns", [])

    if psutil is None:
        print(f"{C['y']}psutil not found, using ss fallback (less detail){C['0']}")

    mode_str = ""
    if enforce and dry_run:
        mode_str = f"  {C['y']}[DRY RUN MODE — showing what would be killed]{C['0']}"
    elif enforce:
        mode_str = (
            f"  {C['r']}{C['B']}[ENFORCE MODE — unauthorized processes will be terminated]{C['0']}"
        )

    print(f"{C['B']}{C['c']}TOKENGUARD WATCHDOG{C['0']}")
    if mode_str:
        print(mode_str)
    print(f"{C['d']}Monitoring {len(endpoints)} AI endpoints | Poll: {poll_interval}s{C['0']}")
    print(f"{C['d']}Log: {log_path}{C['0']}")
    print(f"{C['d']}Allowlist: {len(allowlist)} rules{C['0']}")
    print()

    print(f"{C['d']}Resolving endpoints...{C['0']}", end=" ", flush=True)
    ip_to_host = resolve_ai_hosts(endpoints)
    print(f"{C['g']}{len(ip_to_host)} IPs mapped{C['0']}")
    print()

    seen_alerts: set[tuple[int, str]] = set()
    killed_pids: set[int] = set()
    scan_count = 0

    try:
        while True:
            scan_count += 1
            connections = _collect_connections(ip_to_host)

            # Deduplicate by (pid, remote_host).
            unique: dict[tuple[int, str], dict[str, Any]] = {}
            for conn in connections:
                key = (conn["pid"], conn["remote_host"])
                unique[key] = conn

            ts = datetime.now().strftime("%H:%M:%S")
            alerts: list[dict[str, Any]] = []
            known: list[tuple[dict[str, Any], str]] = []

            for conn in unique.values():
                allowed, note = is_allowed(conn, allowlist)
                log_connection(conn, allowed, note, log_path)

                if allowed:
                    known.append((conn, note))
                else:
                    alerts.append(conn)
                    alert_key = (conn["pid"], conn["remote_host"])
                    seen_alerts.add(alert_key)

            if verbose or alerts:
                if not daemon:
                    print("\033[2J\033[H", end="")
                print(
                    f"{C['B']}{C['c']}TOKENGUARD WATCHDOG{C['0']}  "
                    f"{C['d']}scan #{scan_count} | {ts}{C['0']}"
                )
                if enforce and not dry_run:
                    print(f"{C['r']}{C['B']}  ENFORCE MODE ACTIVE{C['0']}")
                elif enforce and dry_run:
                    print(f"{C['y']}  DRY RUN MODE{C['0']}")
                print(f"{'─' * 70}")

                if alerts:
                    print(f"\n{C['B']}{C['r']}⚠ ALERTS ({len(alerts)}){C['0']}")
                    for conn in alerts:
                        print(format_connection(conn, False, "", compact=False))
                        # Desktop notification for alerts (low difficulty quick win)
                        proc = conn.get("process", "unknown")
                        pid = conn.get("pid", 0)
                        host = conn.get("remote_host", "unknown")
                        send_notification(
                            "TokenGuard ALERT",
                            f"Unauthorized AI API connection from {proc} (PID {pid}) to {host}",
                        )

                        if enforce and conn["pid"] not in killed_pids:
                            pid = conn["pid"]
                            if dry_run:
                                kill_process(conn, dry_run=True)
                            else:
                                countdown = f"{_ENFORCE_COUNTDOWN:.0f}"
                                print(f"  {C['r']}Terminating in {countdown} seconds...{C['0']}")
                                time.sleep(_ENFORCE_COUNTDOWN)
                                if kill_process(conn, dry_run=False, log_path=kill_log):
                                    killed_pids.add(pid)
                    print()

                print(f"{C['B']}ACTIVE CONNECTIONS ({len(known)}){C['0']}")
                for conn, note in sorted(known, key=lambda x: x[0]["remote_host"]):
                    print(format_connection(conn, True, note, compact=True))

                if not known and not alerts:
                    print(f"  {C['d']}No AI API connections detected{C['0']}")

                killed_str = f" | Killed: {len(killed_pids)}" if killed_pids else ""
                print(
                    f"\n{C['d']}Total alerts: {len(seen_alerts)}"
                    f"{killed_str} | Ctrl+C to stop{C['0']}"
                )

            time.sleep(poll_interval)

    except KeyboardInterrupt:
        print(f"\n{C['y']}Watchdog stopped.{C['0']}")
        if killed_pids:
            pids_str = ", ".join(str(p) for p in killed_pids)
            print(
                f"{C['r']}Processes killed this session: "
                f"{len(killed_pids)} (PIDs: {pids_str}){C['0']}"
            )
            print(f"{C['d']}Kill log: {kill_log}{C['0']}")


def run_status(json_output: bool = False) -> int:
    """Perform a one-shot connection status check and print results.

    Returns:
        The number of unauthorized (alert) connections found.
    """
    config = load_config()
    endpoints: list[str] = config.get("ai_endpoints", [])
    allowlist: list[dict[str, str]] = config.get("allowlist_patterns", [])

    ip_to_host = resolve_ai_hosts(endpoints)
    connections = _collect_connections(ip_to_host)

    unique: dict[tuple[int, str], dict[str, Any]] = {}
    for conn in connections:
        key = (conn["pid"], conn["remote_host"])
        unique[key] = conn

    print(f"\n{C['B']}{C['c']}TOKENGUARD STATUS{C['0']}")
    print(f"{'─' * 70}")

    alert_count = 0
    for conn in sorted(unique.values(), key=lambda c: c["remote_host"]):
        allowed, note = is_allowed(conn, allowlist)
        print(format_connection(conn, allowed, note, compact=True))
        if not allowed:
            alert_count += 1

    if not unique:
        print(f"  {C['d']}No AI API connections detected{C['0']}")

    print(f"\n{C['d']}{len(unique)} connections | {alert_count} alerts{C['0']}\n")
    return alert_count
