from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import bot as bot_mod
from rating_engine import score_player_in_match


class TestImpactRatingEngine(unittest.TestCase):
    def test_zero_objectives_in_riot_match_is_scored_not_exempted(self):
        """A real Riot match with 0 turret/objective contribution must not drop the objective pillar."""
        match_ctx = {
            "result": "WIN",
            "duration_min": 30.0,
            "team_objectives": {"dragons": 3, "barons": 1, "heralds": 1, "towers": 8},
        }
        base_stats = {
            "champion": "Orianna",
            "kills": 5,
            "deaths": 2,
            "assists": 7,
            "damage": 24000,
            "cs": 230,
            "vision": 26,
            "gold_earned": 12500,
            "kill_participation": 0.55,
            "has_riot_objective_fields": True,
        }
        zero_obj_player = {
            **base_stats,
            "turret_damage": 0,
            "objective_damage": 0,
            "turret_takedowns": 0,
            "dragon_takedowns": 0,
            "baron_takedowns": 0,
        }
        active_obj_player = {
            **base_stats,
            "turret_damage": 4800,
            "objective_damage": 9000,
            "turret_takedowns": 3,
            "dragon_takedowns": 2,
            "baron_takedowns": 1,
        }

        zero_res = score_player_in_match("Mid", zero_obj_player, match_ctx)
        active_res = score_player_in_match("Mid", active_obj_player, match_ctx)

        self.assertIn("objective", zero_res["pillars"])
        self.assertEqual(zero_res["pillars"]["objective"], 0.0)
        self.assertGreater(active_res["pillars"]["objective"], 65.0)
        self.assertGreater(active_res["rating"], zero_res["rating"] + 5.0)

    def test_high_impact_playmaker_outscores_passive_cs_farmer(self):
        """An active roamer/objective-converter with normal CS should beat a passive AFK CS farmer."""
        match_ctx = {
            "result": "WIN",
            "duration_min": 30.0,
            "total_match_kills": 42,
            "team_objectives": {"dragons": 3, "barons": 1, "heralds": 1, "towers": 7},
            "lineup": {
                "Top": {"kills": 5, "damage": 22000, "gold_earned": 12000, "damage_taken": 28000},
                "Jungle": {"kills": 6, "damage": 18000, "gold_earned": 11500, "damage_taken": 26000},
                "Mid": {"kills": 5, "damage": 24000, "gold_earned": 12500, "damage_taken": 16000},
                "Bot": {"kills": 8, "damage": 28000, "gold_earned": 13500, "damage_taken": 14000},
                "Support": {"kills": 1, "damage": 7000, "gold_earned": 8500, "damage_taken": 15000},
            },
        }

        passive_cs_farmer = {
            "champion": "Orianna",
            "kills": 3,
            "deaths": 1,
            "assists": 3,
            "damage": 19000,
            "cs": 275,
            "vision": 18,
            "gold_earned": 14200,
            "turret_damage": 600,
            "objective_damage": 500,
            "turret_takedowns": 0,
            "dragon_takedowns": 0,
            "baron_takedowns": 0,
            "has_riot_objective_fields": True,
            "kill_participation": 0.24,
            "opp_gold_diff": -200,
            "opp_damage_diff": -3500,
            "timeline": {
                "gold_diff_15": -150,
                "xp_diff_15": -100,
                "trade_deaths": 0,
                "objective_converting_takedowns": 0,
                "early_roam_takedowns": 0,
                "pre_objective_deaths": 1,
            },
        }

        impact_playmaker = {
            "champion": "Orianna",
            "kills": 5,
            "deaths": 3,
            "assists": 11,
            "damage": 24500,
            "cs": 186,
            "vision": 30,
            "gold_earned": 11800,
            "turret_damage": 5200,
            "objective_damage": 9800,
            "turret_takedowns": 4,
            "dragon_takedowns": 3,
            "baron_takedowns": 1,
            "first_tower_contrib": True,
            "has_riot_objective_fields": True,
            "kill_participation": 0.64,
            "roam_kills_early": 2,
            "river_pink_coverage": 0.35,
            "vision_adv_lane_opp": 0.4,
            "opp_gold_diff": 1100,
            "opp_damage_diff": 6500,
            "timeline": {
                "gold_diff_15": 1100,
                "xp_diff_15": 950,
                "trade_deaths": 2,
                "objective_converting_takedowns": 4,
                "early_roam_takedowns": 2,
                "deficit_takedowns": 1,
                "pre_objective_deaths": 0,
            },
        }

        farmer_res = score_player_in_match("Mid", passive_cs_farmer, match_ctx)
        impact_res = score_player_in_match("Mid", impact_playmaker, match_ctx)

        self.assertGreater(impact_res["rating"], farmer_res["rating"] + 12.0)

    def test_trade_deaths_are_protected_while_enemy_objective_throws_are_penalized(self):
        match_ctx = {"result": "WIN", "duration_min": 30.0}
        base_tank = {
            "champion": "Ornn",
            "kills": 2,
            "deaths": 6,
            "assists": 14,
            "damage": 17000,
            "cs": 185,
            "vision": 26,
            "damage_taken": 36000,
            "damage_mitigated": 44000,
        }
        engage_tank = {
            **base_tank,
            "timeline": {
                "trade_deaths": 4,
                "pre_objective_deaths": 0,
                "objective_converting_takedowns": 3,
            },
        }
        throw_tank = {
            **base_tank,
            "timeline": {
                "trade_deaths": 0,
                "pre_objective_deaths": 2,
                "objective_converting_takedowns": 0,
            },
        }
        res_engage = score_player_in_match("Top", engage_tank, match_ctx)
        res_throw = score_player_in_match("Top", throw_tank, match_ctx)

        self.assertGreater(res_engage["rating"], res_throw["rating"] + 8.0)
        self.assertEqual(res_engage["coaching"]["throw_penalty"], 0.0)
        self.assertGreater(res_throw["coaching"]["throw_penalty"], 0.0)

    def test_gold_efficiency_and_opponent_diff_reward_high_conversion_carries(self):
        match_ctx = {"result": "WIN", "duration_min": 30.0}
        low_econ_carry = {
            "champion": "Jinx",
            "kills": 8,
            "deaths": 2,
            "assists": 9,
            "damage": 26000,
            "cs": 215,
            "vision": 22,
            "gold_earned": 10500,
            "opp_gold_diff": 1200,
            "opp_damage_diff": 7500,
        }
        gold_vacuum = {
            "champion": "Jinx",
            "kills": 8,
            "deaths": 2,
            "assists": 9,
            "damage": 26000,
            "cs": 215,
            "vision": 22,
            "gold_earned": 16500,
            "opp_gold_diff": -1200,
            "opp_damage_diff": -5500,
        }
        res_eff = score_player_in_match("Bot", low_econ_carry, match_ctx)
        res_vac = score_player_in_match("Bot", gold_vacuum, match_ctx)
        self.assertGreater(res_eff["pillars"]["damage"], res_vac["pillars"]["damage"] + 8.0)
        self.assertGreater(res_eff["rating"], res_vac["rating"])

    def test_non_summoners_rift_zero_objectives_omits_objective_pillar(self):
        """ARAM / non-SR games with all-zero Riot objective fields should omit the objective pillar."""
        aram_ctx = {
            "result": "WIN",
            "duration_min": 18.0,
            "is_summoners_rift": False,
        }
        aram_player = {
            "champion": "Jinx",
            "kills": 12,
            "deaths": 4,
            "assists": 15,
            "damage": 28000,
            "cs": 70,
            "vision": 0,
            "turret_damage": 0,
            "objective_damage": 0,
            "turret_takedowns": 0,
            "has_riot_objective_fields": True,
        }
        res = score_player_in_match("Flex", aram_player, aram_ctx)
        self.assertNotIn("objective", res["pillars"])

    def test_bot_close_runs_orig_close_even_if_riot_client_close_raises(self):
        mock_riot = MagicMock()
        mock_riot.close = AsyncMock(side_effect=RuntimeError("session close boom"))
        mock_orig_close = AsyncMock()
        with patch.object(bot_mod, "riot_client", mock_riot), patch.object(bot_mod, "_orig_bot_close", mock_orig_close):
            with self.assertRaises(RuntimeError):
                asyncio.run(bot_mod._close_with_cleanup())
        mock_orig_close.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
