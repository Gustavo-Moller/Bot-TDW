import time

import discord

import config
from app.utils import get_log_category, get_inviter_text, mark_skip_command_log, user_tag

LOGS_ENTRADA = "logs-entrada"
LOGS_SAIDA = "logs-saida"
LOGS_PUNICOES = "logs-punicoes"
LOGS_CARGOS = "logs-cargos"
LOGS_MENSAGENS = "logs-mensagens"
LOGS_BOOST = "logs-boost"
LOGS_VOZ = "logs-voz"
LOGS_COMANDOS = "logs-comandos"
LOGS_TEMPO_CALL = "logs-tempo-call"
LOGS_URL = "log-de-url"
LOGS_CANAIS = "logs-canais"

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


def _get_audit_log_cache(key: tuple):
    ttl = max(0, int(config.AUDIT_LOG_CACHE_SECONDS))
    if ttl == 0:
        return None
    cached = _audit_log_cache.get(key)
    if not cached:
        return None
    user, ts = cached
    if time.time() - ts <= ttl:
        return user
    _audit_log_cache.pop(key, None)
    return None


def _set_audit_log_cache(key: tuple, user: discord.User):
    ttl = max(0, int(config.AUDIT_LOG_CACHE_SECONDS))
    if ttl == 0:
        return
    _audit_log_cache[key] = (user, time.time())
    if len(_audit_log_cache) > 500:
        cutoff = time.time() - ttl
        for cache_key, (_, ts) in list(_audit_log_cache.items()):
            if ts < cutoff:
                _audit_log_cache.pop(cache_key, None)


async def apply_punishment_overwrites(channel: discord.abc.GuildChannel, role: discord.Role, mode: str):
    try:
        overwrite = channel.overwrites_for(role)
        needs_update = False
        if mode == "castigo":
            if isinstance(channel, (discord.TextChannel, discord.Thread)):
                if overwrite.send_messages is not False:
                    overwrite.send_messages = False
                    needs_update = True
                if overwrite.add_reactions is not False:
                    overwrite.add_reactions = False
                    needs_update = True
                if overwrite.create_public_threads is not False:
                    overwrite.create_public_threads = False
                    needs_update = True
                if overwrite.create_private_threads is not False:
                    overwrite.create_private_threads = False
                    needs_update = True
            if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
                if overwrite.send_messages is not False:
                    overwrite.send_messages = False
                    needs_update = True
                if overwrite.add_reactions is not False:
                    overwrite.add_reactions = False
                    needs_update = True
                if overwrite.create_public_threads is not False:
                    overwrite.create_public_threads = False
                    needs_update = True
                if overwrite.create_private_threads is not False:
                    overwrite.create_private_threads = False
                    needs_update = True
                if overwrite.speak is not False:
                    overwrite.speak = False
                    needs_update = True
                if overwrite.connect is None:
                    overwrite.connect = True
                    needs_update = True
        else:
            if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
                if overwrite.speak is not False:
                    overwrite.speak = False
                    needs_update = True
        if needs_update:
            await channel.set_permissions(role, overwrite=overwrite)
    except discord.Forbidden:
        return


async def ensure_punishment_role(guild: discord.Guild, role_name: str, role_id: int, mode: str):
    role = guild.get_role(role_id) if role_id else None
    if role is None:
        role = discord.utils.get(guild.roles, name=role_name)
    if role is None:
        if mode == "castigo":
            perms = discord.Permissions(
                send_messages=False,
                add_reactions=False,
                speak=False,
            )
        else:
            perms = discord.Permissions(speak=False)
        role = await guild.create_role(name=role_name, permissions=perms, reason="Cargo de punicao")
        for channel in guild.channels:
            await apply_punishment_overwrites(channel, role, mode)
    punishment_role_cache.setdefault(guild.id, {})[mode] = role.id
    return role


def get_cached_punishment_role(guild: discord.Guild, mode: str):
    cache = punishment_role_cache.get(guild.id, {})
    role_id = cache.get(mode)
    if role_id:
        role = guild.get_role(role_id)
        if role:
            return role
    config_role_id = config.CASTIGO_ROLE_ID if mode == "castigo" else config.MUTADO_ROLE_ID
    config_role_name = config.CASTIGO_ROLE_NAME if mode == "castigo" else config.MUTADO_ROLE_NAME
    role = guild.get_role(config_role_id) if config_role_id else None
    if role is None:
        role = discord.utils.get(guild.roles, name=config_role_name)
    if role:
        punishment_role_cache.setdefault(guild.id, {})[mode] = role.id
    return role


async def ensure_log_channel(guild: discord.Guild, name: str):
    category = get_log_category(guild)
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
    try:
        channel = await guild.create_text_channel(name, category=category, reason="Canal de logs")
        log_channel_cache.setdefault(guild.id, {})[name] = channel.id
        return channel
    except discord.Forbidden:
        return None


async def ensure_command_channel(interaction: discord.Interaction):
    channel_id = int(getattr(config, "COMMANDS_CHANNEL_ID", 0) or 0)
    channel_name = str(getattr(config, "COMMANDS_CHANNEL_NAME", "") or "")
    channel_name = channel_name.lstrip("#").strip()
    if not channel_id and not channel_name:
        return True
    if channel_id and interaction.channel_id == channel_id:
        return True
    if channel_name and interaction.channel and getattr(interaction.channel, "name", "").lower() == channel_name.lower():
        return True

    mark_skip_command_log(interaction)
    if channel_id:
        channel_ref = f"<#{channel_id}>"
    elif channel_name:
        channel_ref = f"#{channel_name}"
    else:
        channel_ref = "#comandos"
    content = f"Use este comando no canal {channel_ref}."
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True)
    else:
        await interaction.response.send_message(content, ephemeral=True)
    return False


async def log_punishment(guild: discord.Guild, title: str, color: int, description: str):
    channel = await ensure_log_channel(guild, LOGS_PUNICOES)
    if channel is None:
        return
    embed = discord.Embed(title=title, description=description, color=color, timestamp=discord.utils.utcnow())
    await channel.send(embed=embed)


async def find_role_moderator(guild: discord.Guild, target_id: int):
    cache_key = (guild.id, "member_role_update", target_id)
    cached = _get_audit_log_cache(cache_key)
    if cached:
        return cached
    try:
        async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.member_role_update):
            if entry.target and entry.target.id == target_id:
                _set_audit_log_cache(cache_key, entry.user)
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
):
    cache_key = (guild.id, _audit_action_key(action), target_id, expected_channel_id, strict)
    cached = _get_audit_log_cache(cache_key)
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
                _set_audit_log_cache(cache_key, entry.user)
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
                _set_audit_log_cache(cache_key, entry.user)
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


def inviter_text(inviter: discord.User | None):
    return get_inviter_text(inviter)


def member_tag(member: discord.Member):
    return user_tag(member)
