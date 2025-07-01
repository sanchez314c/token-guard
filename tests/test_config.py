"""Tests for tokenguard.config module."""

import json
from pathlib import Path
from unittest.mock import patch

from tokenguard.config import (
    DEFAULT_CONFIG,
    _validate_config,
    load_config,
    save_default_config,
)


class TestDefaultConfig:
    """Verify DEFAULT_CONFIG shape and values."""

    def test_has_required_keys(self):
        required = {
            "data_dir",
            "poll_interval",
            "log_max_bytes",
            "log_backup_count",
            "ai_endpoints",
            "allowlist_patterns",
            "claude_projects_dir",
        }
        assert required.issubset(DEFAULT_CONFIG.keys())

    def test_poll_interval_positive(self):
        assert DEFAULT_CONFIG["poll_interval"] > 0

    def test_ai_endpoints_non_empty(self):
        assert len(DEFAULT_CONFIG["ai_endpoints"]) > 0
        assert all(isinstance(e, str) for e in DEFAULT_CONFIG["ai_endpoints"])

    def test_allowlist_patterns_are_dicts(self):
        assert all(isinstance(p, dict) for p in DEFAULT_CONFIG["allowlist_patterns"])


class TestValidateConfig:
    """Verify config validation and sanitization."""

    def test_valid_config_passes_through(self):
        config = DEFAULT_CONFIG.copy()
        result = _validate_config(config)
        assert result["poll_interval"] == DEFAULT_CONFIG["poll_interval"]

    def test_invalid_poll_interval_falls_back(self):
        config = {**DEFAULT_CONFIG, "poll_interval": -1}
        result = _validate_config(config)
        assert result["poll_interval"] == DEFAULT_CONFIG["poll_interval"]

    def test_zero_poll_interval_falls_back(self):
        config = {**DEFAULT_CONFIG, "poll_interval": 0}
        result = _validate_config(config)
        assert result["poll_interval"] == DEFAULT_CONFIG["poll_interval"]

    def test_string_poll_interval_falls_back(self):
        config = {**DEFAULT_CONFIG, "poll_interval": "fast"}
        result = _validate_config(config)
        assert result["poll_interval"] == DEFAULT_CONFIG["poll_interval"]

    def test_invalid_log_max_bytes_falls_back(self):
        config = {**DEFAULT_CONFIG, "log_max_bytes": 100}
        result = _validate_config(config)
        assert result["log_max_bytes"] == DEFAULT_CONFIG["log_max_bytes"]

    def test_invalid_endpoints_falls_back(self):
        config = {**DEFAULT_CONFIG, "ai_endpoints": "not a list"}
        result = _validate_config(config)
        assert result["ai_endpoints"] == DEFAULT_CONFIG["ai_endpoints"]

    def test_empty_endpoints_falls_back(self):
        config = {**DEFAULT_CONFIG, "ai_endpoints": []}
        result = _validate_config(config)
        assert result["ai_endpoints"] == DEFAULT_CONFIG["ai_endpoints"]

    def test_invalid_allowlist_falls_back(self):
        config = {**DEFAULT_CONFIG, "allowlist_patterns": "not a list"}
        result = _validate_config(config)
        assert result["allowlist_patterns"] == DEFAULT_CONFIG["allowlist_patterns"]

    def test_empty_claude_projects_dir_falls_back(self):
        config = {**DEFAULT_CONFIG, "claude_projects_dir": ""}
        result = _validate_config(config)
        assert result["claude_projects_dir"] == DEFAULT_CONFIG["claude_projects_dir"]


class TestLoadConfig:
    """Verify config file loading and merge behavior."""

    def test_no_config_file_returns_defaults(self):
        with patch("tokenguard.config.get_config_path") as mock_path:
            mock_path.return_value = Path("/nonexistent/config.json")
            config = load_config()
            assert config == DEFAULT_CONFIG

    def test_valid_config_file_merges(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"poll_interval": 10}))

        with patch("tokenguard.config.get_config_path", return_value=config_file):
            config = load_config()
            assert config["poll_interval"] == 10
            assert config["ai_endpoints"] == DEFAULT_CONFIG["ai_endpoints"]

    def test_corrupt_config_returns_defaults(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text("not json at all")

        with patch("tokenguard.config.get_config_path", return_value=config_file):
            config = load_config()
            assert config == DEFAULT_CONFIG

    def test_non_dict_config_returns_defaults(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps([1, 2, 3]))

        with patch("tokenguard.config.get_config_path", return_value=config_file):
            config = load_config()
            assert config == DEFAULT_CONFIG


class TestSaveDefaultConfig:
    """Verify default config file creation."""

    def test_creates_config_when_absent(self, tmp_path):
        config_file = tmp_path / "subdir" / "config.json"

        with patch("tokenguard.config.get_config_path", return_value=config_file):
            result = save_default_config()
            assert result == config_file
            assert config_file.exists()
            data = json.loads(config_file.read_text())
            assert data == DEFAULT_CONFIG

    def test_does_not_overwrite_existing(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"poll_interval": 99}))

        with patch("tokenguard.config.get_config_path", return_value=config_file):
            save_default_config()
            data = json.loads(config_file.read_text())
            assert data["poll_interval"] == 99
