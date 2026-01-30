import time

import discord

import config
from db.repositories import get_guild_config
from app.utils import get_log_category, is_admin, mark_skip_command_log
from utils.permissions import module_enabled as _module_enabled

LOG_PREFIX = "⚙️・"
LOGS_ENTRADA = f"{LOG_PREFIX}entrada"
LOGS_SAIDA = f"{LOG_PREFIX}saída"
LOGS_PUNICOES = f"{LOG_PREFIX}punições"
LOGS_CARGOS = f"{LOG_PREFIX}cargos"
LOGS_MENSAGENS = f"{LOG_PREFIX}mensagens"
LOGS_BOOST = f"{LOG_PREFIX}boost"
LOGS_VOZ = f"{LOG_PREFIX}call"
LOGS_COMANDOS = f"{LOG_PREFIX}comandos"
LOGS_TEMPO_CALL = f"{LOG_PREFIX}tempo-call"
LOGS_URL = f"{LOG_PREFIX}url"
LOGS_CANAIS = f"{LOG_PREFIX}canais"
LOGS_ERROS = f"{LOG_PREFIX}erros"
LOGS_BANS = f"{LOG_PREFIX}bans"
LOGS_KICKS = f"{LOG_PREFIX}kick"
LOGS_BOT_ADD = f"{LOG_PREFIX}bot-add"
LOGS_INSTA = f"{LOG_PREFIX}log-insta"
LOGS_MUTE = f"{LOG_PREFIX}mute"

LEGACY_LOG_NAMES = {
    LOGS_ENTRADA: ["logs-entrada", "entrada"],
    LOGS_SAIDA: ["logs-saida", "logs-saída", "saída", "saida"],
    LOGS_PUNICOES: ["logs-punicoes", "logs-punições", "punições", "punicoes"],
    LOGS_CARGOS: ["logs-cargos", "cargos"],
    LOGS_MENSAGENS: ["logs-mensagens", "mensagens"],
    LOGS_BOOST: ["logs-boost", "boost"],
    LOGS_VOZ: ["logs-voz", "call"],
    LOGS_COMANDOS: ["logs-comandos", "comandos"],
    LOGS_TEMPO_CALL: ["logs-tempo-call", "tempo-call"],
    LOGS_URL: ["log-de-url", "url"],
    LOGS_CANAIS: ["logs-canais", "canais"],
    LOGS_ERROS: ["logs-erros", "erros"],
    LOGS_BANS: ["bans"],
    LOGS_KICKS: ["kick"],
    LOGS_BOT_ADD: ["bot-add"],
    LOGS_INSTA: ["log-insta"],
    LOGS_MUTE: ["mute"],
}

log_channel_cache = {}
punishment_role_cache = {}
_audit_log_cache = {}


def _audit_action_key(action) -> int | str:
    value = getattr(action, "value", None)
    if value is not None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return str(value)
    try:
        return int(action)
    except (TypeError, ValueError):
        return str(action)


def _get_audit_log_cache(key: tuple, ttl_seconds: int):
    ttl = max(0, int(ttl_seconds))
    if ttl == 0:
        return None
    cached = _audit_log_cache.get(key)
    if not cached:
        return None
    user, ts = cached
    if time.monotonic() - ts <= ttl:
        return user
    _audit_log_cache.pop(key, None)
    return None


def _set_audit_log_cache(key: tuple, user: discord.User, ttl_seconds: int):
    ttl = max(0, int(ttl_seconds))
    if ttl == 0:
        return
    _audit_log_cache[key] = (user, time.monotonic())
    if len(_audit_log_cache) > 500:
        cutoff = time.monotonic() - ttl
        for cache_key, (_, ts) in list(_audit_log_cache.items()):
            if ts < cutoff:
                _audit_log_cache.pop(cache_key, None)


def _set_overwrite_false(overwrite: discord.PermissionOverwrite, attr: str) -> bool:
    if getattr(overwrite, attr) is not False:
        setattr(overwrite, attr, False)
        return True
    return False


def _set_overwrite_true_if_none(overwrite: discord.PermissionOverwrite, attr: str) -> bool:
    if getattr(overwrite, attr) is None:
        setattr(overwrite, attr, True)
        return True
    return False


