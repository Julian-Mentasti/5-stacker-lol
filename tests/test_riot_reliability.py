from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import bot as bot_mod
from data_manager import StatsManager
from riot_api import RiotAPIClient, is_summoners_rift_queue


class TestRiotReliabilityAndPoller(unittest.TestCase):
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

    def test_aram_empty_positions_do_not_overwrite_teammates(self):
        self.assertFalse(is_summoners_rift_queue(900))
        self.assertTrue(is_summoners_rift_queue(440))

        aram_match = {
            "metadata": {"matchId": "NA1_ARAM_1"},
            "info": {
                "queueId": 900,
                "gameMode": "ARAM",
                "gameDuration": 1200,
                "gameEndTimestamp": 1700000000000,
                "participants": [
                    {"puuid": "puuid-alpha", "teamId": 100, "teamPosition": "", "championName": "Jinx", "kills": 10, "deaths": 4, "assists": 12, "win": True, "totalDamageDealtToChampions": 24000},
                    {"puuid": "puuid-bravo", "teamId": 100, "teamPosition": "", "championName": "Lulu", "kills": 2, "deaths": 3, "assists": 22, "win": True, "totalDamageDealtToChampions": 8000},
                    {"puuid": "rand-3", "teamId": 100, "teamPosition": "", "championName": "Lux", "kills": 7, "deaths": 5, "assists": 15, "win": True, "riotIdGameName": "Rand3", "riotIdTagline": "NA1"},
                ],
            },
        }
        rec = self.client.parse_squad_match(aram_match, self.linked, min_squad_size=2)
        self.assertIsNotNone(rec)
        self.assertFalse(rec["is_summoners_rift"])
        self.assertEqual(len(rec["lineup"]), 3)
        self.assertEqual(set(rec["lineup"].keys()), {"Flex", "Flex_2", "Flex_3"})

    def test_rate_limit_429_is_bounded_and_handles_invalid_retry_after(self):
        call_count = 0

        class Mock429Resp:
            status = 429
            headers = {"Retry-After": "not-a-number"}

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

        class MockSession:
            closed = False

            def get(self, url):
                nonlocal call_count
                call_count += 1
                return Mock429Resp()

        self.client._session = MockSession()
        with patch("riot_api.asyncio.sleep", new=AsyncMock()) as mock_sleep:
            res = asyncio.run(self.client.get_match_details("NA1_RATE_LIMITED"))
        self.assertIsNone(res)
        self.assertEqual(call_count, 4)
        self.assertEqual(mock_sleep.await_count, 3)

    def test_poller_caches_non_squad_matches_across_cycles(self):
        orig_mgr = bot_mod.stats_mgr
        orig_client = bot_mod.riot_client
        bot_mod._checked_non_squad_matches.clear()
        bot_mod.stats_mgr = self.stats_mgr

        mock_client = MagicMock()
        mock_client.is_configured.return_value = True
        mock_client.get_recent_match_ids = AsyncMock(return_value=["NA1_SOLO_999"])
        mock_client.get_match_details = AsyncMock(
            return_value={
                "metadata": {"matchId": "NA1_SOLO_999"},
                "info": {
                    "queueId": 420,
                    "gameDuration": 1800,
                    "participants": [{"puuid": "puuid-alpha", "teamId": 100, "win": True}],
                },
            }
        )
        mock_client.parse_squad_match = MagicMock(return_value=None)
        bot_mod.riot_client = mock_client

        try:
            asyncio.run(bot_mod.check_and_sync_recent_matches())
            asyncio.run(bot_mod.check_and_sync_recent_matches())
            self.assertEqual(mock_client.get_match_details.await_count, 1)
        finally:
            bot_mod.stats_mgr = orig_mgr
            bot_mod.riot_client = orig_client
            bot_mod._checked_non_squad_matches.clear()


if __name__ == "__main__":
    unittest.main()
