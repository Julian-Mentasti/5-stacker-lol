"""
Privacy-first local usage analytics & opt-in anonymous telemetry client.

Tracks strictly aggregate, PII-free usage counters locally in `data/usage_stats.json`
(slash command counts, error class counts, feature flags, and session/match totals).
Never sends data externally unless the user explicitly enables `telemetry.enabled`
and supplies a `telemetry.endpoint` (via `setup_wizard.py`, `config.json`, or env vars).
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import aiohttp

from config import get_default_config

DEFAULT_USAGE_PATH = "data/usage_stats.json"
APP_VERSION = "1.0.0"
SCHEMA_VERSION = 1


def bucket_roster_size(count: int) -> str:
    """Bucket roster size into coarse ranges for extra anonymity."""
    if count <= 0:
        return "0"
    if count <= 5:
        return "1-5"
    if count <= 10:
        return "6-10"
    if count <= 20:
        return "11-20"
    return "21+"


def _has_custom_flavor(cfg: Dict[str, Any]) -> bool:
    default_flavor = get_default_config().get("flavor", {})
    current_flavor = cfg.get("flavor", {})
    if not isinstance(current_flavor, dict):
        return False
    return current_flavor != default_flavor


class UsageTracker:
    """Tracks local aggregate usage counters and sends opt-in anonymous heartbeats."""

    def __init__(self, filepath: str = DEFAULT_USAGE_PATH):
        self.filepath = filepath
        self.data = self._load()

    def _default_state(self) -> Dict[str, Any]:
        return {
            "install_id": str(uuid.uuid4()),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "last_sent_at": None,
            "commands": {},
            "errors": {},
            "events": {},
        }

    def _load(self) -> Dict[str, Any]:
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    state = self._default_state()
                    for k in ("install_id", "created_at", "last_sent_at"):
                        if loaded.get(k):
                            state[k] = loaded[k]
                    for k in ("commands", "errors", "events"):
                        if isinstance(loaded.get(k), dict):
                            state[k] = {
                                str(ek): int(ev)
                                for ek, ev in loaded[k].items()
                                if isinstance(ev, (int, float)) and ev >= 0
                            }
                    return state
            except Exception:
                pass
        return self._default_state()

    def save(self) -> None:
        parent = os.path.dirname(os.path.abspath(self.filepath))
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, sort_keys=True)
                f.write("\n")
        except Exception as exc:
            print(f"[Telemetry] Warning: Could not save local usage stats: {exc}")

    def record_command(self, command_name: str) -> None:
        name = (command_name or "").strip().lower()[:64]
        if not name:
            return
        cmds = self.data.setdefault("commands", {})
        cmds[name] = int(cmds.get(name, 0)) + 1
        self.save()

    def record_error(self, error_type: str) -> None:
        """Record only the exception class name (never error messages or stack traces)."""
        etype = (error_type or "UnknownError").strip()[:64]
        errs = self.data.setdefault("errors", {})
        errs[etype] = int(errs.get(etype, 0)) + 1
        self.save()

    def record_event(self, event_name: str, count: int = 1) -> None:
        name = (event_name or "").strip().lower()[:64]
        if not name or count <= 0:
            return
        evts = self.data.setdefault("events", {})
        evts[name] = int(evts.get(name, 0)) + int(count)
        self.save()

    def build_anonymous_payload(
        self,
        stats_mgr: Optional[Any],
        cfg: Dict[str, Any],
        app_version: str = APP_VERSION,
        riot_configured: Optional[bool] = None,
        github_feedback_configured: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        Build a strictly anonymous heartbeat payload containing zero PII.
        Never includes Discord guild/channel/user IDs, names, Riot IDs, or PUUIDs.
        """
        sessions_total = 0
        matches_total = 0
        roster_count = 0

        if stats_mgr is not None and isinstance(getattr(stats_mgr, "data", None), dict):
            sdata = stats_mgr.data
            sessions_total = len(sdata.get("active_sessions", {}) or {})
            matches_total = len(sdata.get("match_history", []) or {})
            if hasattr(stats_mgr, "get_valid_squad_names"):
                roster_count = len(stats_mgr.get_valid_squad_names())
            else:
                roster_count = len(sdata.get("squad_roster", []) or sdata.get("lolers_roster", []) or [])

        integ = cfg.get("integrations", {})
        dash = cfg.get("dashboard", {})
        sched = cfg.get("schedule", {})
        gh_pages_cfg = integ.get("github_pages", {})
        gh_fb_cfg = integ.get("github_feedback", {})

        riot_on = bool(os.getenv("RIOT_API_KEY", "").strip()) if riot_configured is None else bool(riot_configured)
        fb_on = (
            bool(gh_fb_cfg.get("enabled") and gh_fb_cfg.get("repo"))
            if github_feedback_configured is None
            else bool(github_feedback_configured)
        )

        return {
            "type": "bot_heartbeat",
            "schema_version": SCHEMA_VERSION,
            "install_id": str(self.data["install_id"]),
            "app_version": app_version,
            "totals": {
                "sessions_total": int(sessions_total),
                "matches_total": int(matches_total),
                "roster_size_bucket": bucket_roster_size(roster_count),
            },
            "features": {
                "riot_api": riot_on,
                "github_pages": bool(gh_pages_cfg.get("enabled") and gh_pages_cfg.get("repo")),
                "github_feedback": fb_on,
                "local_dashboard_server": bool(dash.get("local_server_enabled", False)),
                "ranked_5s_enabled": bool(sched.get("ranked_5s_enabled", True)),
                "custom_flavor": _has_custom_flavor(cfg),
            },
            "commands": dict(self.data.get("commands", {})),
            "errors": dict(self.data.get("errors", {})),
            "events": dict(self.data.get("events", {})),
        }

    async def send_heartbeat(
        self,
        stats_mgr: Optional[Any],
        cfg: Dict[str, Any],
        app_version: str = APP_VERSION,
        riot_configured: Optional[bool] = None,
        github_feedback_configured: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        POST an anonymous usage heartbeat to the configured collector URL.
        No-op unless `telemetry.enabled` is True and `telemetry.endpoint` is set.
        Never raises exceptions so telemetry cannot disrupt bot operations.
        """
        tel_cfg = cfg.get("telemetry", {})
        if not tel_cfg.get("enabled", False):
            return {"sent": False, "skipped": True, "reason": "disabled"}

        endpoint = str(tel_cfg.get("endpoint") or "").strip().rstrip("/")
        if not endpoint:
            return {"sent": False, "skipped": True, "reason": "no_endpoint"}

        payload = self.build_anonymous_payload(
            stats_mgr=stats_mgr,
            cfg=cfg,
            app_version=app_version,
            riot_configured=riot_configured,
            github_feedback_configured=github_feedback_configured,
        )
        ingest_url = f"{endpoint}/ingest"

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(ingest_url, json=payload, timeout=10) as resp:
                    if resp.status in (200, 201, 202):
                        self.data["last_sent_at"] = datetime.now(timezone.utc).isoformat()
                        self.save()
                        return {"sent": True, "status": resp.status}
                    return {"sent": False, "skipped": False, "status": resp.status}
        except Exception as exc:
            print(f"[Telemetry] Heartbeat skipped (network error): {exc}")
            return {"sent": False, "skipped": False, "error": str(exc)}
