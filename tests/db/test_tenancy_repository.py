import asyncio

from db import migrations
from db.repositories.tenancy import (
    grant_tenant_staff_sync,
    get_tenant_owner,
    is_tenant_staff_sync,
    list_tenant_guild_ids,
    list_tenant_staff_ids_sync,
    revoke_tenant_staff_sync,
    set_tenant_owner,
)


def test_tenancy_set_and_get_owner() -> None:
    migrations.init_db()
    asyncio.run(set_tenant_owner(12345, 777))
    owner_id = asyncio.run(get_tenant_owner(12345))
    assert owner_id == 777


def test_tenancy_list_guilds_by_owner() -> None:
    migrations.init_db()
    asyncio.run(set_tenant_owner(20001, 888))
    asyncio.run(set_tenant_owner(20002, 888))
    asyncio.run(set_tenant_owner(20003, 999))

    guild_ids = asyncio.run(list_tenant_guild_ids(888))
    assert 20001 in guild_ids
    assert 20002 in guild_ids
    assert 20003 not in guild_ids


def test_tenancy_staff_grant_and_revoke() -> None:
    migrations.init_db()
    guild_id = 30001
    user_id = 455
    grant_tenant_staff_sync(guild_id, user_id)
    assert is_tenant_staff_sync(guild_id, user_id) is True
    assert user_id in list_tenant_staff_ids_sync(guild_id)

    revoke_tenant_staff_sync(guild_id, user_id)
    assert is_tenant_staff_sync(guild_id, user_id) is False
