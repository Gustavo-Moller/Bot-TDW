import asyncio
from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from db import migrations
from db.repositories import (
    create_custom_embed,
    get_custom_embed,
    get_guild_config,
    update_guild_config,
)
from panel.routes import guild as guild_route


@dataclass
class _FakeGuild:
    id: int
    name: str = "Test Guild"
    emojis: list = None
    text_channels: list = None
    categories: list = None
    roles: list = None
    icon: object = None

    def __post_init__(self):
        self.emojis = self.emojis or []
        self.text_channels = self.text_channels or []
        self.categories = self.categories or []
        self.roles = self.roles or []

    def get_channel(self, _channel_id):
        return None

    def get_role(self, _role_id):
        return None


def test_update_guild_config_persists_basic_fields():
    migrations.init_db()
    guild_id = 999000111
    updates = {
        "prefix": "?",
        "language": "pt-BR",
        "castigo_role_id": 123456789,
        "muted_role_id": 987654321,
        "anti_link_allowed_domains": ["discord.com", "youtube.com"],
    }
    asyncio.run(update_guild_config(guild_id, updates))
    saved = asyncio.run(get_guild_config(guild_id))
    assert saved.prefix == "?"
    assert saved.language == "pt-BR"
    assert saved.castigo_role_id == 123456789
    assert saved.muted_role_id == 987654321
    assert saved.anti_link_allowed_domains == ["discord.com", "youtube.com"]


