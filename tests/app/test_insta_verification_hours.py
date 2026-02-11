import asyncio
from datetime import datetime
from types import SimpleNamespace

from app.commands import insta_verification as insta


def test_is_within_verification_hours_regular_window(monkeypatch):
    class _FakeDatetime:
        @staticmethod
        def now(_tz):
            return datetime(2026, 2, 11, 10, 30)

    monkeypatch.setattr(insta, "datetime", _FakeDatetime)
    cfg = SimpleNamespace(
        insta_verification_business_hours_start="10:00",
        insta_verification_business_hours_end="11:00",
    )
    assert insta._is_within_verification_hours(cfg) is True


def test_is_within_verification_hours_overnight_window(monkeypatch):
    class _FakeDatetime:
        @staticmethod
        def now(_tz):
            return datetime(2026, 2, 11, 1, 30)

    monkeypatch.setattr(insta, "datetime", _FakeDatetime)
    cfg = SimpleNamespace(
        insta_verification_business_hours_start="22:00",
        insta_verification_business_hours_end="03:00",
    )
    assert insta._is_within_verification_hours(cfg) is True


def test_open_ticket_blocks_outside_verification_hours(monkeypatch):
    async def _fake_get_guild_config(_guild_id):
        return SimpleNamespace(
            insta_verification_enforce_business_hours=True,
            insta_verification_business_hours_start="10:00",
            insta_verification_business_hours_end="11:00",
            insta_verification_ticket_channel_id=0,
        )

    monkeypatch.setattr(insta, "get_guild_config", _fake_get_guild_config)
    monkeypatch.setattr(insta, "_is_within_verification_hours", lambda _cfg: False)

    captured = {}

    class _Response:
        async def send_message(self, content, ephemeral=False):
            captured["content"] = content
            captured["ephemeral"] = ephemeral

    class _Guild:
        id = 123

    class _Interaction:
        guild = _Guild()
        response = _Response()

    async def _run():
        view = insta.InstaVerificationView()
        button = view.children[0]
        await button.callback(_Interaction())

    asyncio.run(_run())

    assert "Atendimento de verificação indisponível agora." in captured["content"]
    assert captured["ephemeral"] is True
