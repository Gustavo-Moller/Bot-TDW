from panel.routes.dashboard import _asset_url, _guild_card


class _Asset:
    def __init__(self, url: str):
        self.url = url


class _Guild:
    id = 123
    name = "Guild Test"
    member_count = 42
    icon = _Asset("https://cdn.test/icon.png")
    banner = _Asset("https://cdn.test/banner.png")
    splash = None
    discovery_splash = None


def test_asset_url_handles_none():
    assert _asset_url(None) == ""


def test_guild_card_extracts_urls():
    card = _guild_card(_Guild())
    assert card["id"] == 123
    assert card["name"] == "Guild Test"
    assert card["icon_url"] == "https://cdn.test/icon.png"
    assert card["banner_url"] == "https://cdn.test/banner.png"
