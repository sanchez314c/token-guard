"""Tests for tokenguard.audit module."""

import json

from tokenguard.audit import load_jsonl


class TestLoadJsonl:
    """Verify JSONL file loading."""

    def test_valid_entries(self, tmp_path):
        filepath = tmp_path / "test.jsonl"
        entries = [{"a": 1}, {"b": 2}, {"c": 3}]
        filepath.write_text("\n".join(json.dumps(e) for e in entries))
        result = load_jsonl(filepath)
        assert len(result) == 3
        assert result[0] == {"a": 1}

    def test_empty_file(self, tmp_path):
        filepath = tmp_path / "empty.jsonl"
        filepath.write_text("")
        result = load_jsonl(filepath)
        assert result == []

    def test_nonexistent_file(self, tmp_path):
        filepath = tmp_path / "missing.jsonl"
        result = load_jsonl(filepath)
        assert result == []

    def test_skips_invalid_json_lines(self, tmp_path):
        filepath = tmp_path / "mixed.jsonl"
        filepath.write_text('{"valid": true}\nnot json\n{"also": "valid"}\n')
        result = load_jsonl(filepath)
        assert len(result) == 2
        assert result[0] == {"valid": True}
        assert result[1] == {"also": "valid"}

    def test_skips_blank_lines(self, tmp_path):
        filepath = tmp_path / "blanks.jsonl"
        filepath.write_text('{"a": 1}\n\n\n{"b": 2}\n')
        result = load_jsonl(filepath)
        assert len(result) == 2
