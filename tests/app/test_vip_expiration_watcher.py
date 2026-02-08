import asyncio
from types import SimpleNamespace

from app.events import core as core_event


def test_process_expired_vips_revokes_when_guild_exists(monkeypatch):
    calls = []
    fake_guild = SimpleNamespace(id=1001)

    async def _fake_list(_now):
        return [{"guild_id": 1001, "user_id": 42}]

    async def _fake_cfg(_gid):
        return SimpleNamespace(vip_role_ids=[1])

    async def _fake_revoke(guild, user_id, reason, guild_config=None):
        calls.append((guild.id, user_id, reason))
        return {"ok": True}

    monkeypatch.setattr(core_event.repositories, "list_expired_active_vip_members", _fake_list)
    monkeypatch.setattr(core_event.repositories, "deactivate_vip_member", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(core_event, "get_guild_config", _fake_cfg)
    monkeypatch.setattr(core_event, "revoke_vip_benefits", _fake_revoke)
    monkeypatch.setattr(core_event.bot, "get_guild", lambda guild_id: fake_guild if int(guild_id) == 1001 else None)

    asyncio.run(core_event._process_expired_vips_once(now_ts=10.0))

    assert calls == [(1001, 42, "expirado")]


def test_process_expired_vips_deactivates_when_guild_missing(monkeypatch):
    deactivated = []

    async def _fake_list(_now):
        return [{"guild_id": 1002, "user_id": 77}]

    async def _fake_deactivate(guild_id, user_id, source="automatico"):
        deactivated.append((guild_id, user_id, source))

    monkeypatch.setattr(core_event.repositories, "list_expired_active_vip_members", _fake_list)
    monkeypatch.setattr(core_event.repositories, "deactivate_vip_member", _fake_deactivate)
    monkeypatch.setattr(core_event, "revoke_vip_benefits", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(core_event.bot, "get_guild", lambda _guild_id: None)

    asyncio.run(core_event._process_expired_vips_once(now_ts=10.0))

    assert deactivated == [(1002, 77, "expirado")]


def test_process_expired_vips_is_idempotent_across_cycles(monkeypatch):
    revoke_calls = []
    fake_guild = SimpleNamespace(id=1003)
    rows_by_cycle = [
        [{"guild_id": 1003, "user_id": 88}],
        [],
    ]

    async def _fake_list(_now):
        return rows_by_cycle.pop(0) if rows_by_cycle else []

    async def _fake_cfg(_gid):
        return SimpleNamespace(vip_role_ids=[1])

    async def _fake_revoke(guild, user_id, reason, guild_config=None):
        revoke_calls.append((guild.id, user_id, reason))
        return {"ok": True}

    monkeypatch.setattr(core_event.repositories, "list_expired_active_vip_members", _fake_list)
    monkeypatch.setattr(core_event.repositories, "deactivate_vip_member", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(core_event, "get_guild_config", _fake_cfg)
    monkeypatch.setattr(core_event, "revoke_vip_benefits", _fake_revoke)
    monkeypatch.setattr(core_event.bot, "get_guild", lambda _guild_id: fake_guild)

    asyncio.run(core_event._process_expired_vips_once(now_ts=10.0))
    asyncio.run(core_event._process_expired_vips_once(now_ts=20.0))

    assert revoke_calls == [(1003, 88, "expirado")]