async def apply_punishment_overwrites(channel: discord.abc.GuildChannel, role: discord.Role, mode: str):
    try:
        overwrite = channel.overwrites_for(role)
        needs_update = False
        is_text = isinstance(channel, (discord.TextChannel, discord.Thread))
        is_voice = isinstance(channel, (discord.VoiceChannel, discord.StageChannel))
        if mode == "castigo":
            if is_text or is_voice:
                for attr in (
                    "send_messages",
                    "add_reactions",
                    "create_public_threads",
                    "create_private_threads",
                ):
                    if _set_overwrite_false(overwrite, attr):
                        needs_update = True
            if is_voice:
                if _set_overwrite_false(overwrite, "speak"):
                    needs_update = True
                if _set_overwrite_true_if_none(overwrite, "connect"):
                    needs_update = True
        else:
            if is_voice and _set_overwrite_false(overwrite, "speak"):
                needs_update = True
        if needs_update:
            await channel.set_permissions(role, overwrite=overwrite)
    except discord.Forbidden:
        return


async def ensure_punishment_role(guild: discord.Guild, role_name: str, role_id: int, mode: str):
    role = guild.get_role(role_id) if role_id else None
    if role is None and role_name:
        role = discord.utils.get(guild.roles, name=role_name)
    if role is None:
        return None
    punishment_role_cache.setdefault(guild.id, {})[mode] = role.id
    return role


def get_cached_punishment_role(guild: discord.Guild, mode: str, guild_config=None):
    cache = punishment_role_cache.get(guild.id, {})
    role_id = cache.get(mode)
    default_castigo_id = int(getattr(config, "DEFAULT_CASTIGO_ROLE_ID", 0) or 0)
    default_mutado_id = int(getattr(config, "DEFAULT_MUTED_ROLE_ID", 0) or 0)
    if role_id and guild_config is not None:
        if mode == "mutado":
            expected_id = int(getattr(guild_config, "muted_role_id", 0) or 0) or default_mutado_id
        else:
            expected_id = int(getattr(guild_config, "castigo_role_id", 0) or 0) or default_castigo_id
        if role_id != expected_id:
            cache.pop(mode, None)
            role_id = None
    if role_id:
        role = guild.get_role(role_id)
        if role:
            return role
    config_role_id = default_castigo_id if mode == "castigo" else default_mutado_id
    if guild_config is not None:
        if mode == "mutado":
            config_role_id = int(getattr(guild_config, "muted_role_id", 0) or 0) or config_role_id
        else:
            config_role_id = int(getattr(guild_config, "castigo_role_id", 0) or 0) or config_role_id
    role = guild.get_role(config_role_id) if config_role_id else None
    if role:
        punishment_role_cache.setdefault(guild.id, {})[mode] = role.id
    return role


async def ensure_log_channel(guild: discord.Guild, name: str, guild_config=None):
    if guild_config is None:
        guild_config = await get_guild_config(guild.id)
    if not _module_enabled(guild_config, "logs"):
        return None
    configured_id = int(getattr(guild_config, "log_channel_id", 0) or 0) if guild_config else 0
    if configured_id:
        channel = guild.get_channel(configured_id)
        if isinstance(channel, discord.TextChannel):
            return channel
    category = get_log_category(guild, guild_config)
    if category is None:
        return None
    cached = log_channel_cache.get(guild.id, {}).get(name)
    if cached:
        channel = guild.get_channel(cached)
        if isinstance(channel, discord.TextChannel):
            return channel
    for channel in category.text_channels:
        if channel.name == name:
            log_channel_cache.setdefault(guild.id, {})[name] = channel.id
            return channel
    legacy_names = LEGACY_LOG_NAMES.get(name, [])
    if legacy_names:
        for channel in category.text_channels:
            if channel.name in legacy_names:
                try:
                    await channel.edit(name=name, reason="Renomear canal de logs")
                except (discord.Forbidden, discord.HTTPException):
                    pass
                log_channel_cache.setdefault(guild.id, {})[name] = channel.id
                return channel
    try:
        channel = await guild.create_text_channel(name, category=category, reason="Canal de logs")
        log_channel_cache.setdefault(guild.id, {})[name] = channel.id
        return channel
    except discord.Forbidden:
        return None


async def ensure_command_channel(interaction: discord.Interaction, guild_config=None):
    if interaction.guild is None:
        return True
    if guild_config is None:
        guild_config = await get_guild_config(interaction.guild.id)
    if is_admin(interaction.user, guild_config):
        return True
    channel_id = int(getattr(guild_config, "command_channel_id", 0) or 0) if guild_config else 0
    if not channel_id:
        return True
    if interaction.channel_id == channel_id:
        return True

    mark_skip_command_log(interaction)
    channel_ref = f"<#{channel_id}>"
    content = f"Use este comando no canal {channel_ref}."
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True)
    else:
        await interaction.response.send_message(content, ephemeral=True)
    return False


