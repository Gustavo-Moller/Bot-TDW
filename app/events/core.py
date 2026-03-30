import asyncio
import math
import time
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

import config
from db import repositories
from app.bot_instance import bot
from app.discord_helpers import LOGS_VIP_EXPIRY, LOGS_VIP_RENEWAL, ensure_log_channel, ensure_punishment_role
from app.events.member_topic import update_member_topic
from app.events.member_helpers import warm_invites_cache
from app.vip import revoke_vip_benefits
from app.voice.cleanup import cleanup_voice_chat
from app.voice.time import seed_voice_sessions
from app.utils import set_voice_mute
from app.payments import vip_checkout
from db.repositories import get_guild_config, update_guild_config
from utils.logger import get_logger

_synced = False
_mute_task_started = False
_loop_handler_installed = False
_cleanup_task_started = False
_vip_expiry_task_started = False
_vip_payment_expiry_task_started = False
_vip_purchase_panel_task_started = False
_vip_webhook_retry_task_started = False
_vip_expiry_notice_sent: dict[tuple[int, int, int], float] = {}
_VIP_EXPIRY_NOTICE_MAX_DAYS = 365
_CASTIGO_ROLE_FALLBACK = "Castigo"
_MUTED_ROLE_FALLBACK = "mutadokkkj"
_voice_chat_last_run: dict[int, str] = {}
logger = get_logger(__name__)
_ensure_static_purchase_panel_fn = None


def _resolve_ensure_static_purchase_panel():
    global _ensure_static_purchase_panel_fn
    if _ensure_static_purchase_panel_fn is not None:
        return _ensure_static_purchase_panel_fn
    from app.commands import vip_checkout as vip_checkout_commands

    fn = getattr(vip_checkout_commands, "ensure_static_purchase_panel", None)
    if fn is None:
        raise AttributeError("app.commands.vip_checkout.ensure_static_purchase_panel")
    _ensure_static_purchase_panel_fn = fn
    return fn


def _get_default_role_ids(guild_config) -> tuple[int, int]:
    default_castigo_id = int(getattr(config, "DEFAULT_CASTIGO_ROLE_ID", 0) or 0)
    default_muted_id = int(getattr(config, "DEFAULT_MUTED_ROLE_ID", 0) or 0)
    castigo_role_id = int(getattr(guild_config, "castigo_role_id", 0) or 0) or default_castigo_id
    muted_role_id = int(getattr(guild_config, "muted_role_id", 0) or 0) or default_muted_id
    return castigo_role_id, muted_role_id


def _parse_cleanup_time(raw: str) -> int | None:
    parts = raw.split(":")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    target_minutes = int(parts[0]) * 60 + int(parts[1])
    if target_minutes < 0 or target_minutes > 1439:
        return None
    return target_minutes


def _cleanup_target_minutes(guild_config) -> int | None:
    enabled = bool(
        getattr(
            guild_config,
            "voice_chat_cleanup_enabled",
            config.DEFAULT_VOICE_CHAT_CLEANUP_ENABLED,
        )
    )
    if not enabled:
        return None
    target_time = str(
        getattr(
            guild_config,
            "voice_chat_cleanup_time",
            config.DEFAULT_VOICE_CHAT_CLEANUP_TIME,
        )
        or "03:00"
    ).strip()
    return _parse_cleanup_time(target_time)


def _install_loop_exception_handler() -> None:
    global _loop_handler_installed
    if _loop_handler_installed:
        return
    loop = asyncio.get_running_loop()

    def _handler(loop, context):
        exc = context.get("exception")
        if exc and str(exc) == "Invalid Date":
            return
        message = context.get("message")
        if isinstance(message, str) and message.strip() == "Invalid Date":
            return
        loop.default_exception_handler(context)

    loop.set_exception_handler(_handler)
    _loop_handler_installed = True


def _webhook_retry_backoff_seconds(attempts: int) -> int:
    base = 5 * (2 ** max(0, min(int(attempts), 6)))
    return max(5, min(base, 600))


