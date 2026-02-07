from panel.helpers import template_context


class _Req:
    def __init__(self, session: dict):
        self.session = session


def test_template_context_builds_discord_avatar_url_and_username():
    req = _Req(
        {
            "oauth_provider": "discord",
            "oauth_user": {
                "id": "123456789",
                "name": "ChamPas",
                "avatar": "abc123",
            },
        }
    )
    ctx = template_context(req)
    assert ctx["user"]["username"] == "ChamPas"
    assert (
        ctx["user"]["avatar"]
        == "https://cdn.discordapp.com/avatars/123456789/abc123.png?size=128"
    )


def test_template_context_keeps_full_avatar_url():
    req = _Req(
        {
            "oauth_provider": "discord",
            "oauth_user": {
                "id": "1",
                "username": "User",
                "avatar": "https://cdn.example/avatar.png",
            },
        }
    )
    ctx = template_context(req)
    assert ctx["user"]["avatar"] == "https://cdn.example/avatar.png"
