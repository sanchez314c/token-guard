"""Tests for tokenguard.watchdog module."""

from tokenguard.watchdog import format_connection, is_allowed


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