async def _mute_watcher():
    await bot.wait_until_ready()
    while not bot.is_closed():
        now_ts = time.time()
        expired = await repositories.get_expired_mutes(now_ts)
        for guild_id, user_id, role_type in expired:
            guild = bot.get_guild(int(guild_id))
            if guild is None:
                await repositories.delete_mute(guild_id, user_id)
                continue
            guild_config = await get_guild_config(guild.id)
            castigo_role_id, muted_role_id = _get_default_role_ids(guild_config)
            role_castigo = await ensure_punishment_role(
                guild, _CASTIGO_ROLE_FALLBACK, castigo_role_id, "castigo"
            )
            role_mutado = await ensure_punishment_role(
                guild, _MUTED_ROLE_FALLBACK, muted_role_id, "mutado"
            )
            role = role_castigo if role_type == "castigo" else role_mutado
            member = guild.get_member(int(user_id))
            if member and role and role in member.roles:
                try:
                    await member.remove_roles(role, reason="Mute expirado")
                except discord.Forbidden:
                    pass
                if member.voice and member.voice.channel:
                    await set_voice_mute(member, False)
            await repositories.delete_mute(guild_id, user_id)
        await asyncio.sleep(max(1, config.MUTE_WATCH_INTERVAL_SECONDS))


async def _voice_chat_cleanup_watcher():
    await bot.wait_until_ready()
    while not bot.is_closed():
        tz_name = getattr(
            config, "DEFAULT_VOICE_CHAT_CLEANUP_TIMEZONE", "America/Sao_Paulo"
        )
        try:
            now_dt = datetime.now(ZoneInfo(tz_name))
        except Exception:
            now_dt = datetime.now()
        today_key = now_dt.strftime("%Y-%m-%d")
        current_minutes = now_dt.hour * 60 + now_dt.minute
        for guild in bot.guilds:
            guild_config = await get_guild_config(guild.id)
            target_minutes = _cleanup_target_minutes(guild_config)
            if target_minutes is None:
                continue
            if current_minutes < target_minutes:
                continue
            last_key = _voice_chat_last_run.get(guild.id)
            if last_key == today_key:
                continue
            await cleanup_voice_chat(guild)
            _voice_chat_last_run[guild.id] = today_key
        await asyncio.sleep(30)


async def _vip_expiration_watcher():
    await bot.wait_until_ready()
    while not bot.is_closed():
        await _process_vip_expiration_countdown_once()
        await _process_expired_vips_once()
        await asyncio.sleep(max(10, int(getattr(config, "VIP_EXPIRATION_WATCH_INTERVAL_SECONDS", 300) or 300)))


async def _vip_payment_expiration_watcher():
    await bot.wait_until_ready()
    while not bot.is_closed():
        for guild in bot.guilds:
            try:
                await vip_checkout.expire_pending_payments_once(guild)
            except Exception:
                logger.warning("vip.payment_expiry.failed guild_id=%s", getattr(guild, "id", 0), exc_info=True)
                continue
        await asyncio.sleep(30)


async def _vip_purchase_panel_watcher():
    await bot.wait_until_ready()
    while not bot.is_closed():
        for guild in bot.guilds:
            try:
                ensure_panel = _resolve_ensure_static_purchase_panel()
                await ensure_panel(guild)
            except Exception:
                logger.warning("vip.purchase_panel.failed guild_id=%s", getattr(guild, "id", 0), exc_info=True)
                continue
        await asyncio.sleep(300)


