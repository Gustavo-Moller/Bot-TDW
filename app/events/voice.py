import discord

from app.bot_instance import bot
from app.discord_helpers import LOGS_MUTE, apply_punishment_overwrites, ensure_log_channel, get_cached_punishment_role
from app.utils import set_voice_mute
from app.voice.logs import log_voice_update
from app.voice.time import handle_voice_time_update
from db.repositories import get_guild_config
from utils.audit import can_view_audit_log


def _get_punishment_roles(guild: discord.Guild, guild_config):
    role_mutado = get_cached_punishment_role(guild, "mutado", guild_config=guild_config)
    role_castigo = get_cached_punishment_role(guild, "castigo", guild_config=guild_config)
    return role_mutado, role_castigo


async def _get_voice_guild_config(guild: discord.Guild):
    return await get_guild_config(guild.id)


def _should_mute_member(member: discord.Member, roles: tuple[discord.Role | None, ...]) -> bool:
    return any(role and role in member.roles for role in roles)


def _audit_has_mute_change(entry) -> bool:
    changes = getattr(entry, "changes", None)
    if not changes:
        return True
    before = getattr(changes, "before", None)
    after = getattr(changes, "after", None)
    for attr in ("mute", "deaf"):
        if (before is not None and getattr(before, attr, None) is not None) or (
            after is not None and getattr(after, attr, None) is not None
        ):
            return True
    try:
        for change in changes:
            if getattr(change, "attribute", None) in {"mute", "deaf"}:
                return True
    except TypeError:
        return True
    return False


async def _find_voice_mute_entry(member: discord.Member, max_age_seconds: int = 12):
    guild = member.guild
    if not can_view_audit_log(guild):
        return None
    now = discord.utils.utcnow()
    try:
        async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.member_update):
            if entry.target and entry.target.id == member.id:
                age = (now - entry.created_at).total_seconds()
                if age > max_age_seconds:
                    continue
                if _audit_has_mute_change(entry):
                    return entry
    except discord.Forbidden:
        return None
    return None


async def _maybe_log_voice_mute(
    member: discord.Member, before: discord.VoiceState, after: discord.VoiceState, guild_config
) -> None:
    if before.mute == after.mute:
        return
    entry = await _find_voice_mute_entry(member)
    if entry is None:
        return
    if member.guild.me and entry.user and entry.user.id == member.guild.me.id:
        return
    channel = await ensure_log_channel(member.guild, LOGS_MUTE, guild_config=guild_config)
    if channel is None:
        return
    action = "Mutado" if after.mute else "Desmutado"
    reason = entry.reason or "Sem motivo"
    embed = discord.Embed(
        title=f"Membro {action.lower()}",
        color=discord.Color.orange() if after.mute else discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario:", value=f"{member.mention} ({member.id})", inline=False)
    embed.add_field(name="Moderador:", value=entry.user.mention if entry.user else "Desconhecido", inline=False)
    embed.add_field(name="Motivo:", value=reason, inline=False)
    embed.add_field(name="Origem:", value="manual", inline=False)
    await channel.send(embed=embed)


@bot.event
async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    guild_config = await _get_voice_guild_config(member.guild)
    await handle_voice_time_update(member, before, after, guild_config)
    await _maybe_log_voice_mute(member, before, after, guild_config)
    if not after.channel:
        if before.channel:
            await log_voice_update(member, before, after, guild_config)
        return
    role_mutado, role_castigo = _get_punishment_roles(member.guild, guild_config)
    should_mute = _should_mute_member(member, (role_mutado, role_castigo))
    if should_mute:
        if after.mute:
            return
        await set_voice_mute(member, True)
    await log_voice_update(member, before, after, guild_config)


@bot.event
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    guild = channel.guild
    guild_config = await _get_voice_guild_config(guild)
    role_mutado, role_castigo = _get_punishment_roles(guild, guild_config)
    if role_castigo:
        await apply_punishment_overwrites(channel, role_castigo, "castigo")
    if role_mutado:
        await apply_punishment_overwrites(channel, role_mutado, "mutado")
