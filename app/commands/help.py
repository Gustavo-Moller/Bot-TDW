import discord

from app.bot_instance import bot
from app.commands.guard_helpers import get_ready_config
from app.utils import command_logger


@bot.tree.command(name="help", description="Mostrar menu de ajuda")
@command_logger("help")
async def help_command(interaction: discord.Interaction):
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    embed = _build_help_embed()
    await interaction.response.send_message(embed=embed, ephemeral=True)


def _build_help_embed() -> discord.Embed:
    embed = discord.Embed(
        title="Ajuda - Menu de Comandos",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.description = (
        "Campos com * sao obrigatorios. Use no canal de comandos configurado.\n"
        "Prefixo configurado no painel tambem funciona (ex: n!ban, n!kick, n!limpar)."
    )
    embed.add_field(
        name="Moderacao",
        value=(
            "**/ban** usuario* motivo* apagar_mensagens(0-7) - banir\n"
            "**/unban** usuario_id* motivo* - desbanir (ID ou @)\n"
            "**/kick** usuario* motivo* - expulsar\n"
            "**t-mutar** usuario* motivo* tempo(opc) - impedir de falar\n"
            "**/castigo** usuario* motivo* tempo(opc) - sem falar e sem escrever\n"
            "**/unmute** usuario* motivo(opc) - remover castigo/mute\n"
            "**/addcargo** usuario* cargo* motivo(opc) - adicionar cargo\n"
            "**/removercargo** usuario* cargo* motivo(opc) - remover cargo\n"
            "**/nuke** motivo(opc) - recriar canal\n"
            "**/setusername** nome* - alterar nome do bot\n"
            "**/setavatar** imagem* - alterar avatar do bot\n"
            "**/setbanner** imagem* - alterar banner do bot"
        ),
        inline=False,
    )
    embed.add_field(
        name="Mensagens",
        value=(
            "**/limpar** quantidade*(1-200) - apagar N mensagens\n"
            "**/purge** quantidade(opc) dias(opc) - apagar suas mensagens (tudo se vazio)\n"
            "**/limparall** - apagar todas as mensagens do canal (em lotes)"
        ),
        inline=False,
    )
    embed.add_field(
        name="Call / Voz",
        value=(
            "**/lock** canal(opc) - bloquear entrada na call\n"
            "**/unlok** canal(opc) - desbloquear entrada na call\n"
            "**/tempo-call** - seu tempo em call\n"
            "**/top-call** - top 5 tempo em call\n"
            "**/reset-call** usuario(opc) - resetar tempo em call\n"
            "Se nao informar canal, usa a call onde voce esta."
        ),
        inline=False,
    )
    embed.add_field(
        name="Utilidade",
        value=(
            "**/health** usar_db(opc) - status e latencia\n"
            "**/perfil** usuario(opc) - mostrar perfil\n"
            "**/rank** usuario(opc) - ver XP e nivel\n"
            "**/top-xp** - ranking de XP\n"
            "**/reset-xp** usuario(opc) - resetar XP"
        ),
        inline=False,
    )
    embed.add_field(
        name="Formatos",
        value=(
            "tempo: 10m, 2h, 1d\n"
            "usuario_id: apenas numeros (aceita <@id>)\n"
            "apagar_mensagens: 0-7 dias"
        ),
        inline=False,
    )
    embed.add_field(
        name="Permissoes",
        value=(
            "Moderacao exige permissao de moderar/banir/expulsar.\n"
            "Cargos exige permissao para gerenciar cargos.\n"
            "Lock/unlok exige permissao para gerenciar canais.\n"
            "Limpar exige gerenciar mensagens ou admin.\n"
            "Comandos respeitam hierarquia de cargos."
        ),
        inline=False,
    )
    return embed