async def _vip_webhook_retry_watcher():
    await bot.wait_until_ready()
    while not bot.is_closed():
        now_ts = time.time()
        events = await repositories.list_pending_vip_webhook_events(now_ts, limit=40)
        for event in events:
            event_id = int(event.get("id") or 0)
            payment_id = str(event.get("payment_id") or "").strip()
            external_reference = str(event.get("external_reference") or "").strip()
            attempts = int(event.get("attempts") or 0)
            if event_id <= 0:
                continue
            if not payment_id:
                await repositories.mark_vip_webhook_event_processed(event_id)
                continue
            try:
                target_guild_id = int(event.get("guild_id") or 0)
                if target_guild_id <= 0:
                    row_hint = await repositories.get_vip_payment_by_mp_payment_id(payment_id)
                    target_guild_id = int((row_hint or {}).get("guild_id") or 0)
                gateway = await repositories.resolve_vip_payment_gateway(target_guild_id)
                payment_data = await asyncio.to_thread(
                    vip_checkout.mercadopago.get_payment,
                    payment_id,
                    access_token=str(gateway.get("access_token") or "").strip(),
                )
            except Exception as exc:
                retry_at = time.time() + _webhook_retry_backoff_seconds(attempts + 1)
                await repositories.mark_vip_webhook_event_retry(
                    event_id,
                    error=str(exc),
                    retry_at=retry_at,
                )
                continue

            mp_external_reference = str(payment_data.get("external_reference") or external_reference).strip()
            row = await repositories.get_vip_payment_by_mp_payment_id(payment_id)
            if row is None and mp_external_reference:
                row = await repositories.get_vip_payment_by_external_reference(mp_external_reference)
            if row is None:
                await repositories.mark_vip_webhook_event_processed(event_id)
                continue

            updates = {"mp_payment_id": str(payment_data.get("id") or payment_id)}
            if mp_external_reference and not str(row.get("mp_external_reference") or "").strip():
                updates["mp_external_reference"] = mp_external_reference
            row = await repositories.update_vip_payment(int(row["id"]), updates)
            status = vip_checkout.mercadopago.map_mp_status(
                payment_data.get("status"),
                payment_data.get("status_detail"),
            )

            guild = bot.get_guild(int(row.get("guild_id") or 0))
            if guild is None:
                await repositories.update_vip_payment(int(row["id"]), {"status": status})
                await repositories.mark_vip_webhook_event_processed(event_id)
                continue

            try:
                result = await vip_checkout.apply_status_effects(
                    guild,
                    row,
                    new_status=status,
                    source="webhook_retry",
                )
            except Exception as exc:
                retry_at = time.time() + _webhook_retry_backoff_seconds(attempts + 1)
                await repositories.mark_vip_webhook_event_retry(
                    event_id,
                    error=str(exc),
                    retry_at=retry_at,
                )
                continue

            if not bool((result or {}).get("ok", True)):
                retry_at = time.time() + _webhook_retry_backoff_seconds(attempts + 1)
                await repositories.mark_vip_webhook_event_retry(
                    event_id,
                    error=str((result or {}).get("error") or "apply_status_effects_failed"),
                    retry_at=retry_at,
                )
                continue
            await repositories.mark_vip_webhook_event_processed(event_id)
        await asyncio.sleep(15)


async def _process_expired_vips_once(now_ts: float | None = None):
    target_now = float(now_ts if now_ts is not None else time.time())
    expired_rows = await repositories.list_expired_active_vip_members(target_now)
    for row in expired_rows:
        guild_id = int(row.get("guild_id") or 0)
        user_id = int(row.get("user_id") or 0)
        if guild_id <= 0 or user_id <= 0:
            continue
        guild = bot.get_guild(guild_id)
        if guild is None:
            await repositories.deactivate_vip_member(guild_id, user_id, source="expirado")
            continue
        cfg = await get_guild_config(guild.id)
        try:
            await revoke_vip_benefits(
                guild,
                user_id,
                reason="expirado",
                guild_config=cfg,
            )
        except Exception:
            logger.warning(
                "vip.revoke_expired.failed guild_id=%s user_id=%s",
                guild_id,
                user_id,
                exc_info=True,
            )
            continue
        # Evita manter avisos antigos na memoria depois de expirar.
        for cache_key in list(_vip_expiry_notice_sent.keys()):
            if cache_key[0] == guild_id and cache_key[1] == user_id:
                _vip_expiry_notice_sent.pop(cache_key, None)


