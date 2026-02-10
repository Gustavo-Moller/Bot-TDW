from dataclasses import dataclass, field
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from panel.routes import guild as guild_route


@dataclass
class _FakeRole:
    id: int
    name: str
    position: int = 1
    members: list = field(default_factory=list)

    @property
    def mention(self) -> str:
        return f"@{self.name}"


@dataclass
class _FakeMember:
    id: int
    display_name: str
    roles: list = field(default_factory=list)

    @property
    def mention(self) -> str:
        return f"<@{self.id}>"


@dataclass
class _FakeGuild:
    id: int
    roles: list
    member_map: dict

    def get_role(self, role_id: int):
        for role in self.roles:
            if int(role.id) == int(role_id):
                return role
        return None

    def get_member(self, member_id: int):
        return self.member_map.get(int(member_id))

    @property
    def members(self):
        return list(self.member_map.values())


def _build_client(monkeypatch, fake_guild):
    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None))
    monkeypatch.setattr(guild_route, "get_guild_config", lambda _gid: _fake_list_cfg())
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret")
    app.include_router(guild_route.router)

    @app.get("/seed")
    async def seed(request: Request):
        request.session["auth"] = True
        request.session["csrf_token"] = "csrf-test"
        return JSONResponse({"ok": True})

    client = TestClient(app)
    assert client.get("/seed").status_code == 200
    return client


def test_vip_members_route_returns_paginated_payload(monkeypatch):
    fake_guild = _FakeGuild(
        id=7001,
        roles=[_FakeRole(id=1001, name="Driller")],
        member_map={10: _FakeMember(id=10, display_name="Champas")},
    )

    async def _fake_count(_guild_id, q="", status="active"):
        assert q == "10"
        assert status == "active"
        return 1

    async def _fake_list(_guild_id, q="", status="active", limit=15, offset=0):
        assert limit == 15
        assert offset == 0
        return [
            {
                "guild_id": 7001,
                "user_id": 10,
                "vip_role_id": 1001,
                "source": "painel",
                "created_at": 0.0,
                "updated_at": 0.0,
                "expires_at": None,
                "active": True,
            }
        ]

    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None))
    monkeypatch.setattr(guild_route, "count_vip_members", _fake_count)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list)
    monkeypatch.setattr(guild_route, "list_vip_custom_roles", _empty_custom_roles)
    monkeypatch.setattr(guild_route, "get_guild_config", lambda _gid: _fake_list_cfg())
    client = _build_client(monkeypatch, fake_guild)
    response = client.get("/guild/7001/vip-members?vip_q=10&vip_status=active&vip_page=1")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["total"] == 1
    assert payload["page"] == 1
    assert payload["items"][0]["user_id"] == 10
    assert payload["items"][0]["user_id_text"] == "10"
    assert payload["items"][0]["source"] == "manual"


def test_vip_members_route_hides_role_for_inactive(monkeypatch):
    fake_guild = _FakeGuild(
        id=7002,
        roles=[_FakeRole(id=2001, name="Rolex")],
        member_map={11: _FakeMember(id=11, display_name="Dan")},
    )

    async def _fake_count(_guild_id, q="", status="active"):
        return 1

    async def _fake_list(_guild_id, q="", status="active", limit=15, offset=0):
        return [
            {
                "guild_id": 7002,
                "user_id": 11,
                "vip_role_id": 2001,
                "source": "automatico",
                "created_at": 0.0,
                "updated_at": 0.0,
                "expires_at": None,
                "active": False,
            }
        ]

    async def _fake_count_after_cleanup(_guild_id, q="", status="active"):
        return 0

    monkeypatch.setattr(guild_route, "count_vip_members", _fake_count_after_cleanup)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list)
    monkeypatch.setattr(guild_route, "list_vip_custom_roles", _empty_custom_roles)
    monkeypatch.setattr(guild_route, "delete_vip_member", lambda *_args, **_kwargs: _sleep0())
    client = _build_client(monkeypatch, fake_guild)

    response = client.get("/guild/7002/vip-members?vip_status=all")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["items"] == []


