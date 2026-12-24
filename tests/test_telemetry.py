from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import config as cfg_mod
from data_manager import StatsManager
from export_dashboard import build_dashboard_payload
from setup_wizard import save_wizard_submission
from telemetry import UsageTracker, bucket_roster_size


class TestTelemetry(unittest.TestCase):
    def test_bucket_roster_size(self):
        self.assertEqual(bucket_roster_size(0), "0")
        self.assertEqual(bucket_roster_size(5), "1-5")
        self.assertEqual(bucket_roster_size(8), "6-10")
        self.assertEqual(bucket_roster_size(15), "11-20")
        self.assertEqual(bucket_roster_size(25), "21+")

    def test_local_counters_persistence_and_pii_free_payload(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            usage_path = os.path.join(tmpdir, "usage_stats.json")
            stats_path = os.path.join(tmpdir, "league_stats.json")

            mgr = StatsManager(filepath=stats_path)
            mgr.set_squad_roster(["SecretPlayerName", "AnotherFriend"])
            mgr.create_session(
                session_id="S1",
                scheduled_time="Friday 9pm",
                mode="Ranked Flex",
                is_ranked_5s=False,
                creator="SecretPlayerName",
                creator_id="999888777666",
            )

            tracker = UsageTracker(filepath=usage_path)
            install_id = tracker.data["install_id"]
            tracker.record_command("session")
            tracker.record_command("session")
            tracker.record_command("synergy")
            tracker.record_error("Forbidden")
            tracker.record_event("sessions_created", 1)

            # Reload from disk and verify persistence
            reloaded = UsageTracker(filepath=usage_path)
            self.assertEqual(reloaded.data["install_id"], install_id)
            self.assertEqual(reloaded.data["commands"]["session"], 2)
            self.assertEqual(reloaded.data["commands"]["synergy"], 1)
            self.assertEqual(reloaded.data["errors"]["Forbidden"], 1)

            cfg = cfg_mod.get_default_config()
            cfg["discord"]["guild_id"] = "123456789012345678"
            cfg["discord"]["coordination_channel"] = "super-secret-channel"
            cfg["discord"]["roster_role"] = "PrivateRole"

            payload = reloaded.build_anonymous_payload(
                stats_mgr=mgr,
                cfg=cfg,
                riot_configured=True,
                github_feedback_configured=False,
            )
            self.assertEqual(payload["type"], "bot_heartbeat")
            self.assertEqual(payload["totals"]["sessions_total"], 1)
            self.assertEqual(payload["totals"]["roster_size_bucket"], "1-5")
            self.assertTrue(payload["features"]["riot_api"])
            self.assertFalse(payload["features"]["github_feedback"])

            serialized = json.dumps(payload)
            for forbidden in (
                "SecretPlayerName",
                "AnotherFriend",
                "999888777666",
                "123456789012345678",
                "super-secret-channel",
                "PrivateRole",
            ):
                self.assertNotIn(forbidden, serialized)

    def test_send_heartbeat_skips_when_disabled_and_posts_when_enabled(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            usage_path = os.path.join(tmpdir, "usage_stats.json")
            tracker = UsageTracker(filepath=usage_path)

            cfg_off = cfg_mod.get_default_config()
            res_off = asyncio.run(tracker.send_heartbeat(None, cfg_off))
            self.assertFalse(res_off["sent"])
            self.assertTrue(res_off["skipped"])

            cfg_on = cfg_mod.get_default_config()
            cfg_on["telemetry"]["enabled"] = True
            cfg_on["telemetry"]["endpoint"] = "https://telemetry.example.workers.dev"

            mock_resp = MagicMock()
            mock_resp.status = 202
            mock_post_ctx = AsyncMock()
            mock_post_ctx.__aenter__.return_value = mock_resp
            mock_post_ctx.__aexit__.return_value = None

            mock_session = MagicMock()
            mock_session.post.return_value = mock_post_ctx
            mock_session_ctx = AsyncMock()
            mock_session_ctx.__aenter__.return_value = mock_session
            mock_session_ctx.__aexit__.return_value = None

            with patch("telemetry.aiohttp.ClientSession", return_value=mock_session_ctx):
                res_on = asyncio.run(tracker.send_heartbeat(None, cfg_on))

            self.assertTrue(res_on["sent"])
            self.assertEqual(res_on["status"], 202)
            self.assertIsNotNone(tracker.data["last_sent_at"])
            mock_session.post.assert_called_once()
            called_url = mock_session.post.call_args.args[0]
            self.assertEqual(called_url, "https://telemetry.example.workers.dev/ingest")

    def test_dashboard_exposes_telemetry_endpoint_only_when_opted_in(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            stats_path = os.path.join(tmpdir, "league_stats.json")
            mgr = StatsManager(filepath=stats_path)

            cfg_off = cfg_mod.get_default_config()
            cfg_off["telemetry"]["endpoint"] = "https://telemetry.example.workers.dev"
            with patch("export_dashboard.get_config", return_value=cfg_off):
                p_off = build_dashboard_payload(stats_mgr=mgr)
            self.assertEqual(p_off["branding"]["telemetry_endpoint"], "")

            cfg_on = cfg_mod.get_default_config()
            cfg_on["telemetry"]["enabled"] = True
            cfg_on["telemetry"]["web_analytics_enabled"] = True
            cfg_on["telemetry"]["endpoint"] = "https://telemetry.example.workers.dev/"
            with patch("export_dashboard.get_config", return_value=cfg_on):
                p_on = build_dashboard_payload(stats_mgr=mgr)
            self.assertEqual(p_on["branding"]["telemetry_endpoint"], "https://telemetry.example.workers.dev")

    def test_config_env_overrides_and_wizard_save(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            env_path = os.path.join(tmpdir, ".env")
            res = save_wizard_submission(
                {
                    "config": {
                        "telemetry": {
                            "enabled": True,
                            "web_analytics_enabled": True,
                            "endpoint": "https://worker.example.dev/",
                        }
                    }
                },
                config_path=cfg_path,
                env_path=env_path,
            )
            self.assertTrue(res["ok"])
            tel = res["state"]["config"]["telemetry"]
            self.assertTrue(tel["enabled"])
            self.assertTrue(tel["web_analytics_enabled"])
            self.assertEqual(tel["endpoint"], "https://worker.example.dev")

            with patch.dict(os.environ, {"TELEMETRY_ENABLED": "false", "WEB_ANALYTICS_ENABLED": "false"}):
                loaded = cfg_mod.load_config(path=cfg_path, apply_env=True)
                self.assertFalse(loaded["telemetry"]["enabled"])
                self.assertFalse(loaded["telemetry"]["web_analytics_enabled"])


if __name__ == "__main__":
    unittest.main()
