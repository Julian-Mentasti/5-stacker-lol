"""
Centralized configuration loader for 5-Stack Coordinator.

Loads public defaults, merges local `config.json` (gitignored), and applies
optional environment variable overrides so Docker/VPS users can configure
everything via env vars if preferred.
"""
from __future__ import annotations

import copy
import json
import os
from typing import Any, Dict, List, Optional

DEFAULT_CONFIG_PATH = "config.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "group_name": "5-Stack Squad",
    "dashboard_crest": "5S",
    "discord": {
        "coordination_channel": "5-stackers",
        "roster_role": "LoL Squad",
        "guild_id": "",
        "enable_privileged_intents": False,
        "bot_display_name": "5-Stack Coordinator",
        "command_prefix": "!",
    },
    "schedule": {
        "timezone": "America/New_York",
        "ranked_5s_enabled": True,
        "ranked_5s_days": [4, 5, 6],
        "ranked_5s_start_hour": 20,
        "ranked_5s_end_hour": 1,
    },
    "integrations": {
        "riot": {
            "region": "americas",
            "auto_tracking_interval_minutes": 2,
            "min_squad_size": 2,
        },
        "github_feedback": {
            "enabled": True,
            "repo": "",
        },
        "github_pages": {
            "enabled": False,
            "repo": "",
            "branch": "gh-pages",
            "live_payload_path": "data/live_payload.json",
        },
    },
    "dashboard": {
        "local_server_enabled": False,
        "local_server_port": 8080,
        "default_mode": "live",
    },
    "telemetry": {
        "enabled": False,
        "endpoint": "",
        "web_analytics_enabled": False,
        "heartbeat_interval_hours": 24,
    },
    "flavor": {
        "embed_title": "🎮 League of Legends 5-Stack Coordinator",
        "bench_label": "🪑 Bench / Substitutes",
        "squad_emoji": "⭐",
        "join_button": "✅ Join 5-Stack",
        "bench_button": "⏳ Sub / Bench",
        "decline_button": "❌ Can't Make It",
        "end_button": "🏁 End Session",
        "cancel_button": "🛑 Cancel Session",
        "feedback_button": "💡 Feedback",
        "lobby_ready_banner": "🚨 **LOBBY READY! 5-PLAYER QUORUM REACHED!**",
        "reminder_tagline": "Ready up your League clients!",
        "synergy_min_games": 3,
        "synergy_thread_titles": {
            "botlane": "🏹 Synergy — Botlane (ADC + Support)",
            "mid_jungle": "⚡ Synergy — Mid + Jungle (2v2 Core)",
            "top_jungle": "🛡️ Synergy — Top + Jungle (Topside)",
            "support_jungle": "✨ Synergy — Support + Jungle (Roam)",
        },
    },
}

_CONFIG_CACHE: Optional[Dict[str, Any]] = None