def test_vip_members_route_removes_missing_member_unknown_member(monkeypatch):
    fake_guild = _FakeGuild(
        id=7015,
        roles=[_FakeRole(id=1001, name="Driller")],
        member_map={},
    )
    deleted = []

    async def _fake_count(_guild_id, q="", status="active"):
        return 1

    async def _fake_list(_guild_id, q="", status="active", limit=15, offset=0):
        return [
            {
                "guild_id": 7015,
                "user_id": 775907883111940108,
                "vip_role_id": 1001,
                "source": "painel_sync",
                "created_at": 0.0,
                "updated_at": 0.0,
                "expires_at": None,
                "active": True,
            }
        ]

    async def _fake_delete(guild_id, user_id):
        deleted.append((guild_id, user_id))

    async def _raise_unknown_member(_coro):
        try:
            _coro.close()
        except Exception:
            pass
        raise Exception("404 Not Found (error code: 10007): Unknown Member")

    async def _fake_fetch_member(_uid):
        return None

    setattr(fake_guild, "fetch_member", _fake_fetch_member)
    monkeypatch.setattr(guild_route, "count_vip_members", _fake_count)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list)
    monkeypatch.setattr(guild_route, "list_vip_custom_roles", _empty_custom_roles)
    monkeypatch.setattr(guild_route, "delete_vip_member", _fake_delete)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", _raise_unknown_member)
    client = _build_client(monkeypatch, fake_guild)

    response = client.get("/guild/7015/vip-members?vip_status=all")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["items"] == []
    assert deleted == [(7015, 775907883111940108)]


def test_vip_sync_collects_all_members_and_uses_highest_role(monkeypatch):
    member = _FakeMember(id=12, display_name="Prince")
    role_low = _FakeRole(id=3001, name="Rubi", position=5, members=[member])
    role_high = _FakeRole(id=3002, name="Driller", position=10, members=[member])
    member.roles = [role_low, role_high]
    fake_guild = _FakeGuild(
        id=7003,
        roles=[role_low, role_high],
        member_map={12: member},
    )

    upserts = []
    deactivated = []

    async def _fake_upsert(guild_id, user_id, vip_role_id, source="automatico", expires_at=None):
        upserts.append((guild_id, user_id, vip_role_id, source))

    async def _fake_deactivate(guild_id, user_id, source="automatico"):
        deactivated.append((guild_id, user_id, source))

    monkeypatch.setattr(guild_route, "upsert_vip_member", _fake_upsert)
    monkeypatch.setattr(guild_route, "deactivate_vip_member", _fake_deactivate)
    monkeypatch.setattr(guild_route, "list_active_vip_member_user_ids", _empty_active_ids)
    monkeypatch.setattr(guild_route, "list_vip_members", _empty_rows)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop(coro))

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7003/vip-members/sync",
        data={"csrf_token": "csrf-test"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["synced"] == 1
    assert upserts and upserts[0][2] == 3002
    assert not deactivated


def test_vip_sync_is_idempotent(monkeypatch):
    member = _FakeMember(id=13, display_name="Tio Lu")
    role = _FakeRole(id=4001, name="Slime", position=7, members=[member])
    member.roles = [role]
    fake_guild = _FakeGuild(
        id=7004,
        roles=[role],
        member_map={13: member},
    )

    upserts = []

    async def _fake_upsert(guild_id, user_id, vip_role_id, source="automatico", expires_at=None):
        upserts.append((guild_id, user_id, vip_role_id, source))

    monkeypatch.setattr(guild_route, "upsert_vip_member", _fake_upsert)
    monkeypatch.setattr(guild_route, "deactivate_vip_member", lambda *_: _sleep0())
    monkeypatch.setattr(guild_route, "list_active_vip_member_user_ids", _empty_active_ids)
    monkeypatch.setattr(guild_route, "list_vip_members", _empty_rows)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop(coro))

    client = _build_client(monkeypatch, fake_guild)
    for _ in range(2):
        response = client.post(
            "/guild/7004/vip-members/sync",
            data={"csrf_token": "csrf-test"},
            headers={"x-requested-with": "fetch", "accept": "application/json"},
        )
        assert response.status_code == 200
        assert response.json()["ok"] is True

    assert upserts == [
        (7004, 13, 4001, "painel_sync"),
        (7004, 13, 4001, "painel_sync"),
    ]


