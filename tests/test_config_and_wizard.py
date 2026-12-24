from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime
from unittest.mock import patch

import pytz

import config as cfg_mod
from data_manager import StatsManager
from github_tickets import GitHubTicketClient
from schedule_checker import RankedSchedule
from setup_wizard import (
    build_discord_invite_url,
    build_public_config_state,
    create_wizard_server,
    read_env_file,
    save_wizard_submission,
)


class TestConfigAndWizard(unittest.TestCase):
    def test_config_defaults_round_trip_and_env_overrides(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            defaults = cfg_mod.get_default_config()
            self.assertEqual(defaults["group_name"], "5-Stack Squad")
            self.assertEqual(defaults["flavor"]["bench_label"], "🪑 Bench / Substitutes")
            self.assertEqual(defaults["flavor"]["squad_emoji"], "⭐")

            custom = {
                "group_name": "Night Owls",
                "discord": {"coordination_channel": "league-nights", "roster_role": "Owls"},
                "flavor": {"bench_label": "Warming the Bench"},
            }
            cfg_mod.save_config(custom, path=cfg_path)
            loaded = cfg_mod.load_config(path=cfg_path, apply_env=False)
            self.assertEqual(loaded["group_name"], "Night Owls")
            self.assertEqual(loaded["discord"]["coordination_channel"], "league-nights")
            self.assertEqual(loaded["discord"]["roster_role"], "Owls")
            self.assertEqual(loaded["flavor"]["bench_label"], "Warming the Bench")
            # Untouched nested defaults preserved
            self.assertEqual(loaded["flavor"]["squad_emoji"], "⭐")

            with patch.dict(
                os.environ,
                {
                    "COORDINATION_CHANNEL": "#env-channel",
                    "ROSTER_ROLE": "@EnvRole",
                    "RANKED_5S_ENABLED": "false",
                    "RANKED_5S_DAYS": "5,6",
                    "DASHBOARD_LOCAL_SERVER": "true",
                    "DASHBOARD_PORT": "9090",
                },
                clear=False,
            ):
                overridden = cfg_mod.load_config(path=cfg_path, apply_env=True)
                self.assertEqual(overridden["discord"]["coordination_channel"], "env-channel")
                self.assertEqual(overridden["discord"]["roster_role"], "EnvRole")
                self.assertFalse(overridden["schedule"]["ranked_5s_enabled"])
                self.assertEqual(overridden["schedule"]["ranked_5s_days"], [5, 6])
                self.assertTrue(overridden["dashboard"]["local_server_enabled"])
                self.assertEqual(overridden["dashboard"]["local_server_port"], 9090)

    def test_data_manager_migrates_legacy_lolers_roster(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            stats_path = os.path.join(tmpdir, "league_stats.json")
            legacy = {
                "group_name": "Old Squad",
                "members": [],
                "lolers_roster": ["Alice", "Bob"],
                "active_sessions": {},
                "match_history": [],
            }
            with open(stats_path, "w", encoding="utf-8") as f:
                json.dump(legacy, f)

            mgr = StatsManager(filepath=stats_path)
            self.assertEqual(mgr.data["squad_roster"], ["Alice", "Bob"])
            self.assertEqual(mgr.get_valid_squad_names(), {"alice", "bob"})
            self.assertEqual(mgr.get_valid_lolers_names(), {"alice", "bob"})

            mgr.set_squad_roster(["Alice", "Charlie"])
            self.assertEqual(mgr.data["squad_roster"], ["Alice", "Charlie"])
            self.assertIn("charlie", mgr.get_valid_squad_names())

    def test_schedule_checker_custom_days_and_disabled_mode(self):
        tz = pytz.timezone("America/New_York")
        # Tuesday (weekday=1) at 21:00
        tue_night = tz.localize(datetime(2026, 12, 22, 21, 0))

        sched_custom = RankedSchedule(
            timezone_str="America/New_York",
            start_hour=20,
            end_hour=23,
            active_days=[1, 3],
            ranked_5s_enabled=True,
        )
        res_open = sched_custom.evaluate_time(tue_night)
        self.assertTrue(res_open["is_ranked_5s"])
        self.assertEqual(res_open["status"], "OPEN")
        self.assertIn("Tue, Thu 8PM–11PM", sched_custom.format_schedule_summary())

        sched_disabled = RankedSchedule(
            timezone_str="America/New_York",
            ranked_5s_enabled=False,
        )
        res_off = sched_disabled.evaluate_time(tue_night)
        self.assertFalse(res_off["is_ranked_5s"])
        self.assertEqual(res_off["status"], "FLEX_ONLY")
        self.assertIn("24/7", sched_disabled.format_schedule_summary())

    def test_github_tickets_unconfigured_is_disabled(self):
        with patch.dict(os.environ, {"GITHUB_REPO": "", "GITHUB_TOKEN": ""}, clear=False):
            client = GitHubTicketClient(repo="", token="", enabled=True)
            self.assertFalse(client.is_configured())

    def test_bot_uses_configured_flavor_and_hides_unconfigured_feedback(self):
        import bot as bot_mod

        with patch.object(bot_mod.github_client, "is_configured", return_value=False):
            view = bot_mod.SessionRSVPView("SESS123")
            self.assertIsNone(view.feedback_btn)
            self.assertEqual(view.join_btn.label, bot_mod.FLAVOR["join_button"])

        with patch.dict(bot_mod.FLAVOR, {"bench_label": "Custom Bench", "squad_emoji": "🔥"}):
            with patch.object(bot_mod, "SQUAD_PREFIX", "🔥 "):
                sess = {
                    "session_id": "S1",
                    "status": "POLLING",
                    "creator": "Alice",
                    "mode": "Ranked Flex",
                    "is_ranked_5s": False,
                    "scheduled_time": "Friday 9pm",
                    "confirmed_players": [],
                    "bench_substitutes": [{"name": "Bob", "role_pref": "Support"}],
                    "declined": [],
                }
                embed = bot_mod.build_session_embed(sess)
                field_names = [f.name for f in embed.fields]
                self.assertIn("Custom Bench (1)", field_names)

                recap = bot_mod.build_match_recap_embed({
                    "match_id": "NA1_1",
                    "mode": "Ranked Flex",
                    "result": "WIN",
                    "date": "2026-12-24",
                    "duration_min": 30,
                    "lineup": {
                        "Bot": {
                            "player": "Alice",
                            "is_squad": True,
                            "champion": "Jinx",
                            "kills": 5,
                            "deaths": 2,
                            "assists": 8,
                            "damage": 20000,
                            "cs": 220,
                            "vision": 20,
                        }
                    },
                })
                lineup_field = next(f for f in recap.fields if f.name == "Squad Lineup")
                self.assertIn("🔥 ", lineup_field.value)

    def test_setup_wizard_preserves_secrets_and_serves_http(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            env_path = os.path.join(tmpdir, ".env")

            # Initial save with Discord token
            res1 = save_wizard_submission(
                {
                    "config": {
                        "group_name": "Alpha Stack",
                        "discord": {"coordination_channel": "#alpha-stack", "roster_role": "@Alphas"},
                    },
                    "secrets": {"discord_token": "SECRET_TOKEN_1"},
                },
                config_path=cfg_path,
                env_path=env_path,
            )
            self.assertTrue(res1["ok"])
            self.assertEqual(read_env_file(env_path)["DISCORD_BOT_TOKEN"], "SECRET_TOKEN_1")

            # Second save with blank token must preserve existing secret
            res2 = save_wizard_submission(
                {
                    "config": {"group_name": "Alpha Stack v2"},
                    "secrets": {"discord_token": ""},
                },
                config_path=cfg_path,
                env_path=env_path,
            )
            self.assertTrue(res2["ok"])
            self.assertEqual(read_env_file(env_path)["DISCORD_BOT_TOKEN"], "SECRET_TOKEN_1")
            state = build_public_config_state(config_path=cfg_path, env_path=env_path)
            self.assertTrue(state["secrets"]["has_discord_token"])
            self.assertEqual(state["config"]["group_name"], "Alpha Stack v2")

            # Invite URL helper
            url = build_discord_invite_url("123456789012345678")
            self.assertIn("client_id=123456789012345678", url)
            self.assertIn("permissions=397284550720", url)
            self.assertEqual(build_discord_invite_url("not-a-number"), "")

            # Live HTTP smoke test on ephemeral port
            server = create_wizard_server(host="127.0.0.1", port=0, config_path=cfg_path, env_path=env_path)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    html = resp.read().decode("utf-8")
                    self.assertIn("5-Stack Coordinator — Setup Wizard", html)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/config", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(data["config"]["group_name"], "Alpha Stack v2")
                    self.assertTrue(data["secrets"]["has_discord_token"])
                    # Ensure raw secret is never leaked in /api/config
                    self.assertNotIn("SECRET_TOKEN_1", json.dumps(data))
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
