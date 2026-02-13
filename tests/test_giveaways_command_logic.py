import os
import sys
import unittest
import asyncio
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.commands import giveaways


class _DummyField:
    def __init__(self, name: str, value: str):
        self.name = name
        self.value = value


class _DummyEmbed:
    def __init__(self, fields):
        self.fields = fields
        self.footer = None
        self.title = ""
        self.description = ""


class _DummyMessage:
    def __init__(self, fields):
        self.embeds = [_DummyEmbed(fields)]


class TestGiveawayDurationParser(unittest.TestCase):
    def test_parse_duration_valid(self):
        cases = {
            "1m": 60,
            "2m": 120,
            "1h": 3600,
            "1d": 86400,
            "1h30m": 5400,
            "1d2h30m": 95400,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(giveaways._parse_duration(raw), expected)

    def test_parse_duration_invalid(self):
        for raw in ("0m", "-1m", "abc", "31d", " "):
            with self.subTest(raw=raw):
                self.assertIsNone(giveaways._parse_duration(raw))

    def test_extract_ends_at_supports_relative_and_absolute_discord_ts(self):
        rel = _DummyMessage([_DummyField("⏰ Encerra em", "<t:1700000000:R>")])
        abs_ = _DummyMessage([_DummyField("⏰ Encerra em", "<t:1700000000:F>")])
        self.assertEqual(giveaways._extract_ends_at_from_message(rel), 1700000000.0)
        self.assertEqual(giveaways._extract_ends_at_from_message(abs_), 1700000000.0)

    def test_extract_prize_ignores_participants_field(self):
        msg = _DummyMessage(
            [
                _DummyField("👥 Participantes", "15"),
                _DummyField("🎁 Prêmio", "Nitro"),
            ]
        )
        self.assertEqual(giveaways._extract_prize_from_message(msg), "Nitro")


class TestGiveawayFinalizeRace(unittest.IsolatedAsyncioTestCase):
    async def test_finalize_is_idempotent_under_race(self):
        class FakeRepo:
            def __init__(self):
                self.state = {
                    "id": 10,
                    "guild_id": 1,
                    "channel_id": 2,
                    "message_id": 3,
                    "host_id": 4,
                    "prize": "P",
                    "winners_count": 1,
                    "ends_at": 1700000000.0,
                    "ended": False,
                    "cancelled": False,
                }
                self.end_calls = 0

            def get_giveaway(self, _gid):
                return dict(self.state)

            def end_giveaway(self, _gid):
                self.end_calls += 1
                self.state["ended"] = True

            def pick_winners(self, _gid, _count):
                return [999]

            def count_entries(self, _gid):
                return 1

        class FakeMessage:
            async def edit(self, **_kwargs):
                return None

        class FakeChannel:
            def __init__(self):
                self.send_calls = 0

            async def fetch_message(self, _mid):
                return FakeMessage()

            async def send(self, *_args, **_kwargs):
                self.send_calls += 1
                return None

        class FakeGuild:
            def __init__(self, channel):
                self._channel = channel

            def get_channel(self, _cid):
                return self._channel

            def get_member(self, _uid):
                return SimpleNamespace(mention="<@4>")

        class FakeBot:
            def __init__(self, guild):
                self._guild = guild

            def get_guild(self, _gid):
                return self._guild

        fake_repo = FakeRepo()
        fake_channel = FakeChannel()
        fake_guild = FakeGuild(fake_channel)
        fake_bot = FakeBot(fake_guild)

        old_repo = giveaways.giveaways_repo
        old_bot = giveaways.bot
        giveaways.giveaways_repo = fake_repo
        giveaways.bot = fake_bot
        giveaways._giveaway_finalize_locks.clear()
        try:
            payload = dict(fake_repo.state)
            await asyncio.gather(
                giveaways._finalize_giveaway(payload),
                giveaways._finalize_giveaway(payload),
            )
        finally:
            giveaways.giveaways_repo = old_repo
            giveaways.bot = old_bot

        self.assertEqual(fake_repo.end_calls, 1)
        self.assertEqual(fake_channel.send_calls, 1)
