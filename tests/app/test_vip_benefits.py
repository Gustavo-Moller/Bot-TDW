import asyncio
from types import SimpleNamespace

from app.events import members as members_event
from app.vip import benefits as vip_benefits


class _FakeRole:
    def __init__(self, role_id: int, name: str | None = None):
        self.id = role_id
        self.name = name or f"role-{role_id}"
        self.deleted = False

    async def delete(self, reason: str | None = None):
        self.deleted = True


class _FakeChannel:
    def __init__(self, channel_id: int):
        self.id = channel_id
        self.deleted = False

    async def delete(self, reason: str | None = None):
        self.deleted = True


class _FakeMember:
    def __init__(self, member_id: int, roles: list[_FakeRole]):
        self.id = member_id
        self.roles = list(roles)
        self.bot = False

    async def remove_roles(self, *roles, reason: str | None = None):
        remove_ids = {role.id for role in roles}
        self.roles = [role for role in self.roles if role.id not in remove_ids]

    async def add_roles(self, *roles, reason: str | None = None):
        known = {role.id for role in self.roles}
        for role in roles:
            if role.id not in known:
                self.roles.append(role)
                known.add(role.id)


class _FakeGuild:
    def __init__(self, guild_id: int, member, roles: dict[int, _FakeRole], channels: dict[int, _FakeChannel]):
        self.id = guild_id
        self._member = member
        self._roles = roles
        self._channels = channels

    def get_member(self, member_id: int):
        return self._member if self._member and self._member.id == int(member_id) else None

    def get_role(self, role_id: int):
        return self._roles.get(int(role_id))

    def get_channel(self, channel_id: int):
        return self._channels.get(int(channel_id))


def test_revoke_vip_benefits_removes_role_and_call(monkeypatch):
    vip_role = _FakeRole(101)
    custom_role = _FakeRole(202)
    member = _FakeMember(10, [vip_role])
    call = _FakeChannel(303)
    guild = _FakeGuild(1, member, {202: custom_role}, {303: call})
    cfg = SimpleNamespace(vip_role_ids=[101], shawty_role_id=0)

    async def _no_log(*_args, **_kwargs):
        return None

    monkeypatch.setattr(vip_benefits, "_log_vip_revoke", _no_log)
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_call", lambda *_: asyncio.sleep(0, result=303))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_call", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_custom_role", lambda *_: asyncio.sleep(0, result=202))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_custom_role", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "list_shawty_targets", lambda *_: asyncio.sleep(0, result=[]))
    monkeypatch.setattr(vip_benefits.repositories, "clear_shawty_targets", lambda *_: asyncio.sleep(0))

    result = asyncio.run(vip_benefits.revoke_vip_benefits(guild, 10, "expirado", guild_config=cfg))

    assert result["ok"] is True
    assert vip_role not in member.roles
    assert custom_role.deleted is True
    assert call.deleted is True


def test_revoke_vip_benefits_is_idempotent_when_role_already_removed(monkeypatch):
    member = _FakeMember(10, [])
    guild = _FakeGuild(1, member, {}, {})
    cfg = SimpleNamespace(vip_role_ids=[101], shawty_role_id=0)

    async def _no_log(*_args, **_kwargs):
        return None

    monkeypatch.setattr(vip_benefits, "_log_vip_revoke", _no_log)
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_call", lambda *_: asyncio.sleep(0, result=None))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_call", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_custom_role", lambda *_: asyncio.sleep(0, result=999))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_custom_role", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "list_shawty_targets", lambda *_: asyncio.sleep(0, result=[]))
    monkeypatch.setattr(vip_benefits.repositories, "clear_shawty_targets", lambda *_: asyncio.sleep(0))

    result = asyncio.run(vip_benefits.revoke_vip_benefits(guild, 10, "manual", guild_config=cfg))

    assert result["ok"] is True
    assert "cargo_vip_custom_ausente" in result["actions"]


def test_revoke_vip_benefits_is_idempotent_when_call_missing(monkeypatch):
    member = _FakeMember(10, [])
    guild = _FakeGuild(1, member, {}, {})
    cfg = SimpleNamespace(vip_role_ids=[101], shawty_role_id=0)

    async def _no_log(*_args, **_kwargs):
        return None

    monkeypatch.setattr(vip_benefits, "_log_vip_revoke", _no_log)
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_call", lambda *_: asyncio.sleep(0, result=555))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_call", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_custom_role", lambda *_: asyncio.sleep(0, result=None))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_custom_role", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "list_shawty_targets", lambda *_: asyncio.sleep(0, result=[]))
    monkeypatch.setattr(vip_benefits.repositories, "clear_shawty_targets", lambda *_: asyncio.sleep(0))

    result = asyncio.run(vip_benefits.revoke_vip_benefits(guild, 10, "expirado", guild_config=cfg))

    assert result["ok"] is True
    assert "call_vip_ausente" in result["actions"]