async def log_punishment(
    guild: discord.Guild,
    title: str,
    color: int,
    description: str,
    guild_config=None,
    source: str | None = None,
):
    channel = await ensure_log_channel(guild, LOGS_PUNICOES, guild_config=guild_config)
    if channel is None:
        return
    embed = discord.Embed(title=title, description=description, color=color, timestamp=discord.utils.utcnow())
    if source:
        embed.add_field(name="Origem:", value=source, inline=False)
    await channel.send(embed=embed)


async def log_ban_action(
    guild: discord.Guild,
    title: str,
    color: int,
    description: str,
    guild_config=None,
    source: str | None = None,
):
    channel = await ensure_log_channel(guild, LOGS_BANS, guild_config=guild_config)
    if channel is None:
        return
    embed = discord.Embed(title=title, description=description, color=color, timestamp=discord.utils.utcnow())
    if source:
        embed.add_field(name="Origem:", value=source, inline=False)
    await channel.send(embed=embed)


async def log_kick_action(
    guild: discord.Guild,
    title: str,
    color: int,
    description: str,
    guild_config=None,
    source: str | None = None,
):
    channel = await ensure_log_channel(guild, LOGS_KICKS, guild_config=guild_config)
    if channel is None:
        return
    embed = discord.Embed(title=title, description=description, color=color, timestamp=discord.utils.utcnow())
    if source:
        embed.add_field(name="Origem:", value=source, inline=False)
    await channel.send(embed=embed)


async def find_role_moderator(guild: discord.Guild, target_id: int, cache_ttl_seconds: int | None = None):
    cache_key = (guild.id, "member_role_update", target_id)
    if cache_ttl_seconds is None:
        cache_ttl_seconds = int(getattr(config, "DEFAULT_AUDIT_LOG_CACHE_SECONDS", 0) or 0)
    cached = _get_audit_log_cache(cache_key, cache_ttl_seconds)
    if cached:
        return cached
    try:
        async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.member_role_update):
            if entry.target and entry.target.id == target_id:
                _set_audit_log_cache(cache_key, entry.user, cache_ttl_seconds)
                return entry.user
    except discord.Forbidden:
        return None
    return None


async def find_voice_moderator(
    guild: discord.Guild,
    target_id: int,
    action: discord.AuditLogAction,
    max_age_seconds: int = 10,
    expected_channel_id: int | None = None,
    strict: bool = False,
    cache_ttl_seconds: int | None = None,
):
    cache_key = (guild.id, _audit_action_key(action), target_id, expected_channel_id, strict)
    if cache_ttl_seconds is None:
        cache_ttl_seconds = int(getattr(config, "DEFAULT_AUDIT_LOG_CACHE_SECONDS", 0) or 0)
    cached = _get_audit_log_cache(cache_key, cache_ttl_seconds)
    if cached:
        return cached
    try:
        async for entry in guild.audit_logs(limit=5, action=action):
            if entry.target and entry.target.id == target_id:
                if max_age_seconds > 0:
                    now = discord.utils.utcnow()
                    age = (now - entry.created_at).total_seconds()
                    if age > max_age_seconds:
                        return None
                _set_audit_log_cache(cache_key, entry.user, cache_ttl_seconds)
                return entry.user
            if strict:
                continue
            extra = getattr(entry, "extra", None)
            count = getattr(extra, "count", None)
            channel = getattr(extra, "channel", None)
            channel_id = getattr(channel, "id", None) if channel else None
            if count == 1 and (expected_channel_id is None or expected_channel_id == channel_id):
                if max_age_seconds > 0:
                    now = discord.utils.utcnow()
                    age = (now - entry.created_at).total_seconds()
                    if age > max_age_seconds:
                        continue
                _set_audit_log_cache(cache_key, entry.user, cache_ttl_seconds)
                return entry.user
    except discord.Forbidden:
        return None
    return None


async def find_recent_voice_actor(
    guild: discord.Guild,
    action: discord.AuditLogAction,
    max_age_seconds: int = 10,
    expected_channel_id: int | None = None,
    allow_multi: bool = False,
):
    try:
        async for entry in guild.audit_logs(limit=5, action=action):
            now = discord.utils.utcnow()
            age = (now - entry.created_at).total_seconds()
            if max_age_seconds > 0 and age > max_age_seconds:
                continue
            if expected_channel_id is not None:
                extra = getattr(entry, "extra", None)
                channel = getattr(extra, "channel", None) if extra else None
                channel_id = getattr(channel, "id", None) if channel else None
                if channel_id is not None and channel_id != expected_channel_id:
                    continue
                count = getattr(extra, "count", None) if extra else None
                if count is not None:
                    if allow_multi and count < 1:
                        continue
                    if not allow_multi and count != 1:
                        continue
            return entry.user
    except discord.Forbidden:
        return None
    return None
