"""Help command with select-based paginated embeds."""

from typing import Optional, Set

import discord

import config
from app.bot_instance import bot
from app.commands.guard_helpers import get_ready_config
from app.utils import command_logger
from db.models import GuildConfig


class HelpSelectView(discord.ui.View):
    def __init__(self, author_id: int, embeds: list[discord.Embed], timeout: float | None = None):
        super().__init__(timeout=timeout)
        self.author_id = int(author_id)
        self.embeds = embeds
        self.page_index = 0
        self.message: discord.Message | None = None
        self._sync_select()

    def _sync_select(self) -> None:
        options: list[discord.SelectOption] = []
        for idx, embed in enumerate(self.embeds[:25]):
            title = str(getattr(embed, "title", "") or f"Pagina {idx + 1}")
            label = title.replace("Ajuda - ", "", 1)[:100]
            options.append(
                discord.SelectOption(
                    label=label or f"Pagina {idx + 1}",
                    value=str(idx),
                    default=(idx == self.page_index),
                )
            )
        self.category_select.options = options
        self.category_select.disabled = len(options) <= 1

    def _set_page(self, index: int) -> None:
        if not self.embeds or not self.category_select.options:
            self.page_index = 0
            self._sync_select()
            return
        max_page = min(len(self.embeds), len(self.category_select.options)) - 1
        self.page_index = max(0, min(index, max_page))
        self._sync_select()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if int(getattr(interaction.user, "id", 0)) == self.author_id:
            return True
        try:
            if interaction.response.is_done():
                await interaction.followup.send(
                    "Somente quem executou `/help` pode usar este menu.",
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    "Somente quem executou `/help` pode usar este menu.",
                    ephemeral=True,
                )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass
        return False

    async def _safe_edit(self, interaction: discord.Interaction) -> None:
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(
                    embed=self.embeds[self.page_index],
                    view=self,
                )
            else:
                await interaction.response.edit_message(
                    embed=self.embeds[self.page_index],
                    view=self,
                )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass

    @discord.ui.select(placeholder="Escolha uma categoria", options=[])
    async def category_select(
        self,
        interaction: discord.Interaction,
        select: discord.ui.Select,
    ) -> None:
        try:
            index = int((select.values or ["0"])[0])
        except (TypeError, ValueError):
            index = 0
        self._set_page(index)
        await self._safe_edit(interaction)

    @discord.ui.button(label="Fechar", style=discord.ButtonStyle.danger)
    async def close_button(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.stop()
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(
                    content="Ajuda fechada.",
                    embed=None,
                    view=None,
                )
            else:
                await interaction.response.edit_message(
                    content="Ajuda fechada.",
                    embed=None,
                    view=None,
                )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass

    async def on_timeout(self) -> None:
        for child in self.children:
            if isinstance(child, (discord.ui.Button, discord.ui.Select)):
                child.disabled = True
        if not self.message:
            return
        try:
            await self.message.edit(view=self)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass


@bot.tree.command(name="help", description="Mostrar menu de ajuda")
@command_logger("help")
async def help_command(interaction: discord.Interaction) -> None:
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    embeds = _build_help_pages(guild_config)
    if len(embeds) <= 1:
        await interaction.response.send_message(embed=embeds[0], ephemeral=True)
        return

    view = HelpSelectView(interaction.user.id, embeds, timeout=None)
    await interaction.response.send_message(embed=embeds[0], view=view, ephemeral=True)
    try:
        view.message = await interaction.original_response()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        view.message = None


def _prefix_text(guild_config: Optional[GuildConfig]) -> str:
    return str(getattr(guild_config, "prefix", "") or config.DEFAULT_PREFIX or "!").strip() or "!"


def _slash_enabled_set(guild_config: Optional[GuildConfig]) -> Set[str]:
    values = getattr(guild_config, "slash_enabled_commands", []) or []
    names = {str(name).strip().lower() for name in values if str(name).strip()}
    if "unlok" in names and "unlock" not in names:
        names.add("unlock")
    return names


def _command_label(name: str, prefix: str, slash_enabled: Set[str]) -> str:
    if name.lower() in slash_enabled:
        return f"`/{name}` ou `{prefix}{name}`"
    return f"`{prefix}{name}`"


def _help_sections(prefix: str, slash_enabled: Set[str]) -> list[tuple[str, str]]:
    return [
        (
            "Moderacao",
            (
                f"{_command_label('ban', prefix, slash_enabled)} usuario* motivo* apagar_mensagens(0-7)\n"
                f"{_command_label('unban', prefix, slash_enabled)} usuario_id* motivo*\n"
                f"{_command_label('kick', prefix, slash_enabled)} usuario* motivo*\n"
                f"{_command_label('castigo', prefix, slash_enabled)} usuario* motivo* tempo(opc)\n"
                f"{_command_label('unmute', prefix, slash_enabled)} usuario* motivo(opc)\n"
                f"{_command_label('addcargo', prefix, slash_enabled)} usuario* cargo* motivo(opc)\n"
                f"{_command_label('removercargo', prefix, slash_enabled)} usuario* cargo* motivo(opc)\n"
                f"{_command_label('warn', prefix, slash_enabled)} usuario* motivo*\n"
                f"{_command_label('warns', prefix, slash_enabled)} usuario*\n"
                f"{_command_label('unwarn', prefix, slash_enabled)} warn_id*\n"
                f"{_command_label('clearwarns', prefix, slash_enabled)} usuario*\n"
                f"{_command_label('setusername', prefix, slash_enabled)} nome*\n"
                f"{_command_label('setavatar', prefix, slash_enabled)} imagem*\n"
                f"{_command_label('setbanner', prefix, slash_enabled)} imagem*"
            ),
        ),
        (
            "Mensagens",
            (
                f"{_command_label('limpar', prefix, slash_enabled)} quantidade*(1-200)\n"
                f"{_command_label('purge', prefix, slash_enabled)} quantidade(opc) dias(opc)\n"
                f"{_command_label('limparall', prefix, slash_enabled)}\n"
                f"{_command_label('nuke', prefix, slash_enabled)} motivo(opc)"
            ),
        ),
        (
            "Call / Voz",
            (
                f"{_command_label('lock', prefix, slash_enabled)} canal(opc)\n"
                f"{_command_label('unlock', prefix, slash_enabled)} canal(opc)\n"
                f"{_command_label('tempo-call', prefix, slash_enabled)}\n"
                f"{_command_label('top-call', prefix, slash_enabled)}\n"
                f"{_command_label('reset-call', prefix, slash_enabled)} usuario(opc)\n"
                "Se nao informar canal, usa a call onde voce esta."
            ),
        ),
        (
            "Utilidade",
            (
                f"{_command_label('help', prefix, slash_enabled)}\n"
                f"{_command_label('health', prefix, slash_enabled)} usar_db(opc)\n"
                f"{_command_label('perfil', prefix, slash_enabled)} usuario(opc)\n"
                f"{_command_label('rank', prefix, slash_enabled)} usuario(opc)\n"
                f"{_command_label('top-xp', prefix, slash_enabled)}\n"
                f"{_command_label('reset-xp', prefix, slash_enabled)} usuario(opc)"
            ),
        ),
        (
            "Sugestoes",
            (
                f"{_command_label('sugestao', prefix, slash_enabled)} texto*\n"
                f"{_command_label('sugestao-status', prefix, slash_enabled)} id* status*"
            ),
        ),
        (
            "Sorteios",
            (
                f"{_command_label('sorteio', prefix, slash_enabled)} premio* duracao* canal* vencedores(opc)\n"
                f"{_command_label('reroll', prefix, slash_enabled)} id_sorteio*\n"
                f"{_command_label('cancelar-sorteio', prefix, slash_enabled)} id_sorteio*"
            ),
        ),
        (
            "Backup",
            (
                f"{_command_label('export', prefix, slash_enabled)}\n"
                f"{_command_label('import', prefix, slash_enabled)} arquivo_json*"
            ),
        ),
        (
            "Formatos",
            (
                "tempo: 10m, 2h, 1d\n"
                "usuario_id: apenas numeros (aceita <@id>)\n"
                "apagar_mensagens: 0-7 dias"
            ),
        ),
        (
            "Permissoes",
            (
                "Moderacao exige permissao de moderar/banir/expulsar.\n"
                "Cargos exige permissao para gerenciar cargos.\n"
                "Lock/unlock exige permissao para gerenciar canais.\n"
                "Limpar exige gerenciar mensagens ou admin.\n"
                "Comandos respeitam hierarquia de cargos."
            ),
        ),
    ]


def _build_help_pages(guild_config: Optional[GuildConfig] = None) -> list[discord.Embed]:
    prefix = _prefix_text(guild_config)
    slash_enabled = _slash_enabled_set(guild_config)
    slash_summary = ", ".join(f"/{name}" for name in sorted(slash_enabled)) or "nenhum"
    sections = _help_sections(prefix, slash_enabled)
    total = max(1, len(sections))
    pages: list[discord.Embed] = []

    for idx, (section_title, section_value) in enumerate(sections, start=1):
        embed = discord.Embed(
            title=f"Ajuda - {section_title}",
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )
        embed.description = (
            f"Prefixo atual: `{prefix}`\n"
            f"Slash ativos neste servidor: {slash_summary}\n"
            "Os demais comandos funcionam apenas por prefixo."
        )
        embed.add_field(name=section_title, value=section_value, inline=False)
        embed.set_footer(text=f"Pagina {idx}/{total}")
        pages.append(embed)

    if pages:
        return pages

    empty_embed = discord.Embed(
        title="Ajuda",
        description="Nenhum comando disponivel.",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    empty_embed.set_footer(text="Pagina 1/1")
    return [empty_embed]


def _build_help_embed(guild_config: Optional[GuildConfig] = None) -> discord.Embed:
    return _build_help_pages(guild_config)[0]
