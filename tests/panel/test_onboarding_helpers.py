import pytest

from panel.routes import onboarding as onboarding_route
from panel.routes.onboarding import (
    _clamp_step,
    _channel_send_permissions_ok,
    _merge_enabled_modules,
    _parse_discord_user_id,
)


def test_clamp_step_bounds() -> None:
    assert _clamp_step(0) == 1
    assert _clamp_step(1) == 1
    assert _clamp_step(3) == 3
    assert _clamp_step(99) == 4
    assert _clamp_step("x") == 1


def test_merge_enabled_modules_toggles_core_modules() -> None:
    merged = _merge_enabled_modules(
        ["moderation", "logs"],
        enable_support=True,
        enable_verification=False,
        enable_xp=True,
    )
    assert "support" in merged
    assert "xp" in merged
    assert "instagram_verification" not in merged
    assert "moderation" in merged
    assert "logs" in merged


def test_parse_discord_user_id_supports_raw_and_mention() -> None:
    assert _parse_discord_user_id("123456") == 123456
    assert _parse_discord_user_id("<@123456>") == 123456
    assert _parse_discord_user_id("<@!123456>") == 123456
    assert _parse_discord_user_id("abc") == 0


class _FakePerms:
    def __init__(self, *, view_channel: bool, send_messages: bool) -> None:
        self.view_channel = view_channel
        self.send_messages = send_messages


class _FakeGuild:
    def __init__(self) -> None:
        self.id = 1
        self.me = object()
        self._channels: dict[int, object] = {}

    def get_channel(self, channel_id: int):
        return self._channels.get(int(channel_id))

    def get_member(self, _member_id: int):
        return self.me


class _FakeChannel:
    def __init__(self, guild: _FakeGuild, perms: _FakePerms) -> None:
        self.guild = guild
        self._perms = perms

    def permissions_for(self, _member: object):
        return self._perms


def test_channel_send_permissions_ok() -> None:
    guild = _FakeGuild()
    ok_channel = _FakeChannel(guild, _FakePerms(view_channel=True, send_messages=True))
    fail_channel = _FakeChannel(guild, _FakePerms(view_channel=True, send_messages=False))
    assert _channel_send_permissions_ok(ok_channel) is True
    assert _channel_send_permissions_ok(fail_channel) is False
    assert _channel_send_permissions_ok(None) is False


@pytest.mark.anyio
async def test_build_deploy_checks_happy_path(monkeypatch) -> None:
    guild = _FakeGuild()
    guild._channels[10] = _FakeChannel(guild, _FakePerms(view_channel=True, send_messages=True))
    guild._channels[20] = _FakeChannel(guild, _FakePerms(view_channel=True, send_messages=True))
    config_obj = type(
        "Cfg",
        (),
        {"support_form_channel_id": 10, "insta_verification_form_channel_id": 20},
    )()

    monkeypatch.setattr(onboarding_route.database, "fetchone", lambda _sql: {"ok": 1})
    monkeypatch.setattr(onboarding_route.config, "MP_ACCESS_TOKEN", "tok_test")
    monkeypatch.setattr(onboarding_route.config, "MP_WEBHOOK_SECRET", "sec_test")
    monkeypatch.setattr(onboarding_route.config, "MP_WEBHOOK_URL", "https://example.com/webhook")
    monkeypatch.setattr(onboarding_route.config, "MP_ENV", "prod")
    monkeypatch.setattr(
        onboarding_route,
        "resolve_vip_payment_gateway",
        lambda _gid: _async_return(
            {
                "access_token": "tok_test",
                "webhook_secret": "sec_test",
                "webhook_url": "https://example.com/webhook",
                "source": "guild",
            }
        ),
    )
    monkeypatch.setattr(
        onboarding_route,
        "get_vip_payment_settings",
        lambda _gid: _async_return({"mp_enabled": True, "vip_purchase_channel_id": 10}),
    )
    monkeypatch.setattr(onboarding_route, "get_tenant_owner_sync", lambda _gid: 123)

    checks = await onboarding_route._build_deploy_checks(guild, config_obj)
    assert checks["database"]["ok"] is True
    assert checks["mp_env"]["ok"] is True
    assert checks["mp_guild"]["ok"] is True
    assert checks["support_form_permission"]["ok"] is True
    assert checks["verification_form_permission"]["ok"] is True
    assert checks["tenant_owner"]["ok"] is True


async def _async_return(value):
    return value
