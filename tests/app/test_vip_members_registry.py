import asyncio

from db import database, migrations
from db.repositories import (
    upsert_vip_member,
    deactivate_vip_member,
    list_active_vip_member_user_ids,
    list_vip_members,
    count_vip_members,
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
