from panel import dependencies


class _Req:
    def __init__(self, session: dict):
        self.session = session


def test_portal_admin_denied_when_admin_list_empty_and_bootstrap_disabled(monkeypatch):
    monkeypatch.setattr(
        dependencies,
        "_get_portal_lists",
        lambda: {"admin_discord_ids": [], "lifetime_discord_ids": []},
    )
    monkeypatch.setattr(dependencies.config, "PANEL_OPEN_ADMIN_BOOTSTRAP", False)
    req = _Req({"oauth_provider": "discord", "oauth_user": {"id": "10"}})
    assert dependencies._is_portal_admin(req) is False


def test_portal_admin_allowed_when_bootstrap_enabled(monkeypatch):
    monkeypatch.setattr(
        dependencies,
        "_get_portal_lists",
        lambda: {"admin_discord_ids": [], "lifetime_discord_ids": []},
    )
    monkeypatch.setattr(dependencies.config, "PANEL_OPEN_ADMIN_BOOTSTRAP", True)
    req = _Req({"oauth_provider": "discord", "oauth_user": {"id": "10"}})
    assert dependencies._is_portal_admin(req) is True


def test_portal_admin_checks_discord_id_against_store(monkeypatch):
    monkeypatch.setattr(
        dependencies,
        "_get_portal_lists",
        lambda: {"admin_discord_ids": ["42"], "lifetime_discord_ids": []},
    )
    monkeypatch.setattr(dependencies.config, "PANEL_OPEN_ADMIN_BOOTSTRAP", False)
    req_allowed = _Req({"oauth_provider": "discord", "oauth_user": {"id": "42"}})
    req_denied = _Req({"oauth_provider": "discord", "oauth_user": {"id": "99"}})
    assert dependencies._is_portal_admin(req_allowed) is True
    assert dependencies._is_portal_admin(req_denied) is False


def test_parse_discord_admin_guild_ids_ignores_invalid_values():
    req = _Req({"discord_admin_guilds": ["1", 2, None, "abc", "3"]})
    assert dependencies._parse_discord_admin_guild_ids(req) == {1, 2, 3}


def test_is_allowed_discord_respects_allow_list(monkeypatch):
    monkeypatch.setattr(dependencies.config, "PANEL_ALLOWED_DISCORD_IDS", ["100", "200"])
    assert dependencies._is_allowed_discord("100") is True
    assert dependencies._is_allowed_discord("999") is False


def test_guild_visible_without_tenancy_enforcement_uses_discord_admin_list(monkeypatch):
    monkeypatch.setattr(dependencies.config, "LICENSE_ENFORCE_TENANCY", False)
    req = _Req(
        {
            "oauth_provider": "discord",
            "oauth_user": {"id": "10"},
            "discord_admin_guilds": ["1", "2"],
        }
    )
    assert dependencies.is_guild_visible_for_request(req, 1) is True
    assert dependencies.is_guild_visible_for_request(req, 9) is False


def test_guild_visible_with_tenancy_for_owner(monkeypatch):
    monkeypatch.setattr(dependencies.config, "LICENSE_ENFORCE_TENANCY", True)
    monkeypatch.setattr(dependencies, "get_tenant_owner_sync", lambda guild_id: 10)
    monkeypatch.setattr(dependencies, "is_tenant_staff_sync", lambda guild_id, user_id: False)
    req = _Req(
        {
            "oauth_provider": "discord",
            "oauth_user": {"id": "10"},
            "discord_admin_guilds": [],
        }
    )
    assert dependencies.is_guild_visible_for_request(req, 777) is True


def test_guild_visible_with_tenancy_for_delegated_staff_requires_discord_admin(monkeypatch):
    monkeypatch.setattr(dependencies.config, "LICENSE_ENFORCE_TENANCY", True)
    monkeypatch.setattr(dependencies, "get_tenant_owner_sync", lambda guild_id: 99)
    monkeypatch.setattr(dependencies, "is_tenant_staff_sync", lambda guild_id, user_id: user_id == 10)
    req_ok = _Req(
        {
            "oauth_provider": "discord",
            "oauth_user": {"id": "10"},
            "discord_admin_guilds": ["555"],
        }
    )
    req_fail = _Req(
        {
            "oauth_provider": "discord",
            "oauth_user": {"id": "10"},
            "discord_admin_guilds": [],
        }
    )
    assert dependencies.is_guild_visible_for_request(req_ok, 555) is True
    assert dependencies.is_guild_visible_for_request(req_fail, 555) is False