def test_member_update_triggers_vip_revoke_on_vip_loss(monkeypatch):
    calls = []
    guild = SimpleNamespace(id=1)
    before = SimpleNamespace(bot=False, id=10, guild=guild, roles=[SimpleNamespace(id=101)])
    after = SimpleNamespace(bot=False, id=10, guild=guild, roles=[SimpleNamespace(id=777)])
    cfg = SimpleNamespace(vip_role_ids=[101])

    async def _fake_revoke(guild_obj, user_id, reason, guild_config=None, emit_log=True):
        calls.append((guild_obj.id, user_id, reason, guild_config, emit_log))
        return {"ok": True}

    monkeypatch.setattr(members_event, "revoke_vip_benefits", _fake_revoke)

    asyncio.run(members_event._maybe_revoke_vip_benefits(before, after, cfg))

    assert calls
    assert calls[0][0] == 1
    assert calls[0][1] == 10
    assert "expirado" in calls[0][2]
    assert calls[0][4] is False


def test_split_vip_roles_routes_vip_roles_to_vip_log_group():
    vip_role = SimpleNamespace(id=101)
    normal_role = SimpleNamespace(id=202)
    vip_ids = {101}

    vip_roles, common_roles = members_event._split_vip_roles([vip_role, normal_role], vip_ids)

    assert vip_roles == [vip_role]
    assert common_roles == [normal_role]


def test_vip_role_id_set_includes_custom_vip_roles(monkeypatch):
    cfg = SimpleNamespace(vip_role_ids=[101])
    monkeypatch.setattr(
        members_event.repositories,
        "list_vip_custom_role_ids",
        lambda *_: asyncio.sleep(0, result=[202, 303]),
    )

    role_ids = asyncio.run(members_event._vip_role_id_set(1, cfg))

    assert role_ids == {101, 202, 303}


def test_reconcile_vip_benefits_preserves_allowed_call_and_shawty(monkeypatch):
    vip_old = _FakeRole(101)
    vip_new = _FakeRole(102)
    member = _FakeMember(10, [vip_old])
    shawty_role = _FakeRole(501)
    target = _FakeMember(20, [shawty_role])
    guild = _FakeGuild(1, member, {101: vip_old, 102: vip_new, 501: shawty_role}, {303: _FakeChannel(303)})
    guild._target = target
    guild.get_member = lambda member_id: member if int(member_id) == 10 else (target if int(member_id) == 20 else None)
    cfg = SimpleNamespace(
        vip_role_ids=[101, 102],
        shawty_role_id=501,
        vip_settings={
            "101": {"call_category_id": 111, "allow_shawty": True, "shawty_limit": 2},
            "102": {"call_category_id": 222, "allow_shawty": True, "shawty_limit": 2},
        },
    )

    async def _no_log(*_args, **_kwargs):
        return None

    monkeypatch.setattr(vip_benefits, "_log_vip_reconcile", _no_log)
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_call", lambda *_: asyncio.sleep(0, result=303))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_call", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "list_shawty_targets", lambda *_: asyncio.sleep(0, result=[20]))
    monkeypatch.setattr(vip_benefits.repositories, "remove_shawty_target", lambda *_: asyncio.sleep(0))

    result = asyncio.run(vip_benefits.reconcile_vip_benefits(guild, 10, 101, 102, cfg))

    assert result["ok"] is True
    assert any(action == "call_vip_mantida" for action in result["actions"])
    assert any(action == "shawty_mantido" for action in result["actions"])
    member_role_ids = {role.id for role in member.roles}
    assert 102 in member_role_ids
    assert 101 not in member_role_ids


def test_reconcile_vip_benefits_removes_incompatible_resources(monkeypatch):
    vip_old = _FakeRole(201)
    vip_new = _FakeRole(202)
    member = _FakeMember(11, [vip_old])
    shawty_role = _FakeRole(601)
    target = _FakeMember(21, [shawty_role])
    call = _FakeChannel(404)
    guild = _FakeGuild(2, member, {201: vip_old, 202: vip_new, 601: shawty_role}, {404: call})
    guild._target = target
    guild.get_member = lambda member_id: member if int(member_id) == 11 else (target if int(member_id) == 21 else None)
    cfg = SimpleNamespace(
        vip_role_ids=[201, 202],
        shawty_role_id=601,
        vip_settings={
            "201": {"call_category_id": 111, "allow_shawty": True, "shawty_limit": 2},
            "202": {"call_category_id": 0, "allow_shawty": False, "shawty_limit": 0},
        },
    )
    removed_targets = []

    async def _no_log(*_args, **_kwargs):
        return None

    async def _remove_target(*_args):
        removed_targets.append(True)

    monkeypatch.setattr(vip_benefits, "_log_vip_reconcile", _no_log)
    monkeypatch.setattr(vip_benefits.repositories, "get_vip_call", lambda *_: asyncio.sleep(0, result=404))
    monkeypatch.setattr(vip_benefits.repositories, "clear_vip_call", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(vip_benefits.repositories, "list_shawty_targets", lambda *_: asyncio.sleep(0, result=[21]))
    monkeypatch.setattr(vip_benefits.repositories, "remove_shawty_target", _remove_target)

    result = asyncio.run(vip_benefits.reconcile_vip_benefits(guild, 11, 201, 202, cfg))

    assert result["ok"] is True
    assert call.deleted is True
    assert removed_targets
    assert shawty_role not in target.roles
