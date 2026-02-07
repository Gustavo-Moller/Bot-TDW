import asyncio
from types import SimpleNamespace

import discord

from app.commands import help as help_module


class _DummyResponse:
    def __init__(self):
        self.sent_messages = []

    def is_done(self) -> bool:
        return False

    async def send_message(self, content: str, ephemeral: bool = False):
        self.sent_messages.append((content, ephemeral))


class _DummyInteraction:
    def __init__(self, user_id: int):
        self.user = SimpleNamespace(id=user_id)
        self.response = _DummyResponse()


def test_build_help_pages_contains_footer_and_categories():
    cfg = SimpleNamespace(prefix="!", slash_enabled_commands=["help", "ban"])
    pages = help_module._build_help_pages(cfg)
    assert len(pages) >= 2
    assert isinstance(pages[0], discord.Embed)
    assert pages[0].footer.text == f"Pagina 1/{len(pages)}"
    assert pages[-1].footer.text == f"Pagina {len(pages)}/{len(pages)}"
    assert pages[0].title and pages[0].title.startswith("Ajuda - ")


def test_help_select_view_navigation_limits_do_not_overflow():
    async def _run():
        pages = [
            discord.Embed(title="P1"),
            discord.Embed(title="P2"),
            discord.Embed(title="P3"),
        ]
        view = help_module.HelpSelectView(author_id=10, embeds=pages, timeout=60)

        assert len(view.category_select.options) == 3
        assert view.category_select.disabled is False

        view._set_page(-1)
        assert view.page_index == 0
        assert view.category_select.options[0].default is True

        view._set_page(99)
        assert view.page_index == 2
        assert view.category_select.options[2].default is True

    asyncio.run(_run())


def test_help_select_view_blocks_other_user_interactions():
    async def _run():
        pages = [discord.Embed(title="P1"), discord.Embed(title="P2")]
        view = help_module.HelpSelectView(author_id=10, embeds=pages, timeout=60)
        interaction = _DummyInteraction(user_id=11)

        allowed = await view.interaction_check(interaction)

        assert allowed is False
        assert interaction.response.sent_messages
        assert "Somente quem executou" in interaction.response.sent_messages[0][0]

    asyncio.run(_run())
