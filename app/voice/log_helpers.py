import time

import discord

from app.utils import get_inviter_text, user_tag

_voice_log_recent: dict[tuple[int, int, str, int, int], float] = {}


def _channel_label(channel: discord.abc.GuildChannel | None) -> str:
    return channel.mention if channel else "Nenhum"


def _category_label(channel: discord.abc.GuildChannel | None) -> str:
    return channel.category.name if channel and channel.category else "Sem categoria"


def voice_context(before: discord.VoiceState, after: discord.VoiceState):
    before_channel = before.channel
    after_channel = after.channel
    before_name = _channel_label(before_channel)
    after_name = _channel_label(after_channel)
    before_cat = _category_label(before_channel)
    after_cat = _category_label(after_channel)
    before_id = before_channel.id if before_channel else 0
    after_id = after_channel.id if after_channel else 0
    return before_name, after_name, before_cat, after_cat, before_id, after_id


def voice_action_config(before: discord.VoiceState, after: discord.VoiceState):
    if before.channel and not after.channel:
        return "Saiu do canal", "Voice: saiu do canal", discord.Color.red(), discord.AuditLogAction.member_disconnect
    if not before.channel and after.channel:
        return "Entrou no canal", "Voice: entrou no canal", discord.Color.green(), None
    if before.channel and after.channel and before.channel.id != after.channel.id:
        return "Mudou de canal", "Voice: mudou de canal", discord.Color.orange(), discord.AuditLogAction.member_move
    return None, None, None, None


def should_log_voice_event(
    guild_id: int, member_id: int, action: str, before_id: int, after_id: int
) -> bool:
    dedupe_key = (guild_id, member_id, action, before_id, after_id)
    now = time.time()
    last_time = _voice_log_recent.get(dedupe_key, 0.0)
    if now - last_time < 3:
        return False
    _voice_log_recent[dedupe_key] = now
    return True


def _voice_action_description(
    action: str, member: discord.Member, moderator: discord.User | None
) -> str:
    if moderator:
        if action == "Movido de canal":
            return f"{get_inviter_text(moderator)} moveu um membro de canal."
        if action == "Desconectado do canal":
            return f"{get_inviter_text(moderator)} desconectou um membro do canal."
    return f"{action} - **{member.display_name}**"


def voice_embed(
    action: str,
    title: str,
    color: discord.Color,
    member: discord.Member,
    moderator: discord.User | None,
    before_name: str,
    after_name: str,
    before_cat: str,
    after_cat: str,
):
    embed = discord.Embed(title=title, color=color, timestamp=discord.utils.utcnow())
    embed.description = _voice_action_description(action, member, moderator)
    if not moderator:
        embed.add_field(name="Membro", value=f"{member.mention} ({user_tag(member)})", inline=False)
    embed.add_field(name="Antes", value=f"{before_name}\nCategoria: {before_cat}", inline=True)
    embed.add_field(name="Depois", value=f"{after_name}\nCategoria: {after_cat}", inline=True)
    if moderator:
        embed.add_field(name="Moderador", value=get_inviter_text(moderator), inline=False)
    return embed
