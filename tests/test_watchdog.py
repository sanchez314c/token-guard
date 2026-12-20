"""Tests for tokenguard.watchdog module."""

from unittest.mock import patch

from tokenguard.watchdog import (
    format_connection,
    get_connections_ss,
    is_allowed,
    kill_process,
)


class TestIsAllowed:
    """Verify allowlist matching logic."""

    RULES = [
        {"process": "claude", "note": "Claude Code CLI"},
        {"process": "bun", "cmdline": "cli.js", "note": "Claude Code via bun"},
        {"cmdline": "anthropic-gateway", "note": "Local AI proxy"},
    ]

    def test_process_match(self):
        conn = {"process": "claude", "cmdline": "/usr/bin/claude --help"}
        allowed, note = is_allowed(conn, self.RULES)
        assert allowed is True
        assert note == "Claude Code CLI"

    def test_process_match_case_insensitive(self):
        conn = {"process": "Claude", "cmdline": ""}
        allowed, note = is_allowed(conn, self.RULES)
        assert allowed is True

    def test_cmdline_match(self):
        conn = {"process": "node", "cmdline": "/usr/bin/node anthropic-gateway"}
        allowed, note = is_allowed(conn, self.RULES)
        assert allowed is True
        assert note == "Local AI proxy"

    def test_both_must_match(self):
        conn = {"process": "bun", "cmdline": "/usr/bin/bun other-script.js"}
        allowed, note = is_allowed(conn, self.RULES)
        # process matches "bun" but cmdline doesn't contain "cli.js"
        assert allowed is False

    def test_both_match(self):
        conn = {"process": "bun", "cmdline": "/usr/bin/bun run cli.js"}
        allowed, note = is_allowed(conn, self.RULES)
        assert allowed is True
        assert note == "Claude Code via bun"

    def test_no_match(self):
        conn = {"process": "python3", "cmdline": "/usr/bin/python3 sketchy.py"}
        allowed, note = is_allowed(conn, self.RULES)
        assert allowed is False
        assert note == ""

    def test_empty_allowlist(self):
        conn = {"process": "claude", "cmdline": "claude"}
        allowed, note = is_allowed(conn, [])
        assert allowed is False

    def test_empty_conn_fields(self):
        conn = {"process": "", "cmdline": ""}
        allowed, note = is_allowed(conn, self.RULES)
        assert allowed is False


class TestGetConnectionsSs:
    """Verify ss output parsing handles malformed lines without crashing."""

    # Header line + one connection line with a non-integer local port.
    _SS_HEADER = "Netid State Recv-Q Send-Q Local Peer Process\n"

    def test_malformed_local_port_does_not_crash(self):
        """A non-integer local port must be coerced to 0, not raise ValueError."""
        ip_to_host = {"1.2.3.4": "api.anthropic.com"}
        proc_field = 'users:(("python3",pid=9999,fd=5))'
        bad_ss = (
            self._SS_HEADER
            + f"tcp ESTAB 0 0 0.0.0.0:BADPORT 1.2.3.4:443 {proc_field}\n"
        )
        with patch("subprocess.check_output", return_value=bad_ss):
            results = get_connections_ss(ip_to_host)
        assert isinstance(results, list)
        for conn in results:
            assert isinstance(conn["local_port"], int)

    def test_malformed_remote_port_does_not_crash(self):
        """A non-integer remote port must be coerced to 0, not raise ValueError."""
        ip_to_host = {"1.2.3.4": "api.anthropic.com"}
        proc_field = 'users:(("python3",pid=9999,fd=5))'
        bad_ss = (
            self._SS_HEADER
            + f"tcp ESTAB 0 0 0.0.0.0:54321 1.2.3.4:BADPORT {proc_field}\n"
        )
        with patch("subprocess.check_output", return_value=bad_ss):
            results = get_connections_ss(ip_to_host)
        assert isinstance(results, list)
        for conn in results:
            assert isinstance(conn["remote_port"], int)


class TestKillProcess:
    """Verify kill_process safety and success-flag accuracy."""

    _CONN = {"pid": 12345, "process": "sketchy", "remote_host": "api.openai.com"}

    def test_dry_run_returns_false_and_no_kill(self):
        """dry_run=True must never send signals and must return False."""
        with patch("os.kill") as mock_kill:
            result = kill_process(self._CONN, dry_run=True)
        mock_kill.assert_not_called()
        assert result is False

    def test_system_pid_refused(self):
        """PID <= _MIN_KILLABLE_PID must be refused without sending any signal."""
        with patch("os.kill") as mock_kill:
            result = kill_process({**self._CONN, "pid": 1})
        mock_kill.assert_not_called()
        assert result is False

    def test_zero_pid_refused(self):
        with patch("os.kill") as mock_kill:
            result = kill_process({**self._CONN, "pid": 0})
        mock_kill.assert_not_called()
        assert result is False

    def test_success_flag_reflects_actual_death(self):
        """success=True must only be returned when the final liveness probe fails."""
        import tokenguard.watchdog as wd

        # Simulate: psutil not available, /proc/{pid} disappears after SIGTERM.
        with (
            patch.object(wd, "psutil", None),
            patch("os.path.exists", return_value=True),  # proc exists pre-kill
            patch("time.sleep"),  # don't actually wait
            patch(
                "os.kill",
                side_effect=[
                    None,  # SIGTERM succeeds
                    None,  # probe (0) — still alive → triggers SIGKILL
                    None,  # SIGKILL succeeds
                    OSError("No such process"),  # final liveness check → dead
                ],
            ),
        ):
            result = kill_process(self._CONN)
        assert result is True

    def test_success_false_when_process_survives(self):
        """Returns False when the final liveness probe shows process still alive."""
        import tokenguard.watchdog as wd

        with (
            patch.object(wd, "psutil", None),
            patch("os.path.exists", return_value=True),
            patch("time.sleep"),
            patch(
                "os.kill",
                side_effect=[
                    None,  # SIGTERM
                    OSError("No such process"),  # probe after SIGTERM → dead path
                    None,  # final liveness probe — STILL ALIVE (unexpected)
                ],
            ),
        ):
            result = kill_process(self._CONN)
        # Process was still alive at final check → should report False.
        assert result is False


class TestFormatConnection:
    """Verify connection display formatting."""

    def test_allowed_compact(self):
        conn = {
            "remote_host": "api.anthropic.com",
            "pid": 12345,
            "process": "claude",
            "cmdline": "/usr/bin/claude",
        }
        result = format_connection(conn, True, "Claude Code", compact=True)
        assert "12345" in result
        assert "claude" in result
        assert "api.anthropic.com" in result

    def test_alert_verbose(self):
        conn = {
            "remote_host": "api.openai.com",
            "pid": 99999,
            "process": "python3",
            "cmdline": "/usr/bin/python3 /tmp/sketchy.py",
        }
        result = format_connection(conn, False, "", compact=False)
        assert "ALERT" in result
        assert "99999" in result
        assert "api.openai.com" in result
