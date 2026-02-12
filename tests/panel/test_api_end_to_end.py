from dataclasses import dataclass
from types import SimpleNamespace
import copy

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from db.models import GuildConfig
from panel.routes import access as access_route
from panel.routes import dashboard as dashboard_route
from panel.routes import guild as guild_route


@dataclass
class _FakeAsset:
    url: str


@dataclass
class _FakeRole:
    id: int
    name: str
    position: int = 1

    def is_default(self) -> bool:
        return False


@dataclass
class _FakeChannel:
    id: int
    name: str
    position: int = 1


@dataclass
class _FakeCategory:
    id: int
    name: str
    position: int = 1


@dataclass
class _FakeEmoji:
    id: int
    name: str
    animated: bool = False
    url: str = "https://cdn.example/emoji.png"


class _FakeGuild:
    def __init__(self) -> None:
        self.id = 1
        self.name = "Guild One"
        self.member_count = 123
        self.icon = _FakeAsset("https://cdn.example/icon.png")
        self.banner = _FakeAsset("https://cdn.example/banner.png")
        self.splash = None
        self.discovery_splash = None
        self.text_channels = [
            _FakeChannel(101, "geral", 1),
            _FakeChannel(102, "logs", 2),
        ]
        self.categories = [_FakeCategory(201, "categorias", 1)]
        self.roles = [
            _FakeRole(10, "VIP", 10),
            _FakeRole(20, "Admin", 20),
        ]
        self.emojis = [_FakeEmoji(301, "one"), _FakeEmoji(302, "two")]

    def get_channel(self, channel_id: int):
        for channel in self.text_channels:
            if int(channel.id) == int(channel_id):
                return channel
        return None

    def get_role(self, role_id: int):
        for role in self.roles:
            if int(role.id) == int(role_id):
                return role
        return None

    def get_member(self, _member_id: int):
        return None


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret")
    app.include_router(dashboard_route.router)
    app.include_router(access_route.router)
    app.include_router(guild_route.router)

    @app.get("/seed")
    async def seed(request: Request):
        request.session["auth"] = True
        request.session["oauth_provider"] = "discord"
        request.session["oauth_user"] = {
            "id": "42",
            "name": "Tester",
            "avatar": "abc",
            "email": "tester@example.com",
        }
        request.session["csrf_token"] = "csrf-e2e"
        request.session["discord_admin_guilds"] = [1]
        return JSONResponse({"ok": True})

    return app