def test_vip_sync_uses_fetched_members_when_cache_is_partial(monkeypatch):
    role = _FakeRole(id=4001, name="Slime", position=7, members=[])
    fetched_member = _FakeMember(id=99, display_name="Japa", roles=[role])
    fake_guild = _FakeGuild(
        id=7010,
        roles=[role],
        member_map={},
    )
    upserts = []

    async def _fake_upsert(guild_id, user_id, vip_role_id, source="automatico", expires_at=None, reset_expiration=False):
        upserts.append((guild_id, user_id, vip_role_id, source))

    async def _fake_fetch_all_members(_guild):
        return [fetched_member], None

    async def _fake_list_members(*_args, **_kwargs):
        return []

    monkeypatch.setattr(guild_route, "_fetch_all_members", _fake_fetch_all_members)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list_members)
    monkeypatch.setattr(guild_route, "upsert_vip_member", _fake_upsert)
    monkeypatch.setattr(guild_route, "deactivate_vip_member", lambda *_: _sleep0())
    monkeypatch.setattr(guild_route, "list_active_vip_member_user_ids", _empty_active_ids)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop(coro))

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7010/vip-members/sync",
        data={"csrf_token": "csrf-test", "mode": "full"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["synced"] == 1
    assert upserts == [(7010, 99, 4001, "painel_sync")]


def test_vip_sync_skips_stale_deactivation_when_fetch_fails(monkeypatch):
    role = _FakeRole(id=4001, name="Slime", position=7, members=[])
    fake_guild = _FakeGuild(
        id=7011,
        roles=[role],
        member_map={},
    )
    deactivated = []

    async def _fake_fetch_all_members(_guild):
        return [], "Missing Members Intent"

    async def _fake_deactivate(guild_id, user_id, source="automatico"):
        deactivated.append((guild_id, user_id, source))

    async def _fake_active_ids(_guild_id):
        return [1234]

    monkeypatch.setattr(guild_route, "_fetch_all_members", _fake_fetch_all_members)
    monkeypatch.setattr(guild_route, "upsert_vip_member", lambda *_args, **_kwargs: _sleep0())
    monkeypatch.setattr(guild_route, "deactivate_vip_member", _fake_deactivate)
    monkeypatch.setattr(guild_route, "list_active_vip_member_user_ids", _fake_active_ids)
    monkeypatch.setattr(guild_route, "list_vip_members", _empty_rows)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop(coro))

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7011/vip-members/sync",
        data={"csrf_token": "csrf-test"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["deactivated"] == 0
    assert deactivated == []


def test_vip_sync_uses_http_members_fallback_when_cache_and_fetch_miss(monkeypatch):
    role = _FakeRole(id=4001, name="Slime", position=7, members=[])
    fake_guild = _FakeGuild(
        id=7012,
        roles=[role],
        member_map={},
    )
    upserts = []

    async def _fake_fetch_all_members(_guild):
        return [], "Missing Members Intent"

    async def _fake_http_collect(_guild, _vip_ids):
        return {775907883111940108: 4001}, None, 1

    async def _fake_upsert(guild_id, user_id, vip_role_id, source="automatico", expires_at=None, reset_expiration=False):
        upserts.append((guild_id, user_id, vip_role_id, source))

    async def _fake_list_members(*_args, **_kwargs):
        return []

    monkeypatch.setattr(guild_route, "_fetch_all_members", _fake_fetch_all_members)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list_members)
    monkeypatch.setattr(guild_route, "_collect_current_vips_http", _fake_http_collect)
    monkeypatch.setattr(guild_route, "upsert_vip_member", _fake_upsert)
    monkeypatch.setattr(guild_route, "deactivate_vip_member", lambda *_: _sleep0())
    monkeypatch.setattr(guild_route, "list_active_vip_member_user_ids", _empty_active_ids)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop(coro))

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7012/vip-members/sync",
        data={"csrf_token": "csrf-test", "mode": "full"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["synced"] == 1
    assert upserts == [(7012, 775907883111940108, 4001, "painel_sync")]


def test_vip_sync_preserves_existing_payment_source(monkeypatch):
    role = _FakeRole(id=4001, name="Slime", position=7, members=[_FakeMember(id=44, display_name="MKA")])
    role.members[0].roles = [role]
    fake_guild = _FakeGuild(
        id=7016,
        roles=[role],
        member_map={44: role.members[0]},
    )
    upserts = []

    async def _fake_upsert(guild_id, user_id, vip_role_id, source="automatico", expires_at=None, reset_expiration=False):
        upserts.append((guild_id, user_id, vip_role_id, source))

    async def _fake_list_members(*_args, **_kwargs):
        return [{"user_id": 44, "source": "payment_new"}]

    monkeypatch.setattr(guild_route, "upsert_vip_member", _fake_upsert)
    monkeypatch.setattr(guild_route, "deactivate_vip_member", lambda *_: _sleep0())
    monkeypatch.setattr(guild_route, "list_active_vip_member_user_ids", _empty_active_ids)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list_members)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop(coro))

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7016/vip-members/sync",
        data={"csrf_token": "csrf-test"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert upserts == [(7016, 44, 4001, "payment_new")]


def test_vip_members_ensure_upserts_by_user_id(monkeypatch):
    role = _FakeRole(id=4001, name="Slime", position=7, members=[])
    member = _FakeMember(id=775907883111940108, display_name="Japa", roles=[role])
    fake_guild = _FakeGuild(
        id=7013,
        roles=[role],
        member_map={775907883111940108: member},
    )
    upserts = []

    async def _fake_upsert(guild_id, user_id, vip_role_id, source="automatico", expires_at=None, reset_expiration=False):
        upserts.append((guild_id, user_id, vip_role_id, source))

    monkeypatch.setattr(guild_route, "upsert_vip_member", _fake_upsert)
    monkeypatch.setattr(guild_route, "list_vip_custom_role_ids", _empty_custom_role_ids)
    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7013/vip-members/ensure",
        data={"csrf_token": "csrf-test", "user_id": "775907883111940108"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["user_id"] == 775907883111940108
    assert payload["vip_role_id"] == 4001
    assert upserts == [(7013, 775907883111940108, 4001, "painel_probe")]


def test_vip_members_ensure_handles_fetch_member_not_found(monkeypatch):
    role = _FakeRole(id=4001, name="Slime", position=7, members=[])
    fake_guild = _FakeGuild(
        id=7014,
        roles=[role],
        member_map={},
    )

    async def _raise_not_found(_coro):
        raise Exception("404 Not Found (error code: 10007): Unknown Member")

    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", _raise_not_found)
    monkeypatch.setattr(guild_route, "list_vip_custom_role_ids", _empty_custom_role_ids)
    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7014/vip-members/ensure",
        data={"csrf_token": "csrf-test", "user_id": "775907883111940108"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["ok"] is False
    assert "Membro não encontrado no servidor." == payload["error"]


def test_vip_remove_returns_ok_on_success(monkeypatch):
    fake_guild = _FakeGuild(
        id=7005,
        roles=[],
        member_map={},
    )
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop_with_result(coro, {"ok": True}))
    monkeypatch.setattr(guild_route, "revoke_vip_benefits", lambda *_args, **_kwargs: _sleep0())

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7005/vip-members/remove",
        data={"csrf_token": "csrf-test", "user_id": "42"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["removed_user_id"] == 42


def test_vip_remove_returns_error_when_revoke_fails(monkeypatch):
    fake_guild = _FakeGuild(
        id=7006,
        roles=[],
        member_map={},
    )
    monkeypatch.setattr(
        guild_route,
        "run_in_bot_loop_safe",
        lambda coro: _noop_with_result(coro, {"ok": False, "errors": ["hierarquia de cargo"]}),
    )
    monkeypatch.setattr(guild_route, "revoke_vip_benefits", lambda *_args, **_kwargs: _sleep0())

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7006/vip-members/remove",
        data={"csrf_token": "csrf-test", "user_id": "77"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["ok"] is False
    assert "hierarquia" in payload["error"]


def test_vip_extend_updates_expiration(monkeypatch):
    fake_guild = _FakeGuild(
        id=7007,
        roles=[],
        member_map={},
    )

    async def _fake_extend(_guild_id, _user_id, _days):
        return 2000.0

    monkeypatch.setattr(guild_route, "extend_vip_member_expiration", _fake_extend)
    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7007/vip-members/extend",
        data={"csrf_token": "csrf-test", "user_id": "55", "days": "30"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["user_id"] == 55
    assert payload["expires_at"] == 2000.0


def test_vip_reduce_updates_expiration(monkeypatch):
    fake_guild = _FakeGuild(
        id=7009,
        roles=[],
        member_map={},
    )

    async def _fake_reduce(_guild_id, _user_id, _days):
        return 1500.0

    monkeypatch.setattr(guild_route, "reduce_vip_member_expiration", _fake_reduce)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop_with_result(coro, {"ok": True}))
    monkeypatch.setattr(guild_route, "revoke_vip_benefits", lambda *_args, **_kwargs: _sleep0())
    monkeypatch.setattr(guild_route, "time", SimpleNamespace(time=lambda: 1000.0))

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7009/vip-members/reduce",
        data={"csrf_token": "csrf-test", "user_id": "55", "days": "7"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["user_id"] == 55
    assert payload["expires_at"] == 1500.0


def test_vip_switch_calls_reconcile_and_upsert(monkeypatch):
    fake_guild = _FakeGuild(
        id=7008,
        roles=[_FakeRole(id=1001, name="Driller"), _FakeRole(id=3002, name="Rolex")],
        member_map={},
    )
    upserts = []

    async def _fake_get_vip_member(_guild_id, _user_id):
        return {
            "guild_id": 7008,
            "user_id": 44,
            "vip_role_id": 1001,
            "source": "painel",
            "created_at": 0.0,
            "updated_at": 0.0,
            "expires_at": 0.0,
            "active": True,
        }

    async def _fake_upsert(guild_id, user_id, vip_role_id, source="automatico", expires_at=None, reset_expiration=False):
        upserts.append((guild_id, user_id, vip_role_id, source, reset_expiration))

    monkeypatch.setattr(guild_route, "get_vip_member", _fake_get_vip_member)
    monkeypatch.setattr(guild_route, "upsert_vip_member", _fake_upsert)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", lambda coro: _noop_with_result(coro, {"ok": True}))
    monkeypatch.setattr(guild_route, "reconcile_vip_benefits", lambda *_args, **_kwargs: _sleep0())

    client = _build_client(monkeypatch, fake_guild)
    response = client.post(
        "/guild/7008/vip-members/switch",
        data={"csrf_token": "csrf-test", "user_id": "44", "new_role_id": "3002"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["new_role_id"] == 3002
    assert upserts == [(7008, 44, 3002, "painel_switch", False)]


async def _fake_list_cfg():
    return SimpleNamespace(vip_role_ids=[1001, 3001, 3002, 4001])


async def _sleep0():
    return None


async def _noop(coro):
    try:
        coro.close()
    except Exception:
        pass
    return None, None


async def _noop_with_result(coro, result):
    try:
        coro.close()
    except Exception:
        pass
    return result, None


async def _empty_custom_roles(*_args, **_kwargs):
    return []


async def _empty_active_ids(*_args, **_kwargs):
    return []


async def _empty_custom_role_ids(*_args, **_kwargs):
    return []


async def _empty_rows(*_args, **_kwargs):
    return []