def test_guild_post_endpoint_persists_and_readback(monkeypatch):
    migrations.init_db()
    guild_id = 999000222
    fake_guild = _FakeGuild(id=guild_id)

    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(
        guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None)
    )
    monkeypatch.setattr(
        guild_route,
        "_parse_channel_fields",
        lambda guild, form, names, errors: {name: 0 for name in names},
    )
    monkeypatch.setattr(
        guild_route,
        "_parse_category_fields",
        lambda guild, form, names, errors: {name: 0 for name in names},
    )
    monkeypatch.setattr(
        guild_route,
        "_parse_role_fields",
        lambda guild, form, names, errors: {
            name: int(str(form.get(name) or "0")) if str(form.get(name) or "0").isdigit() else 0
            for name in names
        },
    )
    monkeypatch.setattr(
        guild_route,
        "_parse_int_fields",
        lambda form, fields, errors: {name: minimum for name, minimum, _ in fields},
    )
    monkeypatch.setattr(
        guild_route,
        "_parse_float_fields",
        lambda form, fields, errors: {name: minimum for name, minimum, _ in fields},
    )
    monkeypatch.setattr(guild_route, "_parse_channel_field", lambda guild, form, name, errors: 0)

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
    response = client.post(
        f"/guild/{guild_id}",
        data={
            "csrf_token": "csrf-test",
            "active_section": "sec-basico",
            "prefix": "!",
            "language": "pt-BR",
            "castigo_role_id": "1234",
            "muted_role_id": "5678",
            "anti_link_allowed_domains": "discord.com\nyoutube.com",
        },
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True

    saved = asyncio.run(get_guild_config(guild_id))
    assert saved.prefix == "!"
    assert saved.language == "pt-BR"
    assert saved.castigo_role_id == 1234
    assert saved.muted_role_id == 5678
    assert saved.anti_link_allowed_domains == ["discord.com", "youtube.com"]


def test_create_custom_embed_inserts_single_row():
    migrations.init_db()
    guild_id = 999000333
    new_id = create_custom_embed(
        guild_id=guild_id,
        name="Teste",
        channel_id=1010,
        description="Descricao",
        image_url="https://img.test/x.png",
        color="#ffffff",
    )
    assert isinstance(new_id, int)
    assert new_id > 0
    row = get_custom_embed(guild_id, new_id)
    assert row is not None
    assert row["name"] == "Teste"


def test_guild_post_vip_minimal_payload_does_not_fail_missing_numeric(monkeypatch):
    migrations.init_db()
    guild_id = 999000444
    fake_guild = _FakeGuild(id=guild_id)

    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(
        guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None)
    )
    monkeypatch.setattr(guild_route, "list_commands", lambda: [])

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
    response = client.post(
        f"/guild/{guild_id}",
        data={
            "csrf_token": "csrf-test",
            "active_section": "sec-vip",
        },
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True


def test_guild_post_preserves_member_topic_fields_when_missing_from_form(monkeypatch):
    migrations.init_db()
    guild_id = 999000555
    fake_guild = _FakeGuild(id=guild_id)

    asyncio.run(
        update_guild_config(
            guild_id,
            {
                "member_topic_template": "MEMBROS : {count}",
                "member_topic_use_emoji": True,
                "member_topic_digit_emoji_ids": {"1": "1461018856536408075"},
            },
        )
    )

    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(
        guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None)
    )
    monkeypatch.setattr(guild_route, "list_commands", lambda: [])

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
    response = client.post(
        f"/guild/{guild_id}",
        data={
            "csrf_token": "csrf-test",
            "active_section": "sec-vip",
        },
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True

    saved = asyncio.run(get_guild_config(guild_id))
    assert saved.member_topic_template == "MEMBROS : {count}"
    assert saved.member_topic_use_emoji is True
    assert saved.member_topic_digit_emoji_ids == {"1": "1461018856536408075"}


def test_guild_post_ignores_invalid_member_topic_emoji_fields_outside_advanced(monkeypatch):
    migrations.init_db()
    guild_id = 999000556
    fake_guild = _FakeGuild(id=guild_id)

    asyncio.run(
        update_guild_config(
            guild_id,
            {
                "member_topic_template": "MEMBROS : {count}",
                "member_topic_use_emoji": True,
                "member_topic_digit_emoji_ids": {"1": "1461018856536408075"},
            },
        )
    )

    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(
        guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None)
    )
    monkeypatch.setattr(guild_route, "list_commands", lambda: [])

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
    response = client.post(
        f"/guild/{guild_id}",
        data={
            "csrf_token": "csrf-test",
            "active_section": "sec-vip",
            "member_topic_digit_emoji_0": "999999999999999999",
            "member_topic_digit_emoji_1": "888888888888888888",
        },
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True

    saved = asyncio.run(get_guild_config(guild_id))
    assert saved.member_topic_template == "MEMBROS : {count}"
    assert saved.member_topic_use_emoji is True
    assert saved.member_topic_digit_emoji_ids == {"1": "1461018856536408075"}


def test_default_embed_color_persists(monkeypatch):
    migrations.init_db()
    guild_id = 999000999
    fake_guild = _FakeGuild(id=guild_id)

    monkeypatch.setattr(guild_route, "require_login", lambda request: None)
    monkeypatch.setattr(
        guild_route, "_get_guild_or_error", lambda request, _gid: (fake_guild, None)
    )
    # Mocking parsers to avoid complex setup
    monkeypatch.setattr(guild_route, "_parse_channel_fields", lambda g, f, n, e: {name: 0 for name in n})
    monkeypatch.setattr(guild_route, "_parse_category_fields", lambda g, f, n, e: {name: 0 for name in n})
    monkeypatch.setattr(guild_route, "_parse_role_fields", lambda g, f, n, e: {name: 0 for name in n})
    monkeypatch.setattr(guild_route, "_parse_int_fields", lambda f, fields, e: {name: m for name, m, _ in fields})
    monkeypatch.setattr(guild_route, "_parse_float_fields", lambda f, fields, e: {name: m for name, m, _ in fields})
    monkeypatch.setattr(guild_route, "_parse_channel_field", lambda g, f, n, e: 0)

    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret")
    app.include_router(guild_route.router)

    @app.get("/seed")
    async def seed(request: Request):
        request.session["auth"] = True
        request.session["csrf_token"] = "csrf-test"
        return JSONResponse({"ok": True})

    client = TestClient(app)
    client.get("/seed")  # Auth setup

    # Test saving a custom color
    custom_color = "#ff0099"
    response = client.post(
        f"/guild/{guild_id}",
        data={
            "csrf_token": "csrf-test",
            "active_section": "sec-basico",
            "default_embed_color": custom_color,
            "prefix": "!", # Required field
            "language": "pt-BR", # Required field
        },
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True

    # Verify persistence
    saved = asyncio.run(get_guild_config(guild_id))
    assert saved.default_embed_color == custom_color

    # Test updating to another color
    new_color = "#123456"
    response = client.post(
        f"/guild/{guild_id}",
        data={
            "csrf_token": "csrf-test",
            "active_section": "sec-basico",
            "default_embed_color": new_color,
            "prefix": "!",
            "language": "pt-BR",
        },
        headers={"x-requested-with": "fetch", "accept": "application/json"},
    )
    assert response.status_code == 200

    saved = asyncio.run(get_guild_config(guild_id))
    assert saved.default_embed_color == new_color
