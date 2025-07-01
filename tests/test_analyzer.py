"""Tests for tokenguard.analyzer module."""

import json

from tokenguard.analyzer import bar, fmt, parse_session


class TestFmt:
    """Verify token count formatting."""

    def test_millions(self):
        assert fmt(1_500_000) == "1.5M"

    def test_exact_million(self):
        assert fmt(1_000_000) == "1.0M"

    def test_thousands(self):
        assert fmt(42_000) == "42.0K"

    def test_exact_thousand(self):
        assert fmt(1_000) == "1.0K"

    def test_small_number(self):
        assert fmt(7) == "7"

    def test_zero(self):
        assert fmt(0) == "0"

    def test_large_millions(self):
        assert fmt(10_500_000) == "10.5M"


class TestBar:
    """Verify bar rendering logic."""

    def test_zero_max_returns_spaces(self):
        result = bar(100, 0, 10, "\033[91m")
        assert result.strip() == ""

    def test_full_bar(self):
        result = bar(100, 100, 10, "\033[91m")
        assert "█" in result

    def test_zero_value(self):
        result = bar(0, 100, 10, "\033[91m")
        # Should be mostly spaces
        stripped = result.replace("\033[91m", "").replace("\033[0m", "")
        assert stripped.strip() == ""

    def test_half_bar(self):
        result = bar(50, 100, 10, "\033[91m")
        assert "█" in result


class TestParseSession:
    """Verify JSONL session parsing."""

    def _write_session(self, tmp_path, entries):
        filepath = tmp_path / "test-session.jsonl"
        lines = [json.dumps(e) for e in entries]
        filepath.write_text("\n".join(lines))
        return filepath

    def test_empty_file(self, tmp_path):
        filepath = tmp_path / "empty.jsonl"
        filepath.write_text("")
        events, models = parse_session(filepath)
        assert events == []
        assert len(models) == 0

    def test_valid_assistant_entry(self, tmp_path):
        entries = [
            {
                "type": "assistant",
                "timestamp": "2026-04-01T12:00:00Z",
                "message": {
                    "model": "claude-sonnet-4-6",
                    "usage": {
                        "input_tokens": 1000,
                        "output_tokens": 500,
                        "cache_creation_input_tokens": 200,
                        "cache_read_input_tokens": 100,
                    },
                },
            }
        ]
        filepath = self._write_session(tmp_path, entries)
        events, models = parse_session(filepath)

        assert len(events) == 1
        assert events[0]["input"] == 1000
        assert events[0]["output"] == 500
        assert events[0]["cache_create"] == 200
        assert events[0]["cache_read"] == 100
        assert events[0]["total"] == 1700  # input + output + cache_create
        assert events[0]["model"] == "claude-sonnet-4-6"

        assert "claude-sonnet-4-6" in models
        assert models["claude-sonnet-4-6"]["input"] == 1000

    def test_skips_non_assistant_types(self, tmp_path):
        entries = [
            {"type": "human", "message": {"content": "hello"}},
            {
                "type": "assistant",
                "message": {
                    "model": "claude-sonnet-4-6",
                    "usage": {"input_tokens": 100, "output_tokens": 50},
                },
            },
        ]
        filepath = self._write_session(tmp_path, entries)
        events, models = parse_session(filepath)
        assert len(events) == 1

    def test_skips_invalid_json(self, tmp_path):
        filepath = tmp_path / "bad.jsonl"
        filepath.write_text("not json\n{bad json}\n")
        events, models = parse_session(filepath)
        assert events == []

    def test_skips_entries_without_usage(self, tmp_path):
        entries = [
            {"type": "assistant", "message": {"model": "test", "content": "hi"}},
        ]
        filepath = self._write_session(tmp_path, entries)
        events, models = parse_session(filepath)
        assert events == []

    def test_max_events_limit(self, tmp_path):
        entry = {
            "type": "assistant",
            "message": {
                "model": "test",
                "usage": {"input_tokens": 10, "output_tokens": 5},
            },
        }
        entries = [entry] * 100
        filepath = self._write_session(tmp_path, entries)
        events, models = parse_session(filepath, max_events=10)
        assert len(events) == 10

    def test_multiple_models_aggregated(self, tmp_path):
        entries = [
            {
                "type": "assistant",
                "message": {
                    "model": "model-a",
                    "usage": {"input_tokens": 100, "output_tokens": 50},
                },
            },
            {
                "type": "assistant",
                "message": {
                    "model": "model-b",
                    "usage": {"input_tokens": 200, "output_tokens": 100},
                },
            },
            {
                "type": "assistant",
                "message": {
                    "model": "model-a",
                    "usage": {"input_tokens": 300, "output_tokens": 150},
                },
            },
        ]
        filepath = self._write_session(tmp_path, entries)
        events, models = parse_session(filepath)

        assert len(events) == 3
        assert models["model-a"]["input"] == 400
        assert models["model-b"]["input"] == 200

    def test_nonexistent_file(self, tmp_path):
        filepath = tmp_path / "missing.jsonl"
        events, models = parse_session(filepath)
        assert events == []
