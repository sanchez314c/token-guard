"""Configuration management for TokenGuard."""

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Minimum accepted poll interval (seconds).
_MIN_POLL_INTERVAL: int = 1

# Minimum accepted log_max_bytes (1 KB).
_MIN_LOG_BYTES: int = 1024

DEFAULT_CONFIG: dict[str, Any] = {
    "data_dir": "~/.tokenguard",
    "poll_interval": 5,
    "log_max_bytes": 52428800,  # 50 MB
    "log_backup_count": 5,
    "ai_endpoints": [
        "api.anthropic.com",
        "api.openai.com",
        "generativelanguage.googleapis.com",
        "api.x.ai",
        "api.z.ai",
        "api.moonshot.ai",
        "api.minimaxi.chat",
        "grok.com",
        "openrouter.ai",
        "api.deepseek.com",
        "api.together.xyz",
        "api.groq.com",
        "api.mistral.ai",
        "api.cohere.ai",
    ],
    "allowlist_patterns": [
        {"process": "claude", "note": "Claude Code CLI"},
        {"process": "bun", "cmdline": "cli.js", "note": "Claude Code via bun"},
        {"cmdline": "anthropic-gateway", "note": "Local AI proxy"},
        {"cmdline": "nero", "note": "NERO agent pool"},
        {"cmdline": "workspace-mcp", "note": "Google Workspace MCP"},
        {"cmdline": "mcp-server", "note": "MCP server"},
        {"cmdline": "searxng", "note": "SearXNG search"},
        {"process": "electron", "cmdline": "list-forge", "note": "ListForge app"},
    ],
    "claude_projects_dir": "~/.claude/projects",
}


def get_config_path() -> Path:
    """Return the path to the TokenGuard configuration file."""
    return Path(os.path.expanduser("~/.tokenguard/config.json"))


def get_data_dir() -> Path:
    """Return (and create if necessary) the TokenGuard data directory."""
    path = Path(os.path.expanduser("~/.tokenguard"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _validate_config(config: dict[str, Any]) -> dict[str, Any]:
    """Validate and sanitise user-supplied config values.

    Unknown keys are kept so future versions remain forward-compatible.
    Invalid values are replaced with defaults and a warning is logged.

    Args:
        config: Merged configuration dictionary (user overrides applied).

    Returns:
        The validated configuration dictionary.
    """
    # poll_interval must be a positive integer/float
    poll = config.get("poll_interval")
    if not isinstance(poll, (int, float)) or poll < _MIN_POLL_INTERVAL:
        logger.warning(
            "Invalid poll_interval %r — falling back to default %d.",
            poll,
            DEFAULT_CONFIG["poll_interval"],
        )
        config["poll_interval"] = DEFAULT_CONFIG["poll_interval"]

    # log_max_bytes must be a positive integer
    log_bytes = config.get("log_max_bytes")
    if not isinstance(log_bytes, int) or log_bytes < _MIN_LOG_BYTES:
        logger.warning(
            "Invalid log_max_bytes %r — falling back to default %d.",
            log_bytes,
            DEFAULT_CONFIG["log_max_bytes"],
        )
        config["log_max_bytes"] = DEFAULT_CONFIG["log_max_bytes"]

    # log_backup_count must be a non-negative integer
    backup_count = config.get("log_backup_count")
    if not isinstance(backup_count, int) or backup_count < 0:
        logger.warning(
            "Invalid log_backup_count %r — falling back to default %d.",
            backup_count,
            DEFAULT_CONFIG["log_backup_count"],
        )
        config["log_backup_count"] = DEFAULT_CONFIG["log_backup_count"]

    # ai_endpoints must be a non-empty list of strings
    endpoints = config.get("ai_endpoints")
    if (
        not isinstance(endpoints, list)
        or not endpoints
        or not all(isinstance(e, str) and e.strip() for e in endpoints)
    ):
        logger.warning("Invalid ai_endpoints value — falling back to defaults.")
        config["ai_endpoints"] = DEFAULT_CONFIG["ai_endpoints"]

    # allowlist_patterns must be a list of dicts
    patterns = config.get("allowlist_patterns")
    if not isinstance(patterns, list) or not all(isinstance(p, dict) for p in patterns):
        logger.warning("Invalid allowlist_patterns value — falling back to defaults.")
        config["allowlist_patterns"] = DEFAULT_CONFIG["allowlist_patterns"]

    # claude_projects_dir must be a non-empty string
    projects_dir = config.get("claude_projects_dir")
    if not isinstance(projects_dir, str) or not projects_dir.strip():
        logger.warning(
            "Invalid claude_projects_dir %r — falling back to default.",
            projects_dir,
        )
        config["claude_projects_dir"] = DEFAULT_CONFIG["claude_projects_dir"]

    return config


def load_config() -> dict[str, Any]:
    """Load configuration, merging user overrides on top of defaults.

    Returns:
        Validated configuration dictionary. Falls back to defaults on any
        read or parse error.
    """
    config_path = get_config_path()
    if not config_path.exists():
        return DEFAULT_CONFIG.copy()

    try:
        with open(config_path) as f:
            user_config = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not read config file %s: %s — using defaults.", config_path, exc)
        return DEFAULT_CONFIG.copy()

    if not isinstance(user_config, dict):
        logger.warning(
            "Config file %s did not contain a JSON object — using defaults.",
            config_path,
        )
        return DEFAULT_CONFIG.copy()

    merged: dict[str, Any] = {**DEFAULT_CONFIG, **user_config}
    return _validate_config(merged)


def save_default_config() -> Path:
    """Write the default config file if it does not already exist.

    Returns:
        Path to the config file.
    """
    config_path = get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    if not config_path.exists():
        try:
            with open(config_path, "w") as f:
                json.dump(DEFAULT_CONFIG, f, indent=2)
        except OSError as exc:
            logger.warning("Could not write default config to %s: %s", config_path, exc)
    return config_path
