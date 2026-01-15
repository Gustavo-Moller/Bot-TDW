import discord

from app.bot_instance import bot
from app.discord_helpers import LOGS_MENSAGENS, ensure_log_channel
from app.utils import user_tag


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    if before.guild is None:
        return
    if before.author.bot:
        return
    if before.content == after.content:
        return
    channel_logs = await ensure_log_channel(before.guild, LOGS_MENSAGENS)
    if channel_logs is None:
        return
    embed = discord.Embed(
        title="Mensagem atualizada",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=f"{before.author.mention} ({user_tag(before.author)})", inline=False)
    embed.add_field(name="Canal:", value=before.channel.mention, inline=False)
    embed.add_field(name="Antiga:", value=before.content or "Sem conteudo", inline=False)
    embed.add_field(name="Nova:", value=after.content or "Sem conteudo", inline=False)
    await channel_logs.send(embed=embed)


@bot.event
async def on_message_delete(message: discord.Message):
    if message.guild is None:
        return
    if message.author and message.author.bot:
        return
    channel_logs = await ensure_log_channel(message.guild, LOGS_MENSAGENS)
    if channel_logs is None:
        return
    author_text = "Desconhecido"
    if message.author:
        author_text = f"{message.author.mention} ({user_tag(message.author)})"
    content = message.content or "Sem conteudo"
    attachment_urls = [att.url for att in message.attachments] if message.attachments else []
    embed = discord.Embed(
        title="Mensagem apagada",
        color=discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=author_text, inline=False)
    embed.add_field(name="Canal:", value=message.channel.mention, inline=False)
    embed.add_field(name="Conteudo:", value=content, inline=False)
    if attachment_urls:
        embed.add_field(name="Anexos:", value="\n".join(attachment_urls), inline=False)
        if content == "Sem conteudo":
            embed.set_image(url=attachment_urls[0])
    await channel_logs.send(embed=embed)
