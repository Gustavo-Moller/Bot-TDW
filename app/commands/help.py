import discord
from discord import app_commands

from app.bot_instance import bot
from app.utils import command_logger


@bot.tree.command(name="help", description="Mostrar menu de ajuda")
@command_logger("help")
async def help_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Ajuda - Menu de Comandos",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.description = "Campos com * sao obrigatorios. Use no canal de comandos configurado."
    embed.add_field(
        name="Moderacao",
        value=(
            "/ban usuario* motivo* apagar_mensagens(0-7) - banir\n"
            "/unban usuario_id* motivo* - desbanir (ID ou @)\n"
            "/kick usuario* motivo* - expulsar\n"
            "/mutar usuario* motivo* tempo(opc) - mutar voz\n"
            "/castigo usuario* motivo* tempo(opc) - sem falar/sem escrever\n"
            "/unmute usuario* motivo(opc) - remover castigo/mute"
        ),
        inline=False,
    )
    embed.add_field(
        name="Mensagens",
        value=(
            "/limpar quantidade*(1-200) - apaga N mensagens\n"
            "/limparall - apaga todas as mensagens do canal (em lotes)"
        ),
        inline=False,
    )
    embed.add_field(
        name="Call / Voz",
        value=(
            "/lock canal(opc) - bloqueia entrada na call\n"
            "/unlok canal(opc) - libera entrada na call\n"
            "/tempo-call - seu tempo em call\n"
            "/top-call - top 5 tempo em call\n"
            "Se nao informar canal, usa a call onde voce esta."
        ),
        inline=False,
    )
    embed.add_field(
        name="Utilidade",
        value="/health usar_db(opc) - status e latencia",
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
            "Lock/unlok exige gerenciar canais.\n"
            "Limpar exige gerenciar mensagens ou admin.\n"
            "Comandos respeitam hierarquia de cargos."
        ),
        inline=False,
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)
