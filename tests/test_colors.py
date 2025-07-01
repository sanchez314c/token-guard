"""Tests for tokenguard.colors module."""

from tokenguard.colors import C


class TestColorDict:
    """Verify the shared ANSI color dictionary."""

    def test_has_all_required_keys(self):
        required = {"r", "g", "y", "b", "m", "c", "w", "d", "B", "0"}
        assert required == set(C.keys())

    def test_all_values_are_ansi_escapes(self):
        for key, value in C.items():
            assert isinstance(value, str)
            assert value.startswith("\033["), f"C['{key}'] is not an ANSI escape"

    def test_reset_code(self):
        assert C["0"] == "\033[0m"

    def test_bold_code(self):
        assert C["B"] == "\033[1m"

    def test_imported_in_analyzer(self):
        """Verify analyzer uses the shared C dict, not a local copy."""
        from tokenguard.analyzer import C as ANALYZER_C

        assert ANALYZER_C is C

    def test_imported_in_watchdog(self):
        """Verify watchdog uses the shared C dict, not a local copy."""
        from tokenguard.watchdog import C as WATCHDOG_C

        assert WATCHDOG_C is C

    def test_imported_in_audit(self):
        """Verify audit uses the shared C dict, not a local copy."""
        from tokenguard.audit import C as AUDIT_C

        assert AUDIT_C is C