def get_default_config() -> Dict[str, Any]:
    """Return a deep copy of the default public configuration."""
    return copy.deepcopy(DEFAULT_CONFIG)


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge `override` onto a deep copy of `base`."""
    merged = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], val)
        else:
            merged[key] = copy.deepcopy(val)
    return merged


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on")


def _parse_int(value: str, fallback: int) -> int:
    try:
        return int(value.strip())
    except (ValueError, TypeError):
        return fallback


def _parse_days(value: str, fallback: List[int]) -> List[int]:
    days: List[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            day = int(part)
        except ValueError:
            continue
        if 0 <= day <= 6 and day not in days:
            days.append(day)
    return sorted(days) if days else list(fallback)


def _apply_env_overrides(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Apply optional environment variable overrides on top of `config.json`."""
    env = os.environ

    if env.get("GROUP_NAME"):
        cfg["group_name"] = env["GROUP_NAME"].strip()

    discord_cfg = cfg["discord"]
    if env.get("COORDINATION_CHANNEL"):
        discord_cfg["coordination_channel"] = env["COORDINATION_CHANNEL"].strip().lstrip("#")
    if env.get("ROSTER_ROLE"):
        discord_cfg["roster_role"] = env["ROSTER_ROLE"].strip().lstrip("@")
    if "DISCORD_GUILD_ID" in env and env["DISCORD_GUILD_ID"].strip():
        val = env["DISCORD_GUILD_ID"].strip()
        if val != "your_server_id_optional":
            discord_cfg["guild_id"] = val
    if env.get("ENABLE_PRIVILEGED_INTENTS"):
        discord_cfg["enable_privileged_intents"] = _parse_bool(env["ENABLE_PRIVILEGED_INTENTS"])

    sched_cfg = cfg["schedule"]
    if env.get("SERVER_TIMEZONE"):
        sched_cfg["timezone"] = env["SERVER_TIMEZONE"].strip()
    if env.get("RANKED_5S_ENABLED"):
        sched_cfg["ranked_5s_enabled"] = _parse_bool(env["RANKED_5S_ENABLED"])
    if env.get("RANKED_5S_DAYS"):
        sched_cfg["ranked_5s_days"] = _parse_days(env["RANKED_5S_DAYS"], sched_cfg["ranked_5s_days"])
    if env.get("RANKED_5S_START_HOUR"):
        sched_cfg["ranked_5s_start_hour"] = _parse_int(env["RANKED_5S_START_HOUR"], sched_cfg["ranked_5s_start_hour"])
    if env.get("RANKED_5S_END_HOUR"):
        sched_cfg["ranked_5s_end_hour"] = _parse_int(env["RANKED_5S_END_HOUR"], sched_cfg["ranked_5s_end_hour"])

    riot_cfg = cfg["integrations"]["riot"]
    if env.get("RIOT_REGION"):
        riot_cfg["region"] = env["RIOT_REGION"].strip().lower()
    if env.get("AUTO_TRACKING_INTERVAL_MINUTES"):
        riot_cfg["auto_tracking_interval_minutes"] = max(
            1, _parse_int(env["AUTO_TRACKING_INTERVAL_MINUTES"], riot_cfg["auto_tracking_interval_minutes"])
        )
    if env.get("MIN_SQUAD_SIZE"):
        riot_cfg["min_squad_size"] = max(
            1, min(5, _parse_int(env["MIN_SQUAD_SIZE"], riot_cfg["min_squad_size"]))
        )

    if "GITHUB_REPO" in env and env["GITHUB_REPO"].strip():
        repo_val = env["GITHUB_REPO"].strip()
        cfg["integrations"]["github_feedback"]["repo"] = repo_val
        cfg["integrations"]["github_pages"]["repo"] = repo_val

    dash_cfg = cfg["dashboard"]
    if env.get("DASHBOARD_LOCAL_SERVER"):
        dash_cfg["local_server_enabled"] = _parse_bool(env["DASHBOARD_LOCAL_SERVER"])
    if env.get("DASHBOARD_PORT"):
        dash_cfg["local_server_port"] = _parse_int(env["DASHBOARD_PORT"], dash_cfg["local_server_port"])

    tel_cfg = cfg["telemetry"]
    if env.get("TELEMETRY_ENABLED"):
        tel_cfg["enabled"] = _parse_bool(env["TELEMETRY_ENABLED"])
    if "TELEMETRY_ENDPOINT" in env and env["TELEMETRY_ENDPOINT"].strip():
        tel_cfg["endpoint"] = env["TELEMETRY_ENDPOINT"].strip().rstrip("/")
    if env.get("WEB_ANALYTICS_ENABLED"):
        tel_cfg["web_analytics_enabled"] = _parse_bool(env["WEB_ANALYTICS_ENABLED"])

    return cfg


def load_config(path: Optional[str] = None, apply_env: bool = True) -> Dict[str, Any]:
    """Load config from `path` (default `config.json`), merged onto defaults."""
    cfg_path = path or os.getenv("CONFIG_PATH", DEFAULT_CONFIG_PATH)
    cfg = get_default_config()
    if cfg_path and os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                user_data = json.load(f)
            if isinstance(user_data, dict):
                cfg = deep_merge(cfg, user_data)
        except Exception as exc:
            print(f"[Config] Warning: Could not load {cfg_path}: {exc}. Using defaults.")
    if apply_env:
        cfg = _apply_env_overrides(cfg)
    return cfg


def save_config(cfg: Dict[str, Any], path: Optional[str] = None) -> str:
    """Persist configuration dictionary (merged with defaults) to JSON."""
    cfg_path = path or os.getenv("CONFIG_PATH", DEFAULT_CONFIG_PATH)
    merged = deep_merge(DEFAULT_CONFIG, cfg)
    parent = os.path.dirname(os.path.abspath(cfg_path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)
        f.write("\n")
    global _CONFIG_CACHE
    if path is None:
        _CONFIG_CACHE = None
    return os.path.abspath(cfg_path)


def get_config() -> Dict[str, Any]:
    """Return the cached active configuration, loading it on first call."""
    global _CONFIG_CACHE
    if _CONFIG_CACHE is None:
        _CONFIG_CACHE = load_config()
    return _CONFIG_CACHE


def reload_config(path: Optional[str] = None) -> Dict[str, Any]:
    """Reload configuration from disk and update the module cache."""
    global _CONFIG_CACHE
    _CONFIG_CACHE = load_config(path=path)
    return _CONFIG_CACHE