def test_panel_api_end_to_end(monkeypatch):
    fake_guild = _FakeGuild()
    config_obj = GuildConfig(guild_id=1, prefix="!", language="pt-BR", vip_role_ids=[10], admin_role_ids=[20])
    vip_rows: list[dict] = [
        {
            "guild_id": 1,
            "user_id": 9001,
            "vip_role_id": 10,
            "source": "painel",
            "created_at": 0.0,
            "updated_at": 0.0,
            "expires_at": None,
            "active": True,
        }
    ]
    embeds: list[dict] = []
    access_store = {
        "codes": [],
        "logs": [{"ts": "2026-02-10T12:00:00Z", "provider": "discord", "user": "42", "success": True}],
        "lifetime": {"emails": [], "discord_ids": ["42"]},
        "admins": {"emails": [], "discord_ids": ["42"]},
    }

    async def _fake_get_cfg(_gid: int):
        return config_obj

    async def _fake_update_cfg(_gid: int, updates: dict):
        for key, value in updates.items():
            setattr(config_obj, key, value)
        return config_obj

    async def _fake_vip_data(_request, _guild, _cfg):
        return {"items": list(vip_rows), "page": 1, "pages": 1, "total": len(vip_rows), "q": "", "status": "active"}

    async def _fake_get_vip_payment_settings(_gid: int):
        return {
            "mp_enabled": True,
            "vip_purchase_channel_id": 101,
            "vip_purchase_log_channel_id": 201,
            "vip_pix_expire_minutes": 15,
            "vip_price_map": {"10": "49.90"},
        }

    async def _fake_upsert_vip_payment_settings(_gid: int, _updates: dict):
        return None

    async def _fake_run_in_bot_loop_safe(coro):
        name = getattr(getattr(coro, "cr_code", None), "co_name", "")
        if name == "_send":
            try:
                coro.close()
            except Exception:
                pass
            return {"action": "sent", "message_id": 555, "channel_id": 101}, None
        return await coro, None

    async def _fake_ensure_vip_member_by_id(_guild, _cfg, user_id: int):
        return True, 10, ""

    async def _fake_extend(_gid: int, _uid: int, _days: int, source="painel"):
        return 1_770_000_000.0

    async def _fake_reduce(_gid: int, _uid: int, _days: int, source="painel"):
        return 1_770_000_000.0

    async def _fake_count_vip_members(_gid: int, q="", status="active"):
        return len(vip_rows)

    async def _fake_list_vip_members(_gid: int, q="", status="active", limit=15, offset=0):
        return list(vip_rows[offset : offset + limit])

    async def _fake_revoke_vip_benefits(_guild, user_id: int, reason: str, guild_config=None):
        return {"ok": True, "user_id": user_id, "reason": reason, "cfg": bool(guild_config)}

    def _fake_list_custom_embeds(_gid: int):
        return list(embeds)

    def _fake_get_custom_embed(_gid: int, embed_id: int):
        for row in embeds:
            if int(row["id"]) == int(embed_id):
                return dict(row)
        return None

    def _fake_create_custom_embed(_gid: int, name: str, channel_id: int, description: str, image_url: str, color: str):
        next_id = (max([int(item["id"]) for item in embeds], default=0) + 1)
        embeds.append(
            {
                "id": next_id,
                "name": name,
                "channel_id": int(channel_id),
                "description": description,
                "image_url": image_url,
                "color": color,
                "sent_channel_id": 0,
                "sent_message_id": 0,
            }
        )
        return next_id

    def _fake_update_custom_embed(_gid: int, embed_id: int, name: str, channel_id: int, description: str, image_url: str, color: str):
        for row in embeds:
            if int(row["id"]) == int(embed_id):
                row.update(
                    {
                        "name": name,
                        "channel_id": int(channel_id),
                        "description": description,
                        "image_url": image_url,
                        "color": color,
                    }
                )
                return True
        return False

    def _fake_delete_custom_embed(_gid: int, embed_id: int):
        embeds[:] = [row for row in embeds if int(row["id"]) != int(embed_id)]

    def _fake_set_custom_embed_sent_message(_gid: int, embed_id: int, channel_id: int, message_id: int):
        for row in embeds:
            if int(row["id"]) == int(embed_id):
                row["sent_channel_id"] = int(channel_id)
                row["sent_message_id"] = int(message_id)

    def _fake_load_access_store():
        return copy.deepcopy(access_store)

    def _fake_save_access_store(data):
        access_store.clear()
        access_store.update(copy.deepcopy(data))

    monkeypatch.setattr(dashboard_route, "require_login", lambda request: None)
    monkeypatch.setattr(dashboard_route, "bot", SimpleNamespace(guilds=[fake_guild]))
    monkeypatch.setattr(dashboard_route, "get_guild_config", _fake_get_cfg)
    monkeypatch.setattr(dashboard_route, "get_vip_payment_settings", _fake_get_vip_payment_settings)
    monkeypatch.setattr(dashboard_route, "get_tenant_owner_sync", lambda _gid: 42)
    monkeypatch.setattr(access_route, "require_login", lambda request: None)
    monkeypatch.setattr(access_route, "_is_portal_admin", lambda request: True)
    monkeypatch.setattr(access_route, "_load_access_store", _fake_load_access_store)
    monkeypatch.setattr(access_route, "_save_access_store", _fake_save_access_store)

    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(guild_route.discord, "TextChannel", _FakeChannel)
    monkeypatch.setattr(guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None))
    monkeypatch.setattr(guild_route, "list_commands", lambda: [{"name": "ping", "description": "Ping"}])
    monkeypatch.setattr(guild_route, "get_guild_config", _fake_get_cfg)
    monkeypatch.setattr(guild_route, "update_guild_config", _fake_update_cfg)
    monkeypatch.setattr(guild_route, "_load_vip_members_panel_data", _fake_vip_data)
    monkeypatch.setattr(guild_route, "get_vip_payment_settings", _fake_get_vip_payment_settings)
    monkeypatch.setattr(guild_route, "upsert_vip_payment_settings", _fake_upsert_vip_payment_settings)
    monkeypatch.setattr(guild_route, "run_in_bot_loop_safe", _fake_run_in_bot_loop_safe)
    monkeypatch.setattr(guild_route, "_ensure_vip_member_by_id", _fake_ensure_vip_member_by_id)
    monkeypatch.setattr(guild_route, "extend_vip_member_expiration", _fake_extend)
    monkeypatch.setattr(guild_route, "reduce_vip_member_expiration", _fake_reduce)
    monkeypatch.setattr(guild_route, "count_vip_members", _fake_count_vip_members)
    monkeypatch.setattr(guild_route, "list_vip_members", _fake_list_vip_members)
    monkeypatch.setattr(guild_route, "list_vip_custom_roles", lambda _gid: {})
    monkeypatch.setattr(guild_route, "list_active_vip_member_user_ids", lambda _gid: _async_return([9001]))
    monkeypatch.setattr(guild_route, "upsert_vip_member", lambda *args, **kwargs: _async_return(None))
    monkeypatch.setattr(guild_route, "deactivate_vip_member", lambda *args, **kwargs: _async_return(None))
    monkeypatch.setattr(guild_route, "revoke_vip_benefits", _fake_revoke_vip_benefits)
    monkeypatch.setattr(guild_route, "list_custom_embeds", _fake_list_custom_embeds)
    monkeypatch.setattr(guild_route, "get_custom_embed", _fake_get_custom_embed)
    monkeypatch.setattr(guild_route, "create_custom_embed", _fake_create_custom_embed)
    monkeypatch.setattr(guild_route, "update_custom_embed", _fake_update_custom_embed)
    monkeypatch.setattr(guild_route, "delete_custom_embed", _fake_delete_custom_embed)
    monkeypatch.setattr(guild_route, "set_custom_embed_sent_message", _fake_set_custom_embed_sent_message)

    app = _build_app()
    client = TestClient(app)
    assert client.get("/seed").status_code == 200

    session = client.get("/api/session")
    assert session.status_code == 200
    session_payload = session.json()
    assert session_payload["authenticated"] is True
    assert session_payload["csrf_token"] == "csrf-e2e"

    servers = client.get("/api/servers")
    assert servers.status_code == 200
    server_item = servers.json()["items"][0]
    assert server_item["id"] == 1
    assert server_item["status_setup"] in {"pending", "partial", "ready"}
    assert server_item["status_mp"] == "enabled"
    assert server_item["status_license"] == "assigned"

    guild_boot = client.get("/api/guild/1")
    assert guild_boot.status_code == 200
    assert guild_boot.json()["guild"]["name"] == "Guild One"

    save = client.post(
        "/guild/1",
        data={"csrf_token": "csrf-e2e", "active_section": "sec-basico", "prefix": "?", "language": "pt-BR"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert save.status_code == 200
    assert save.json()["ok"] is True
    assert config_obj.prefix == "?"

    vip_ensure = client.post(
        "/guild/1/vip-members/ensure",
        data={"csrf_token": "csrf-e2e", "user_id": "9001"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert vip_ensure.status_code == 200
    assert vip_ensure.json()["ok"] is True

    vip_extend = client.post(
        "/guild/1/vip-members/extend",
        data={"csrf_token": "csrf-e2e", "user_id": "9001", "days": "7"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert vip_extend.status_code == 200
    assert vip_extend.json()["ok"] is True

    vip_reduce = client.post(
        "/guild/1/vip-members/reduce",
        data={"csrf_token": "csrf-e2e", "user_id": "9001", "days": "7"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert vip_reduce.status_code == 200
    assert vip_reduce.json()["ok"] is True

    vip_remove = client.post(
        "/guild/1/vip-members/remove",
        data={"csrf_token": "csrf-e2e", "user_id": "9001"},
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert vip_remove.status_code == 200
    assert vip_remove.json()["ok"] is True

    emb_save = client.post(
        "/guild/1/custom-embeds/save",
        data={
            "csrf_token": "csrf-e2e",
            "name": "Teste",
            "channel_id": "101",
            "description": "Descricao",
            "image_url": "",
            "color": "#5865f2",
        },
    )
    assert emb_save.status_code == 200
    embed_id = int(emb_save.json()["id"])

    emb_send = client.post(
        f"/guild/1/custom-embeds/{embed_id}/send",
        data={"csrf_token": "csrf-e2e"},
    )
    assert emb_send.status_code == 200
    assert emb_send.json()["ok"] is True

    emb_delete = client.post(
        f"/guild/1/custom-embeds/{embed_id}/delete",
        data={"csrf_token": "csrf-e2e"},
    )
    assert emb_delete.status_code == 200
    assert emb_delete.json()["ok"] is True
    assert embeds == []

    access_get = client.get("/api/access")
    assert access_get.status_code == 200
    assert access_get.json()["ok"] is True

    access_admins = client.post(
        "/api/access/admins/save",
        json={"csrf_token": "csrf-e2e", "admin_discord_ids": "42\n99"},
    )
    assert access_admins.status_code == 200
    assert access_store["admins"]["discord_ids"] == ["42", "99"]

    access_lifetime = client.post(
        "/api/access/lifetime/save",
        json={"csrf_token": "csrf-e2e", "lifetime_discord_ids": "42\n100"},
    )
    assert access_lifetime.status_code == 200
    assert access_store["lifetime"]["discord_ids"] == ["42", "100"]

    access_clear = client.post("/api/access/logs/clear", json={"csrf_token": "csrf-e2e"})
    assert access_clear.status_code == 200
    assert access_store["logs"] == []


async def _async_return(value):
    return value