def _vip_notice_days(guild_config=None) -> list[int]:
    raw = getattr(guild_config, "vip_expiry_notice_days", None)
    if raw is None:
        raw = getattr(config, "VIP_EXPIRY_NOTICE_DAYS", [7, 3, 1]) or [7, 3, 1]
    cleaned: set[int] = set()
    for day in (raw or []):
        try:
            day_int = int(day)
        except (TypeError, ValueError):
            continue
        if day_int <= 0:
            continue
        cleaned.add(min(day_int, _VIP_EXPIRY_NOTICE_MAX_DAYS))
    return sorted(cleaned, reverse=True)


def _vip_notice_window_seconds(guild_config=None) -> int:
    raw = getattr(guild_config, "vip_expiry_notice_window_seconds", None)
    if raw is None:
        raw = getattr(config, "VIP_EXPIRY_NOTICE_WINDOW_SECONDS", 3600) or 3600
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 3600
    return max(60, min(value, 86400))


async def _resolve_vip_expiry_log_channel(guild: discord.Guild, guild_config):
    channel_id = int(getattr(guild_config, "vip_expiry_log_channel_id", 0) or 0)
    if channel_id > 0:
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                fetched = await guild.fetch_channel(channel_id)
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                fetched = None
            channel = fetched
        if isinstance(channel, discord.abc.Messageable):
            return channel
    return await ensure_log_channel(guild, LOGS_VIP_EXPIRY, guild_config=guild_config)


async def _send_vip_countdown_log(guild: discord.Guild, guild_config, row: dict, days_left: int) -> None:
    channel = await _resolve_vip_expiry_log_channel(guild, guild_config)
    if not channel:
        return
    user_id = int(row.get("user_id") or 0)
    role_id = int(row.get("vip_role_id") or 0)
    expires_at = float(row.get("expires_at") or 0.0)
    role_label = f"<@&{role_id}>" if role_id > 0 else "Nao definido"
    embed = discord.Embed(
        title="VIP perto de expirar",
        color=discord.Color.gold(),
        timestamp=discord.utils.utcnow(),
        description=f"O VIP de <@{user_id}> expira em {days_left} dia(s).",
    )
    embed.add_field(name="Usuario", value=f"<@{user_id}> ({user_id})", inline=False)
    embed.add_field(name="Cargo VIP", value=role_label, inline=True)
    embed.add_field(name="Expira", value=f"<t:{int(expires_at)}:F>\n<t:{int(expires_at)}:R>", inline=True)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return


async def _ensure_vip_log_channels_for_guild(guild: discord.Guild, guild_config):
    updates: dict[str, int] = {}

    expiry_id = int(getattr(guild_config, "vip_expiry_log_channel_id", 0) or 0)
    expiry_channel = guild.get_channel(expiry_id) if expiry_id > 0 else None
    if expiry_id > 0 and expiry_channel is None:
        try:
            expiry_channel = await guild.fetch_channel(expiry_id)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            expiry_channel = None
    if expiry_channel is None:
        channel = await ensure_log_channel(guild, LOGS_VIP_EXPIRY, guild_config=guild_config)
        if channel is not None:
            updates["vip_expiry_log_channel_id"] = int(channel.id)

    renewal_id = int(getattr(guild_config, "vip_renewal_log_channel_id", 0) or 0)
    renewal_channel = guild.get_channel(renewal_id) if renewal_id > 0 else None
    if renewal_id > 0 and renewal_channel is None:
        try:
            renewal_channel = await guild.fetch_channel(renewal_id)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            renewal_channel = None
    if renewal_channel is None:
        channel = await ensure_log_channel(guild, LOGS_VIP_RENEWAL, guild_config=guild_config)
        if channel is not None:
            updates["vip_renewal_log_channel_id"] = int(channel.id)

    if updates:
        guild_config = await update_guild_config(guild.id, updates)
    return guild_config


