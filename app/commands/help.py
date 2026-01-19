import discord

from app.bot_instance import bot
from app.discord_helpers import ensure_command_channel
from app.utils import command_logger, ensure_module_enabled, get_guild_config_for_interaction


@bot.tree.command(name="help", description="Mostrar menu de ajuda")
@command_logger("help")
async def help_command(interaction: discord.Interaction):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "utilities", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    embed = discord.Embed(
        title="Ajuda - Menu de Comandos",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.description = "Campos com * sao obrigatorios. Use no canal de comandos configurado."
    embed.add_field(
        name="Moderacao",
        value=(
            "**/ban** usuario* motivo* apagar_mensagens(0-7) - banir\n"
            "**/unban** usuario_id* motivo* - desbanir (ID ou @)\n"
            "**/kick** usuario* motivo* - expulsar\n"
            "**/mutar** usuario* motivo* tempo(opc) - impedir de falar\n"
            "**/castigo** usuario* motivo* tempo(opc) - sem falar e sem escrever\n"
            "**/unmute** usuario* motivo(opc) - remover castigo/mute\n"
            "**/addcargo** usuario* cargo* motivo(opc) - adicionar cargo\n"
            "**/removercargo** usuario* cargo* motivo(opc) - remover cargo\n"
            "**/nuke** motivo(opc) - recriar canal"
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
            "Se nao informar canal, usa a call onde voce esta."
        ),
        inline=False,
    )
    embed.add_field(
        name="Utilidade",
        value=(
            "**/health** usar_db(opc) - status e latencia\n"
            "**/perfil** usuario(opc) - mostrar perfil"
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
    await interaction.response.send_message(embed=embed, ephemeral=True)
