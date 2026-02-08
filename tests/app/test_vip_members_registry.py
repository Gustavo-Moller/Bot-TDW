import asyncio

from db import database, migrations
from db.repositories import (
    upsert_vip_member,
    deactivate_vip_member,
    list_active_vip_member_user_ids,
    list_vip_members,
    count_vip_members,
    get_vip_member,
    extend_vip_member_expiration,
    list_expired_active_vip_members,
)


def _reset_guild_rows(guild_id: int) -> None:
    database.execute("DELETE FROM vip_members WHERE guild_id = ?", (int(guild_id),))


def test_upsert_vip_member_creates_and_updates_without_duplicates():
    migrations.init_db()
    guild_id = 88001
    _reset_guild_rows(guild_id)

    asyncio.run(upsert_vip_member(guild_id, 10, 111, source="manual"))
    asyncio.run(upsert_vip_member(guild_id, 10, 222, source="painel"))

    total = asyncio.run(count_vip_members(guild_id, q="", status="all"))
    rows = asyncio.run(list_vip_members(guild_id, q="", status="all", limit=10, offset=0))

    assert total == 1
    assert len(rows) == 1
    assert rows[0]["user_id"] == 10
    assert rows[0]["vip_role_id"] == 222
    assert rows[0]["source"] == "painel"
    assert rows[0]["active"] is True
    assert rows[0]["expires_at"] is not None


def test_deactivate_vip_member_marks_inactive():
    migrations.init_db()
    guild_id = 88002
    _reset_guild_rows(guild_id)

    asyncio.run(upsert_vip_member(guild_id, 20, 333, source="automatico"))
    asyncio.run(deactivate_vip_member(guild_id, 20, source="expirado"))

    active_ids = asyncio.run(list_active_vip_member_user_ids(guild_id))
    active_count = asyncio.run(count_vip_members(guild_id, status="active"))
    inactive_count = asyncio.run(count_vip_members(guild_id, status="inactive"))

    assert active_ids == []
    assert active_count == 0
    assert inactive_count == 1


def test_list_vip_members_supports_pagination_and_query():
    migrations.init_db()
    guild_id = 88003
    _reset_guild_rows(guild_id)

    for user_id in (31, 32, 33):
        asyncio.run(upsert_vip_member(guild_id, user_id, 700 + user_id, source="painel_sync"))

    page1 = asyncio.run(list_vip_members(guild_id, q="", status="active", limit=2, offset=0))
    page2 = asyncio.run(list_vip_members(guild_id, q="", status="active", limit=2, offset=2))
    filtered = asyncio.run(list_vip_members(guild_id, q="33", status="active", limit=10, offset=0))

    assert len(page1) == 2
    assert len(page2) == 1
    assert len(filtered) == 1
    assert filtered[0]["user_id"] == 33


def test_upsert_vip_member_assigns_default_expiration_for_new_vip():
    migrations.init_db()
    guild_id = 88004
    _reset_guild_rows(guild_id)

    asyncio.run(upsert_vip_member(guild_id, 40, 8001, source="manual"))
    row = asyncio.run(get_vip_member(guild_id, 40))

    assert row is not None
    assert row["expires_at"] is not None
    remaining = float(row["expires_at"]) - float(row["created_at"])
    assert 29 * 24 * 60 * 60 <= remaining <= 31 * 24 * 60 * 60


def test_extend_vip_member_expiration_adds_days_and_handles_expired_base():
    migrations.init_db()
    guild_id = 88005
    _reset_guild_rows(guild_id)

    asyncio.run(upsert_vip_member(guild_id, 50, 8002, source="manual", expires_at=1000.0))
    extended = asyncio.run(extend_vip_member_expiration(guild_id, 50, 7))
    assert extended is not None
    assert float(extended) >= 1000.0 + (7 * 24 * 60 * 60)


def test_list_expired_active_vip_members_returns_only_expired_active():
    migrations.init_db()
    guild_id = 88006
    _reset_guild_rows(guild_id)

    asyncio.run(upsert_vip_member(guild_id, 61, 9001, source="manual", expires_at=1000.0))
    asyncio.run(upsert_vip_member(guild_id, 62, 9002, source="manual", expires_at=9999999999.0))
    asyncio.run(upsert_vip_member(guild_id, 63, 9003, source="manual", expires_at=900.0))
    asyncio.run(deactivate_vip_member(guild_id, 63, source="manual"))

    rows = asyncio.run(list_expired_active_vip_members(1500.0))
    ids = {int(row["user_id"]) for row in rows if int(row["guild_id"]) == guild_id}

    assert ids == {61}
