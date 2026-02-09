import app.utils as utils


class _FakeGuild:
    def __init__(self, existing_ids):
        self._existing_ids = set(existing_ids)

    def get_role(self, role_id: int):
        if role_id in self._existing_ids:
            return _FakeRole(role_id, f"role-{role_id}", self)
        return None


class _FakeRole:
    def __init__(self, role_id: int, name: str, guild: _FakeGuild, *, default: bool = False):
        self.id = role_id
        self.name = name
        self.guild = guild
        self.mention = f"<@&{role_id}>"
        self._default = default

    def is_default(self) -> bool:
        return self._default


def test_format_roles_uses_fallback_for_removed_roles() -> None:
    guild = _FakeGuild(existing_ids=set())
    removed_role = _FakeRole(123, "RoleX", guild)

    assert utils.format_roles([removed_role]) == "@RoleX (removido)"


def test_format_roles_keeps_mention_for_existing_roles() -> None:
    guild = _FakeGuild(existing_ids={456})
    role = _FakeRole(456, "RoleY", guild)

    assert utils.format_roles([role]) == "<@&456>"
