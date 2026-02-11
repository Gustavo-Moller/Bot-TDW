import asyncio
from dataclasses import dataclass, field

from app.events import members as members_events


@dataclass(eq=True, frozen=True)
class _Role:
    id: int


@dataclass
class _Member:
    id: int
    bot: bool = False
    roles: list = field(default_factory=list)
    guild: object = None


def _cfg(vip_ids=None, admin_role_ids=None):
    class _Cfg:
        pass

    cfg = _Cfg()
    cfg.vip_role_ids = vip_ids or []
    cfg.admin_role_ids = admin_role_ids or []
    return cfg


def test_vip_revoke_reason_when_user_becomes_admin():
    vip = _Role(100)
    admin = _Role(900)
    before = _Member(id=10, roles=[vip])
    after = _Member(id=10, roles=[admin])
    reason = members_events._vip_revoke_reason_on_role_update(
        before,
        after,
        _cfg(vip_ids=[100], admin_role_ids=[900]),
    )
    assert reason == "Usuario virou administrador"


def test_vip_revoke_reason_default():
    vip = _Role(100)
    other = _Role(200)
    before = _Member(id=10, roles=[vip])
    after = _Member(id=10, roles=[other])
    reason = members_events._vip_revoke_reason_on_role_update(
        before,
        after,
        _cfg(vip_ids=[100], admin_role_ids=[900]),
    )
    assert reason == "VIP removido/expirado"


def test_maybe_revoke_calls_benefits_without_extra_log(monkeypatch):
    vip = _Role(100)
    admin = _Role(900)
    before = _Member(id=99, roles=[vip], guild=object())
    after = _Member(id=99, roles=[admin], guild=object())
    calls = []

    async def _fake_revoke(guild, user_id, reason, guild_config=None, emit_log=True):
        calls.append((guild, user_id, reason, bool(emit_log)))
        return {"ok": True}

    monkeypatch.setattr(members_events, "revoke_vip_benefits", _fake_revoke)
    reason = asyncio.run(
        members_events._maybe_revoke_vip_benefits(
            before,
            after,
            _cfg(vip_ids=[100], admin_role_ids=[900]),
        )
    )
    assert reason == "Usuario virou administrador"
    assert len(calls) == 1
    assert calls[0][1] == 99
    assert calls[0][2] == "Usuario virou administrador"
    assert calls[0][3] is False