async def _process_vip_expiration_countdown_once(now_ts: float | None = None):
    now = float(now_ts if now_ts is not None else time.time())
    watch_interval = max(10, int(getattr(config, "VIP_EXPIRATION_WATCH_INTERVAL_SECONDS", 300) or 300))
    # Busca um intervalo amplo e filtra por regra de cada guild.
    base_window = max(60, int(getattr(config, "VIP_EXPIRY_NOTICE_WINDOW_SECONDS", 3600) or 3600))
    window_seconds = max(base_window, watch_interval * 2)
    max_day = _VIP_EXPIRY_NOTICE_MAX_DAYS
    expiring_rows = await repositories.list_active_vip_members_expiring_between(
        now,
        now + (max_day * 86400) + window_seconds,
    )
    if not expiring_rows:
        return

    for row in expiring_rows:
        guild_id = int(row.get("guild_id") or 0)
        user_id = int(row.get("user_id") or 0)
        expires_at = float(row.get("expires_at") or 0.0)
        if guild_id <= 0 or user_id <= 0 or expires_at <= now:
            continue
        guild = bot.get_guild(guild_id)
        if guild is None:
            continue
        remaining = expires_at - now
        guild_config = await get_guild_config(guild_id)
        notice_days = _vip_notice_days(guild_config)
        if not notice_days:
            daily_max = max(1, min(_VIP_EXPIRY_NOTICE_MAX_DAYS, int(math.ceil(remaining / 86400.0))))
            notice_days = list(range(daily_max, 0, -1))
        notice_window = max(window_seconds, _vip_notice_window_seconds(guild_config))
        for day in notice_days:
            threshold = int(day) * 86400
            if remaining > threshold or remaining <= (threshold - notice_window):
                continue
            key = (guild_id, user_id, int(day))
            last_notified_for_expiry = _vip_expiry_notice_sent.get(key)
            if last_notified_for_expiry is not None and abs(last_notified_for_expiry - expires_at) < 1:
                continue
            await _send_vip_countdown_log(guild, guild_config, row, int(day))
            _vip_expiry_notice_sent[key] = expires_at


async def _resolve_enabled_slash_commands() -> set[str]:
    default_names = {
        str(name).strip().lower()
        for name in getattr(config, "DEFAULT_SLASH_ENABLED_COMMANDS", [])
        if str(name).strip()
    }
    if not bot.guilds:
        return default_names
    target_guild = None
    if config.GUILD_ID:
        target_guild = bot.get_guild(int(config.GUILD_ID))
    if target_guild is None:
        target_guild = bot.guilds[0]
    guild_config = await get_guild_config(target_guild.id)
    configured = getattr(guild_config, "slash_enabled_commands", None)
    if configured is None:
        return default_names
    names = {
        str(name).strip().lower()
        for name in configured
        if str(name).strip()
    }
    if "unlok" in names and "unlock" not in names:
        names.add("unlock")
    return names


