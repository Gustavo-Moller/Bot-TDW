import asyncio
import logging
import discord

from app.discord_helpers import (
    LOGS_VOZ,
    ensure_log_channel,
    find_recent_voice_actor,
    find_voice_moderator,
)
from app.voice.log_helpers import (
    should_log_voice_event,
    voice_action_config,
    voice_context,
    voice_embed,
)
from db.repositories import get_guild_config
from utils.audit import can_view_audit_log

logger = logging.getLogger("bot.voice.logs")


async def _send_voice_embed_with_retry(
    channel: discord.abc.GuildChannel,
    *,
    embed: discord.Embed,
    retries: int = 3,
) -> None:
    attempt = 0
    backoff_seconds = 0.8
    while attempt < retries:
        try:
            await channel.send(embed=embed)
            return
        except discord.DiscordServerError:
            attempt += 1
            if attempt >= retries:
                logger.warning("voice.log.send_failed server_error attempts=%s", attempt)
                return
            await asyncio.sleep(backoff_seconds)
            backoff_seconds *= 2
        except discord.HTTPException as exc:
            status = int(getattr(exc, "status", 0) or 0)
            if status >= 500:
                attempt += 1
                if attempt >= retries:
                    logger.warning("voice.log.send_failed http_status=%s attempts=%s", status, attempt)
                    return
                await asyncio.sleep(backoff_seconds)
                backoff_seconds *= 2
                continue
            # Erro 4xx nao recuperavel: nao derruba evento.
            logger.debug("voice.log.send_skipped http_status=%s", status)
            return
        except (discord.Forbidden, discord.NotFound):
            return


async def _maybe_voice_moderator(
    member: discord.Member,
    audit_action: discord.AuditLogAction | None,
    channel_id: int,
    guild_config,
):
    if not audit_action or not can_view_audit_log(member.guild):
        return None
    delay_seconds = int(getattr(guild_config, "voice_audit_delay_seconds", 0) or 0)
    await asyncio.sleep(max(0, delay_seconds))
    max_age_seconds = int(getattr(guild_config, "voice_audit_max_age_seconds", 0) or 0)
    strict = bool(getattr(guild_config, "voice_audit_strict", False))
    allow_multi = bool(getattr(guild_config, "voice_audit_allow_multi_disconnect", True))
    cache_ttl = int(getattr(guild_config, "audit_log_cache_seconds", 0) or 0)
    moderator = await find_voice_moderator(
        member.guild,
        member.id,
        audit_action,
        max_age_seconds=max_age_seconds,
        expected_channel_id=channel_id,
        strict=strict,
        cache_ttl_seconds=cache_ttl,
    )
    if moderator or strict:
        return moderator
    return await find_recent_voice_actor(
        member.guild,
        audit_action,
        max_age_seconds=max_age_seconds,
        expected_channel_id=channel_id,
        allow_multi=allow_multi if audit_action == discord.AuditLogAction.member_disconnect else False,
    )


async def _maybe_send_voice_log(
    channel: discord.abc.GuildChannel,
    guild_id: int,
    member_id: int,
    action: str,
    title: str,
    color: discord.Color,
    member: discord.Member,
    moderator: discord.User | None,
    before_name: str,
    after_name: str,
    before_cat: str,
    after_cat: str,
    before_id: int,
    after_id: int,
) -> None:
    if not should_log_voice_event(guild_id, member_id, action, before_id, after_id):
        return
    embed = voice_embed(
        action,
        title,
        color,
        member,
        moderator,
        before_name,
        after_name,
        before_cat,
        after_cat,
    )
    await _send_voice_embed_with_retry(channel, embed=embed)


async def log_voice_update(
    member: discord.Member, before: discord.VoiceState, after: discord.VoiceState, guild_config=None
):
    if guild_config is None:
        guild_config = await get_guild_config(member.guild.id)
    channel = await ensure_log_channel(member.guild, LOGS_VOZ, guild_config=guild_config)
    if channel is None:
        return
    guild_id = member.guild.id
    member_id = member.id
    before_name, after_name, before_cat, after_cat, before_id, after_id = voice_context(before, after)
    action, title, color, audit_action = voice_action_config(before, after)
    if not action:
        return

    channel_id = after_id if after_id else before_id
    moderator = await _maybe_voice_moderator(member, audit_action, channel_id, guild_config)
    if moderator:
        if audit_action == discord.AuditLogAction.member_disconnect:
            disconnect_action = "Desconectado do canal"
            disconnect_title = "Voice: desconectado do canal"
            disconnect_color = discord.Color.red()
            await _maybe_send_voice_log(
                channel,
                guild_id,
                member_id,
                disconnect_action,
                disconnect_title,
                disconnect_color,
                member,
                moderator,
                before_name,
                after_name,
                before_cat,
                after_cat,
                before_id,
                after_id,
            )

            leave_action = "Saiu do canal"
            leave_title = "Voice: saiu do canal"
            leave_color = discord.Color.red()
            await _maybe_send_voice_log(
                channel,
                guild_id,
                member_id,
                leave_action,
                leave_title,
                leave_color,
                member,
                None,
                before_name,
                after_name,
                before_cat,
                after_cat,
                before_id,
                after_id,
            )
            return
        elif audit_action == discord.AuditLogAction.member_move:
            moved_action = "Movido de canal"
            moved_title = "Voice: movido de canal"
            moved_color = discord.Color.orange()
            await _maybe_send_voice_log(
                channel,
                guild_id,
                member_id,
                moved_action,
                moved_title,
                moved_color,
                member,
                moderator,
                before_name,
                after_name,
                before_cat,
                after_cat,
                before_id,
                after_id,
            )

            change_action = "Mudou de canal"
            change_title = "Voice: mudou de canal"
            change_color = discord.Color.orange()
            await _maybe_send_voice_log(
                channel,
                guild_id,
                member_id,
                change_action,
                change_title,
                change_color,
                member,
                None,
                before_name,
                after_name,
                before_cat,
                after_cat,
                before_id,
                after_id,
            )
            return

    await _maybe_send_voice_log(
        channel,
        guild_id,
        member_id,
        action,
        title,
        color,
        member,
        moderator,
        before_name,
        after_name,
        before_cat,
        after_cat,
        before_id,
        after_id,
    )
