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

    monkeypatch.setattr(guild_route, "count_vip_members", _fake_count)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list)
    monkeypatch.setattr(guild_route, "list_vip_custom_roles", _empty_custom_roles)
    client = _build_client(monkeypatch, fake_guild)

    response = client.get("/guild/7002/vip-members?vip_status=all")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["items"][0]["active"] is False
    assert payload["items"][0]["role_label"] == "-"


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