@bot.event
async def on_ready():
    global _synced, _mute_task_started, _cleanup_task_started, _vip_expiry_task_started, _vip_payment_expiry_task_started, _vip_purchase_panel_task_started, _vip_webhook_retry_task_started
    try:
        logger.info(
            "bot.on_ready.start user=%s guilds=%s",
            bot.user,
            ", ".join(str(int(g.id)) for g in bot.guilds) or "nenhuma",
        )
        _install_loop_exception_handler()
        from app.events.messages import register_insta_view, register_notifications_view

        register_insta_view()
        register_notifications_view()
        from app.commands.support_tickets import register_support_view

        register_support_view()
        from app.commands.insta_verification import register_insta_verification_view

        register_insta_verification_view()
        from app.commands.suggestions import SuggestionVoteView

        bot.add_view(SuggestionVoteView())
        from app.commands.giveaways import GiveawayView, start_giveaway_watcher

        bot.add_view(GiveawayView())
        from app.commands.vip_checkout import register_vip_purchase_view

        register_vip_purchase_view()
        await warm_invites_cache(bot.guilds)
        from app.events.recruitment import setup_recruitment_events
        setup_recruitment_events()

        if not _synced:
            from app.events.command_access import apply_command_visibility

            enabled_slash = await _resolve_enabled_slash_commands()
            logger.info(
                "slash.sync.prepare enabled=%s guild_target=%s connected_guilds=%s",
                ", ".join(sorted(enabled_slash)) or "nenhum",
                int(config.GUILD_ID) if config.GUILD_ID else 0,
                ", ".join(str(int(g.id)) for g in bot.guilds) or "nenhuma",
            )
            for command in list(bot.tree.get_commands()):
                if command.name.lower() not in enabled_slash:
                    bot.tree.remove_command(command.name)
            apply_command_visibility()
            loaded_commands = sorted(command.name for command in bot.tree.get_commands())
            logger.info(
                "slash.sync.tree_loaded commands=%s",
                ", ".join(loaded_commands) or "nenhum",
            )
            try:
                if config.GUILD_ID:
                    if config.CLEAR_GLOBAL_COMMANDS:
                        bot.tree.clear_commands(guild=None)
                        try:
                            await bot.tree.sync()
                        except discord.HTTPException as exc:
                            logger.warning("slash.clear_global.failed error=%s", exc)
                    guild_obj = bot.get_guild(int(config.GUILD_ID))
                    if guild_obj is None:
                        logger.warning(
                            "slash.sync.skipped guild_id=%s reason=bot_missing_access",
                            int(config.GUILD_ID),
                        )
                        synced = []
                    else:
                        bot.tree.clear_commands(guild=guild_obj)
                        bot.tree.copy_global_to(guild=guild_obj)
                        synced = await bot.tree.sync(guild=guild_obj)
                else:
                    synced = await bot.tree.sync()
            except discord.HTTPException as exc:
                logger.warning("slash.sync.failed error=%s", exc)
            else:
                command_names = sorted(cmd.name for cmd in synced)
                scope = f"guild={config.GUILD_ID}" if config.GUILD_ID else "global"
                if synced:
                    _synced = True
                    logger.info(
                        "slash.commands.registered scope=%s commands=%s",
                        scope,
                        ", ".join(command_names),
                    )
                else:
                    logger.warning(
                        "slash.sync.completed_without_commands scope=%s tree_loaded=%s",
                        scope,
                        ", ".join(loaded_commands) or "nenhum",
                    )
        for guild in bot.guilds:
            guild_config = await get_guild_config(guild.id)
            guild_config = await _ensure_vip_log_channels_for_guild(guild, guild_config)
            await update_member_topic(guild, guild_config=guild_config)
        await seed_voice_sessions(list(bot.guilds))
        if not _mute_task_started:
            bot.loop.create_task(_mute_watcher())
            _mute_task_started = True
        if not _cleanup_task_started:
            bot.loop.create_task(_voice_chat_cleanup_watcher())
            _cleanup_task_started = True
        if not _vip_expiry_task_started:
            bot.loop.create_task(_vip_expiration_watcher())
            _vip_expiry_task_started = True
        if not _vip_payment_expiry_task_started:
            bot.loop.create_task(_vip_payment_expiration_watcher())
            _vip_payment_expiry_task_started = True
        if not _vip_purchase_panel_task_started:
            bot.loop.create_task(_vip_purchase_panel_watcher())
            _vip_purchase_panel_task_started = True
        if not _vip_webhook_retry_task_started:
            bot.loop.create_task(_vip_webhook_retry_watcher())
            _vip_webhook_retry_task_started = True
        start_giveaway_watcher()
        logger.info("bot.ready user=%s", bot.user)
    except Exception:
        logger.exception("bot.on_ready.failed")
        raise
