from __future__ import annotations

import os
import tempfile
import unittest

from data_manager import StatsManager
from riot_api import RiotAPIClient


class TestRiotImpactMetrics(unittest.TestCase):
    def setUp(self):
        self.temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".json")
        self.temp_file.close()
        self.stats_mgr = StatsManager(filepath=self.temp_file.name)
        self.client = RiotAPIClient(api_key="RGAPI-test-key", region="americas")
        self.stats_mgr.link_riot_account("1", "Alpha", "puuid-alpha", "Alpha#NA1")
        self.stats_mgr.link_riot_account("2", "Bravo", "puuid-bravo", "Bravo#NA1")
        self.linked = self.stats_mgr.get_linked_puuids()

    def tearDown(self):
        if os.path.exists(self.temp_file.name):
            os.remove(self.temp_file.name)

    def test_extracts_opponent_diffs_team_objectives_and_causal_timeline(self):
        match_data = {
            "metadata": {"matchId": "NA1_CAUSAL_1"},
            "info": {
                "queueId": 440,
                "gameMode": "CLASSIC",
                "gameDuration": 1800,
                "gameEndTimestamp": 1700000000000,
                "teams": [
                    {
                        "teamId": 100,
                        "objectives": {
                            "dragon": {"kills": 3},
                            "baron": {"kills": 1},
                            "riftHerald": {"kills": 1},
                            "tower": {"kills": 8},
                        },
                    },
                    {"teamId": 200, "objectives": {"dragon": {"kills": 1}, "baron": {"kills": 0}, "tower": {"kills": 2}}},
                ],
                "participants": [
                    {
                        "participantId": 1,
                        "puuid": "puuid-alpha",
                        "teamId": 100,
                        "teamPosition": "TOP",
                        "championName": "Ornn",
                        "kills": 3,
                        "deaths": 4,
                        "assists": 14,
                        "win": True,
                        "goldEarned": 11500,
                        "totalTimeSpentDead": 95,
                        "firstTowerAssist": True,
                        "totalDamageDealtToChampions": 18500,
                        "totalDamageTaken": 34000,
                        "damageSelfMitigated": 42000,
                        "damageDealtToTurrets": 4200,
                        "damageDealtToObjectives": 8500,
                        "turretTakedowns": 3,
                        "totalMinionsKilled": 190,
                        "neutralMinionsKilled": 5,
                        "visionScore": 26,
                        "challenges": {
                            "controlWardTimeCoverageInRiverOrEnemyHalf": 0.32,
                            "visionScoreAdvantageLaneOpponent": 0.44,
                            "killsOnOtherLanesEarlyJungleAsLaner": 2,
                        },
                    },
                    {
                        "participantId": 2,
                        "puuid": "puuid-bravo",
                        "teamId": 100,
                        "teamPosition": "BOTTOM",
                        "championName": "Jinx",
                        "kills": 10,
                        "deaths": 2,
                        "assists": 8,
                        "win": True,
                        "goldEarned": 14200,
                        "totalTimeSpentDead": 55,
                        "totalDamageDealtToChampions": 32000,
                        "totalDamageTaken": 14000,
                        "damageSelfMitigated": 8000,
                        "damageDealtToTurrets": 9000,
                        "damageDealtToObjectives": 14000,
                        "turretTakedowns": 5,
                        "totalMinionsKilled": 240,
                        "neutralMinionsKilled": 10,
                        "visionScore": 25,
                    },
                    {
                        "participantId": 6,
                        "puuid": "enemy-top",
                        "teamId": 200,
                        "teamPosition": "TOP",
                        "championName": "Sion",
                        "kills": 2,
                        "deaths": 6,
                        "assists": 4,
                        "win": False,
                        "goldEarned": 9600,
                        "totalDamageDealtToChampions": 14000,
                        "visionScore": 18,
                    },
                ],
            },
        }
        timeline_data = {
            "info": {
                "frames": [
                    {
                        "timestamp": 600_000,
                        "participantFrames": {
                            "1": {"totalGold": 3600, "xp": 4800, "level": 8, "minionsKilled": 75, "jungleMinionsKilled": 0},
                            "6": {"totalGold": 3000, "xp": 4100, "level": 7, "minionsKilled": 62, "jungleMinionsKilled": 0},
                        },
                        "events": [],
                    },
                    {
                        "timestamp": 900_000,
                        "participantFrames": {
                            "1": {"totalGold": 5900, "xp": 7900, "level": 11, "minionsKilled": 122, "jungleMinionsKilled": 0},
                            "6": {"totalGold": 4700, "xp": 6700, "level": 10, "minionsKilled": 98, "jungleMinionsKilled": 0},
                        },
                        "events": [
                            # Ornn engages, dies at 15:20, team gets 2 kills and secures ally Baron at 15:40
                            {"type": "CHAMPION_KILL", "timestamp": 920_000, "victimId": 1, "killerId": 6, "assistingParticipantIds": []},
                            {"type": "CHAMPION_KILL", "timestamp": 923_000, "victimId": 6, "killerId": 2, "assistingParticipantIds": [1]},
                            {"type": "CHAMPION_KILL", "timestamp": 926_000, "victimId": 7, "killerId": 2, "assistingParticipantIds": [1]},
                            {"type": "ELITE_MONSTER_KILL", "timestamp": 940_000, "killerTeamId": 100, "killerId": 2},
                            # Later at 24:00, enemy takes Dragon 20s after Ornn dies solo
                            {"type": "CHAMPION_KILL", "timestamp": 1_440_000, "victimId": 1, "killerId": 6, "shutdownBounty": 600},
                            {"type": "ELITE_MONSTER_KILL", "timestamp": 1_460_000, "killerTeamId": 200, "killerId": 6},
                        ],
                    },
                ]
            }
        }

        rec = self.client.parse_squad_match(match_data, self.linked, min_squad_size=2, timeline_data=timeline_data)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["team_objectives"]["dragons"], 3)
        self.assertEqual(rec["total_match_kills"], 15)

        top_entry = rec["lineup"]["Top"]
        self.assertTrue(top_entry["has_riot_objective_fields"])
        self.assertTrue(top_entry["first_tower_contrib"])
        self.assertEqual(top_entry["time_spent_dead"], 95)
        self.assertEqual(top_entry["opp_gold_diff"], 1900)
        self.assertEqual(top_entry["opp_damage_diff"], 4500)
        self.assertEqual(top_entry["opp_vision_diff"], 8)
        self.assertEqual(top_entry["river_pink_coverage"], 0.32)
        self.assertEqual(top_entry["roam_kills_early"], 2)

        tl = top_entry["timeline"]
        self.assertEqual(tl["xp_diff_15"], 1200)
        self.assertEqual(tl["level_diff_15"], 1)
        # Only the enemy-secured Dragon counts as pre_objective_deaths (NOT the ally Baron!)
        self.assertEqual(tl["pre_objective_deaths"], 1)
        self.assertEqual(tl["trade_deaths"], 1)
        self.assertEqual(tl["objective_converting_takedowns"], 2)
        self.assertEqual(tl["shutdown_gold_given"], 600)

    def test_null_team_position_does_not_crash_parse_squad_match(self):
        match_data = {
            "metadata": {"matchId": "NA1_NULL_POS"},
            "info": {
                "queueId": 440,
                "gameMode": "CLASSIC",
                "gameDuration": 1800,
                "gameEndTimestamp": 1700000000000,
                "participants": [
                    {"puuid": "puuid-alpha", "teamId": 100, "teamPosition": None, "championName": "Jinx", "kills": 5, "deaths": 2, "assists": 4, "win": True},
                    {"puuid": "puuid-bravo", "teamId": 100, "teamPosition": None, "championName": "Lulu", "kills": 1, "deaths": 1, "assists": 10, "win": True},
                ],
            },
        }
        rec = self.client.parse_squad_match(match_data, self.linked, min_squad_size=2)
        self.assertIsNotNone(rec)
        self.assertEqual(set(rec["lineup"].keys()), {"Flex", "Flex_2"})

    def test_jungler_early_roam_takedowns_counts_lane_ganks_only(self):
        match_data = {
            "metadata": {"matchId": "NA1_JNG_GANKS"},
            "info": {
                "queueId": 440,
                "gameMode": "CLASSIC",
                "gameDuration": 1800,
                "gameEndTimestamp": 1700000000000,
                "participants": [
                    {"participantId": 1, "puuid": "puuid-alpha", "teamId": 100, "teamPosition": "JUNGLE", "championName": "Vi", "kills": 2, "deaths": 0, "assists": 1, "win": True},
                    {"participantId": 2, "puuid": "puuid-bravo", "teamId": 100, "teamPosition": "TOP", "championName": "Ornn", "kills": 1, "deaths": 0, "assists": 1, "win": True},
                ],
            },
        }
        timeline_data = {
            "info": {
                "frames": [
                    {
                        "timestamp": 420_000,
                        "participantFrames": {},
                        "events": [
                            # Top-lane gank (< 14m, inside TOP lane corridor) -> counts!
                            {"type": "CHAMPION_KILL", "timestamp": 300_000, "killerId": 1, "victimId": 6, "assistingParticipantIds": [2], "position": {"x": 2000, "y": 12500}},
                            # Jungle skirmish (< 14m, inside jungle outside all lanes) -> does NOT count!
                            {"type": "CHAMPION_KILL", "timestamp": 400_000, "killerId": 1, "victimId": 7, "assistingParticipantIds": [], "position": {"x": 5600, "y": 9500}},
                            # Missing coordinates -> does NOT count!
                            {"type": "CHAMPION_KILL", "timestamp": 410_000, "killerId": 1, "victimId": 8, "assistingParticipantIds": []},
                        ],
                    }
                ]
            }
        }
        rec = self.client.parse_squad_match(match_data, self.linked, min_squad_size=2, timeline_data=timeline_data)
        self.assertEqual(rec["lineup"]["Jungle"]["timeline"]["early_roam_takedowns"], 1)


if __name__ == "__main__":
    unittest.main()
