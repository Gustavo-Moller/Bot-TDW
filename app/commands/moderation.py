import time
import asyncio
from datetime import timedelta

import discord
from discord import app_commands

import config
from app import db
from app.bot_instance import bot
from app.discord_helpers import (
    LOGS_CANAIS,
    LOGS_CARGOS,
    ensure_command_channel,
    ensure_log_channel,
    ensure_punishment_role,
    log_punishment,
)
from app.utils import (
    can_use_ban_command,
    can_use_kick_command,
    can_manage_channels,
    can_manage_messages,
    can_manage_roles,
    can_use_mod_commands,
    CommandLogError,
    command_logger,
    ensure_module_enabled,
    get_guild_config_for_interaction,
    has_command_role,
    hierarchy_blocked,
    mark_skip_command_log,
    parse_duration_to_seconds,
    safe_defer,
    set_voice_mute,
    user_tag,
)


async def _send_ephemeral(interaction: discord.Interaction, content: str) -> None:
    mark_skip_command_log(interaction)
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True)
    else:
        await interaction.response.send_message(content, ephemeral=True)


async def _send_ephemeral_embed(interaction: discord.Interaction, embed: discord.Embed) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, ephemeral=True)


def _build_embed(title: str, color: discord.Color, fields: list[tuple[str, str]]) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    for name, value in fields:
        embed.add_field(name=name, value=value, inline=False)
    return embed


def _get_muted_role_id(guild_config) -> int:
    if guild_config is not None:
        role_id = int(getattr(guild_config, "muted_role_id", 0) or 0)
        if role_id:
            return role_id
    return int(getattr(config, "DEFAULT_MUTED_ROLE_ID", 0) or 0)


def _get_castigo_role_id(guild_config) -> int:
    if guild_config is not None:
        role_id = int(getattr(guild_config, "castigo_role_id", 0) or 0)
        if role_id:
            return role_id
    return int(getattr(config, "DEFAULT_CASTIGO_ROLE_ID", 0) or 0)


def _get_muted_role_name(guild_config) -> str:
    name = str(getattr(guild_config, "muted_role_name", "") or "").strip() if guild_config else ""
    if name:
        return name
    return str(getattr(config, "DEFAULT_MUTED_ROLE_NAME", "mutadokkkj") or "mutadokkkj")


def _get_castigo_role_name(guild_config) -> str:
    name = str(getattr(guild_config, "castigo_role_name", "") or "").strip() if guild_config else ""
    if name:
        return name
    return str(getattr(config, "DEFAULT_CASTIGO_ROLE_NAME", "Castigo") or "Castigo")


def _get_clear_settings(guild_config) -> tuple[int, int, int]:
    default_limit = int(getattr(config, "DEFAULT_CLEAR_PURGE_LIMIT", 0) or 0)
    default_batch_size = int(getattr(config, "DEFAULT_CLEAR_PURGE_BATCH_SIZE", 30) or 30)
    default_delay = int(getattr(config, "DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS", 2) or 2)
    limit = int(getattr(guild_config, "clear_purge_limit", default_limit) or default_limit)
    batch_size = int(getattr(guild_config, "clear_purge_batch_size", default_batch_size) or default_batch_size)
    delay_seconds = int(
        getattr(guild_config, "clear_purge_batch_delay_seconds", default_delay) or default_delay
    )
    return max(0, limit), max(1, batch_size), max(0, delay_seconds)


async def _ensure_mod_access(
    interaction: discord.Interaction, target: discord.Member, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_use_mod_commands(interaction.user, guild_config)
    ):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await _send_ephemeral(interaction, "Nao posso mutar este usuario.")
        return False
    return True


async def _ensure_ban_access(
    interaction: discord.Interaction, target: discord.Member, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_use_ban_command(interaction.user, guild_config)
    ):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await _send_ephemeral(interaction, "Nao posso banir este usuario.")
        return False
    return True


async def _ensure_kick_access(
    interaction: discord.Interaction, target: discord.Member, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_use_kick_command(interaction.user, guild_config)
    ):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await _send_ephemeral(interaction, "Nao posso expulsar este usuario.")
        return False
    return True


async def _ensure_unban_access(interaction: discord.Interaction, guild_config) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_use_ban_command(interaction.user, guild_config)
    ):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    return True


async def _ensure_lock_access(interaction: discord.Interaction, guild_config) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_manage_channels(interaction.user, guild_config)
    ):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    return True


async def _ensure_role_access(
    interaction: discord.Interaction, target: discord.Member, role: discord.Role, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_manage_roles(interaction.user, guild_config)
    ):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if not bot_member or not bot_member.guild_permissions.manage_roles:
        await _send_ephemeral(interaction, "Bot sem permissao para gerenciar cargos.")
        return False
    if interaction.guild.owner_id != interaction.user.id and target.id == interaction.guild.owner_id:
        await _send_ephemeral(interaction, "Nao posso alterar cargos do dono do servidor.")
        return False
    if hierarchy_blocked(interaction.user, target, bot_member):
        await _send_ephemeral(interaction, "Nao posso alterar cargos deste usuario.")
        return False
    if role.is_default():
        await _send_ephemeral(interaction, "Cargo invalido.")
        return False
    if role.managed:
        await _send_ephemeral(interaction, "Nao posso alterar cargos gerenciados.")
        return False
    if role >= bot_member.top_role:
        await _send_ephemeral(interaction, "Meu cargo precisa estar acima desse cargo.")
        return False
    if interaction.guild.owner_id != interaction.user.id and role >= interaction.user.top_role:
        await _send_ephemeral(interaction, "Seu cargo precisa estar acima desse cargo.")
        return False
    return True


def _get_option_value(interaction: discord.Interaction, name: str):
    data = interaction.data or {}
    options = data.get("options", [])
    if options and isinstance(options[0], dict) and "options" in options[0]:
        options = options[0].get("options", [])
    for option in options:
        if option.get("name") == name:
            return option.get("value")
    return None


def _get_autocomplete_member(interaction: discord.Interaction) -> discord.Member | None:
    if interaction.guild is None:
        return None
    raw = _get_option_value(interaction, "usuario")
    try:
        member_id = int(raw)
    except (TypeError, ValueError):
        return None
    return interaction.guild.get_member(member_id)


def _iter_manageable_roles(interaction: discord.Interaction) -> list[discord.Role]:
    if interaction.guild is None:
        return []
    roles = [role for role in interaction.guild.roles if not role.is_default() and not role.managed]
    bot_member = interaction.guild.me
    if bot_member:
        roles = [role for role in roles if role < bot_member.top_role]
    if isinstance(interaction.user, discord.Member) and interaction.guild.owner_id != interaction.user.id:
        roles = [role for role in roles if role < interaction.user.top_role]
    return sorted(roles, key=lambda r: r.position, reverse=True)


def _build_role_choices(roles: list[discord.Role], current: str):
    current = (current or "").lower().strip()
    choices = []
    for role in roles:
        if current and current not in role.name.lower():
            continue
        choices.append(app_commands.Choice(name=role.name, value=str(role.id)))
        if len(choices) >= 25:
            break
    return choices


async def _autocomplete_addcargo(interaction: discord.Interaction, current: str):
    roles = _iter_manageable_roles(interaction)
    member = _get_autocomplete_member(interaction)
    if member:
        roles = [role for role in roles if role not in member.roles]
    return _build_role_choices(roles, current)


async def _autocomplete_removercargo(interaction: discord.Interaction, current: str):
    roles = _iter_manageable_roles(interaction)
    member = _get_autocomplete_member(interaction)
    if member:
        roles = [role for role in roles if role in member.roles]
    return _build_role_choices(roles, current)


def _resolve_role(guild: discord.Guild, value: str) -> discord.Role | None:
    raw = (value or "").strip()
    if raw.startswith("<@&") and raw.endswith(">"):
        raw = raw[3:-1]
    if raw.isdigit():
        role = guild.get_role(int(raw))
        if role:
            return role
    role = discord.utils.get(guild.roles, name=raw)
    if role:
        return role
    raw_lower = raw.lower()
    for role in guild.roles:
        if role.name.lower() == raw_lower:
            return role
    return None


def _get_voice_channel(
    interaction: discord.Interaction, canal: discord.VoiceChannel | discord.StageChannel | None
):
    if canal is not None:
        return canal
    member = interaction.user
    if isinstance(member, discord.Member) and member.voice and member.voice.channel:
        if isinstance(member.voice.channel, (discord.VoiceChannel, discord.StageChannel)):
            return member.voice.channel
    return None


@bot.tree.command(name="castigo", description="Castigo: nao escrever e nao falar")
@app_commands.describe(usuario="Usuario a ser castigado", tempo="Ex: 10m, 2h, 1d", motivo="Motivo")
@command_logger("castigo")
async def castigo(
    interaction: discord.Interaction, usuario: discord.Member, tempo: str | None = None, motivo: str = ""
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_mod_access(interaction, usuario, guild_config):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        raise CommandLogError("Motivo obrigatorio.")
    await safe_defer(interaction)

    castigo_role_id = _get_castigo_role_id(guild_config)
    role = await ensure_punishment_role(
        interaction.guild, _get_castigo_role_name(guild_config), castigo_role_id, "castigo"
    )
    if role in usuario.roles:
        await interaction.followup.send("Este usuario ja esta em castigo.", ephemeral=True)
        return

    existing = await db.get_mute(interaction.guild.id, usuario.id)
    if existing and existing.get("role") == "castigo":
        await interaction.followup.send("Este usuario ja esta em castigo.", ephemeral=True)
        return

    duration_seconds = parse_duration_to_seconds(tempo)
    if tempo and duration_seconds is None:
        await interaction.followup.send("Tempo invalido. Use 10m, 2h, 1d.", ephemeral=True)
        return

    reason = motivo.strip()
    await usuario.add_roles(role, reason=reason)
    if usuario.voice and usuario.voice.channel:
        await set_voice_mute(usuario, True)

    expires_at = time.time() + duration_seconds if duration_seconds else None
    await db.upsert_mute(interaction.guild.id, usuario.id, "castigo", expires_at, reason)

    tempo_text = tempo if duration_seconds else "Permanente"
    embed = _build_embed(
        "Usuario em castigo",
        discord.Color.orange(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Motivo", reason),
            ("Tempo", tempo_text),
        ],
    )

    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Castigo aplicado",
        discord.Color.orange(),
        f"{usuario.mention} castigado por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
    )


@bot.tree.command(name="mutar", description="Mutar: apenas sem falar")
@app_commands.describe(usuario="Usuario a ser mutado", tempo="Ex: 10m, 2h, 1d", motivo="Motivo")
@command_logger("mutar")
async def mutar(
    interaction: discord.Interaction, usuario: discord.Member, tempo: str | None = None, motivo: str = ""
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_mod_access(interaction, usuario, guild_config):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        raise CommandLogError("Motivo obrigatorio.")
    await safe_defer(interaction)

    muted_role_id = _get_muted_role_id(guild_config)
    role = await ensure_punishment_role(
        interaction.guild, _get_muted_role_name(guild_config), muted_role_id, "mutado"
    )
    if role not in usuario.roles:
        reason = motivo.strip()
        duration_seconds = parse_duration_to_seconds(tempo)
        if tempo and duration_seconds is None:
            await interaction.followup.send("Tempo invalido. Use 10m, 2h, 1d.", ephemeral=True)
            return

        existing = await db.get_mute(interaction.guild.id, usuario.id)
        if existing and existing.get("role") == "mutado":
            await interaction.followup.send("Este usuario ja esta mutado.", ephemeral=True)
            return

        await usuario.add_roles(role, reason=reason)
        if usuario.voice and usuario.voice.channel:
            await set_voice_mute(usuario, True)

        expires_at = time.time() + duration_seconds if duration_seconds else None
        await db.upsert_mute(interaction.guild.id, usuario.id, "mutado", expires_at, reason)

        tempo_text = tempo if duration_seconds else "Permanente"
        embed = _build_embed(
            "Usuario mutado",
            discord.Color.orange(),
            [
                ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
                ("Motivo", reason),
                ("Tempo", tempo_text),
            ],
        )

        await interaction.followup.send(embed=embed)

        await log_punishment(
            interaction.guild,
            "Mute aplicado",
            discord.Color.orange(),
            f"{usuario.mention} mutado por {interaction.user.mention}\nMotivo: {reason}",
            guild_config=guild_config,
        )
        return

    await interaction.followup.send("Este usuario ja esta mutado.", ephemeral=True)


@bot.tree.command(name="unmute", description="Remover castigo ou mute")
@app_commands.describe(usuario="Usuario a ser desmutado", motivo="Motivo")
@command_logger("unmute")
async def unmute(interaction: discord.Interaction, usuario: discord.Member, motivo: str | None = None):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_mod_access(interaction, usuario, guild_config):
        return
    await safe_defer(interaction)

    castigo_role_id = _get_castigo_role_id(guild_config)
    role_castigo = await ensure_punishment_role(
        interaction.guild, _get_castigo_role_name(guild_config), castigo_role_id, "castigo"
    )
    muted_role_id = _get_muted_role_id(guild_config)
    role_mutado = await ensure_punishment_role(
        interaction.guild, _get_muted_role_name(guild_config), muted_role_id, "mutado"
    )
    removed_roles = []
    reason = motivo or "Sem motivo"
    if role_castigo in usuario.roles:
        await usuario.remove_roles(role_castigo, reason=reason)
        removed_roles.append("castigo")
    if role_mutado in usuario.roles:
        await usuario.remove_roles(role_mutado, reason=reason)
        removed_roles.append("mutado")
    if usuario.voice and usuario.voice.channel:
        await set_voice_mute(usuario, False)
    if not removed_roles:
        await interaction.followup.send("Este usuario nao esta punido.", ephemeral=True)
        return

    await db.delete_mute(interaction.guild.id, usuario.id)

    embed = _build_embed(
        "Punicao removida",
        discord.Color.green(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Removido", ", ".join(removed_roles)),
            ("Motivo", reason),
        ],
    )

    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Punicao removida",
        discord.Color.green(),
        f"{usuario.mention} despunido por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
    )


@bot.tree.command(name="kick", description="Expulsar um usuario")
@app_commands.describe(usuario="Usuario a ser expulso", motivo="Motivo")
@command_logger("kick")
async def kick(interaction: discord.Interaction, usuario: discord.Member, motivo: str = ""):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_kick_access(interaction, usuario, guild_config):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        raise CommandLogError("Motivo obrigatorio.")
    await safe_defer(interaction)

    try:
        await interaction.guild.kick(usuario, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para expulsar usuarios.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao expulsar usuario. Tente de novo.", ephemeral=True)
        return

    embed = _build_embed(
        "Usuario expulso",
        discord.Color.orange(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Motivo", reason),
        ],
    )
    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Kick aplicado",
        discord.Color.orange(),
        f"{usuario.mention} expulso por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
    )


@bot.tree.command(name="addcargo", description="Adicionar cargo ao usuario")
@app_commands.describe(usuario="Usuario", cargo="Cargo (nome ou escolha)", motivo="Motivo opcional")
@app_commands.autocomplete(cargo=_autocomplete_addcargo)
@command_logger("addcargo")
async def addcargo(
    interaction: discord.Interaction,
    usuario: discord.Member,
    cargo: str,
    motivo: str | None = None,
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if interaction.guild is None:
        await _send_ephemeral(interaction, "Comando disponivel apenas em servidor.")
        return
    role = _resolve_role(interaction.guild, cargo)
    if role is None:
        await _send_ephemeral(interaction, "Cargo invalido.")
        return
    if not await _ensure_role_access(interaction, usuario, role, guild_config):
        return
    if role in usuario.roles:
        await _send_ephemeral(interaction, "Este usuario ja possui este cargo.")
        return
    await safe_defer(interaction)

    reason = (motivo or "Sem motivo").strip() or "Sem motivo"
    try:
        await usuario.add_roles(role, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para adicionar este cargo.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao adicionar o cargo.", ephemeral=True)
        return

    embed = _build_embed(
        "Cargo adicionado",
        discord.Color.green(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Cargo", role.mention),
            ("Motivo", reason),
        ],
    )
    await interaction.followup.send(embed=embed)

    try:
        log_channel = await ensure_log_channel(interaction.guild, LOGS_CARGOS, guild_config=guild_config)
        if log_channel:
            await log_channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        pass


@bot.tree.command(name="removercargo", description="Remover cargo do usuario")
@app_commands.describe(usuario="Usuario", cargo="Cargo (nome ou escolha)", motivo="Motivo opcional")
@app_commands.autocomplete(cargo=_autocomplete_removercargo)
@command_logger("removercargo")
async def removercargo(
    interaction: discord.Interaction,
    usuario: discord.Member,
    cargo: str,
    motivo: str | None = None,
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if interaction.guild is None:
        await _send_ephemeral(interaction, "Comando disponivel apenas em servidor.")
        return
    role = _resolve_role(interaction.guild, cargo)
    if role is None:
        await _send_ephemeral(interaction, "Cargo invalido.")
        return
    if not await _ensure_role_access(interaction, usuario, role, guild_config):
        return
    if role not in usuario.roles:
        await _send_ephemeral(interaction, "Este usuario nao possui este cargo.")
        return
    await safe_defer(interaction)

    reason = (motivo or "Sem motivo").strip() or "Sem motivo"
    try:
        await usuario.remove_roles(role, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para remover este cargo.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao remover o cargo.", ephemeral=True)
        return

    embed = _build_embed(
        "Cargo removido",
        discord.Color.red(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Cargo", role.mention),
            ("Motivo", reason),
        ],
    )
    await interaction.followup.send(embed=embed)

    try:
        log_channel = await ensure_log_channel(interaction.guild, LOGS_CARGOS, guild_config=guild_config)
        if log_channel:
            await log_channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        pass


@bot.tree.command(name="lock", description="Bloquear canal de voz")
@app_commands.describe(canal="Canal de voz (opcional)")
@command_logger("lock")
async def lock(
    interaction: discord.Interaction,
    canal: discord.VoiceChannel | discord.StageChannel | None = None,
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_lock_access(interaction, guild_config):
        return
    channel = _get_voice_channel(interaction, canal)
    if channel is None:
        await _send_ephemeral(interaction, "Entre em uma call ou informe o canal de voz.")
        return
    bot_member = interaction.guild.me if interaction.guild else None
    if not bot_member or not channel.permissions_for(bot_member).manage_channels:
        await _send_ephemeral(interaction, "Sem permissao para gerenciar este canal.")
        return

    overwrite = channel.overwrites_for(channel.guild.default_role)
    if overwrite.connect is False:
        await _send_ephemeral(interaction, "Canal ja esta bloqueado.")
        return
    overwrite.connect = False
    try:
        await channel.set_permissions(channel.guild.default_role, overwrite=overwrite, reason="Lock canal de voz")
    except discord.Forbidden:
        await _send_ephemeral(interaction, "Sem permissao para bloquear este canal.")
        return
    except discord.HTTPException:
        await _send_ephemeral(interaction, "Falha ao bloquear o canal.")
        return

    embed = _build_embed(
        "Canal bloqueado",
        discord.Color.red(),
        [
            ("Canal", channel.mention),
            ("Moderador", interaction.user.mention),
        ],
    )
    await _send_ephemeral_embed(interaction, embed)

    log_channel = await ensure_log_channel(interaction.guild, LOGS_CANAIS, guild_config=guild_config)
    if log_channel:
        await log_channel.send(embed=embed)


@bot.tree.command(name="unlok", description="Desbloquear canal de voz")
@app_commands.describe(canal="Canal de voz (opcional)")
@command_logger("unlok")
async def unlok(
    interaction: discord.Interaction,
    canal: discord.VoiceChannel | discord.StageChannel | None = None,
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_lock_access(interaction, guild_config):
        return
    channel = _get_voice_channel(interaction, canal)
    if channel is None:
        await _send_ephemeral(interaction, "Entre em uma call ou informe o canal de voz.")
        return
    bot_member = interaction.guild.me if interaction.guild else None
    if not bot_member or not channel.permissions_for(bot_member).manage_channels:
        await _send_ephemeral(interaction, "Sem permissao para gerenciar este canal.")
        return

    overwrite = channel.overwrites_for(channel.guild.default_role)
    if overwrite.connect is True:
        await _send_ephemeral(interaction, "Canal ja esta desbloqueado.")
        return
    overwrite.connect = True
    try:
        await channel.set_permissions(channel.guild.default_role, overwrite=overwrite, reason="Unlock canal de voz")
    except discord.Forbidden:
        await _send_ephemeral(interaction, "Sem permissao para desbloquear este canal.")
        return
    except discord.HTTPException:
        await _send_ephemeral(interaction, "Falha ao desbloquear o canal.")
        return

    embed = _build_embed(
        "Canal desbloqueado",
        discord.Color.green(),
        [
            ("Canal", channel.mention),
            ("Moderador", interaction.user.mention),
        ],
    )
    await _send_ephemeral_embed(interaction, embed)

    log_channel = await ensure_log_channel(interaction.guild, LOGS_CANAIS, guild_config=guild_config)
    if log_channel:
        await log_channel.send(embed=embed)


@bot.tree.command(name="ban", description="Banir um usuario")
@app_commands.describe(usuario="Usuario a ser banido", motivo="Motivo", apagar_mensagens="Dias para apagar mensagens (0-7)")
@command_logger("ban")
async def ban(
    interaction: discord.Interaction,
    usuario: discord.Member,
    motivo: str = "",
    apagar_mensagens: app_commands.Range[int, 0, 7] = 0,
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_ban_access(interaction, usuario, guild_config):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        raise CommandLogError("Motivo obrigatorio.")
    await safe_defer(interaction)

    await interaction.guild.ban(usuario, reason=reason, delete_message_days=apagar_mensagens)

    embed = _build_embed(
        "Usuario banido",
        discord.Color.red(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Motivo", reason),
            ("Apagar mensagens", str(apagar_mensagens)),
        ],
    )

    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Ban aplicado",
        discord.Color.red(),
        f"{usuario.mention} banido por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
    )


@bot.tree.command(name="unban", description="Desbanir um usuario")
@app_commands.describe(usuario_id="ID do usuario banido", motivo="Motivo")
@command_logger("unban")
async def unban(
    interaction: discord.Interaction,
    usuario_id: str,
    motivo: str = "",
):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_unban_access(interaction, guild_config):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        raise CommandLogError("Motivo obrigatorio.")
    await safe_defer(interaction)
    raw_id = usuario_id.strip().lstrip("<@!").rstrip(">")
    if not raw_id.isdigit():
        await interaction.followup.send("ID invalido. Use apenas numeros.", ephemeral=True)
        return
    user_obj = discord.Object(id=int(raw_id))
    try:
        ban_entry = await interaction.guild.fetch_ban(user_obj)
    except discord.NotFound:
        await interaction.followup.send("Usuario nao esta banido.", ephemeral=True)
        return
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para desbanir usuarios.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao buscar banimento. Tente de novo.", ephemeral=True)
        return

    try:
        await interaction.guild.unban(ban_entry.user, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para desbanir usuarios.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao desbanir usuario. Tente de novo.", ephemeral=True)
        return

    embed = _build_embed(
        "Usuario desbanido",
        discord.Color.green(),
        [
            ("Usuario", f"{ban_entry.user.mention} ({ban_entry.user.id})"),
            ("Motivo", reason),
        ],
    )
    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Unban aplicado",
        discord.Color.green(),
        f"{ban_entry.user.mention} desbanido por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
    )


@bot.tree.command(name="limpar", description="Limpar mensagens do canal")
@app_commands.describe(quantidade="Quantidade de mensagens (1-200)")
@command_logger("limpar")
async def limpar(interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 200]):
    await safe_defer(interaction)
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_manage_messages(interaction.user, guild_config)
    ):
        await interaction.followup.send("Sem permissao para limpar mensagens.", ephemeral=True)
        return
    limit, batch_size, delay_seconds = _get_clear_settings(guild_config)
    if limit and quantidade > limit:
        await interaction.followup.send(
            f"Limite maximo por operacao: {limit} mensagens.", ephemeral=True
        )
        return
    remaining = quantidade
    total_deleted = 0
    try:
        while remaining > 0:
            batch_size = min(remaining, batch_size)
            try:
                deleted = await interaction.channel.purge(limit=batch_size)
            except discord.NotFound:
                deleted = []
            total_deleted += len(deleted)
            remaining -= batch_size
            if remaining > 0:
                await asyncio.sleep(delay_seconds)
    except discord.Forbidden:
        try:
            await interaction.followup.send(
                "Sem permissao para apagar mensagens neste canal.", ephemeral=True
            )
        except (discord.NotFound, discord.HTTPException):
            pass
        return
    except discord.NotFound:
        try:
            await interaction.followup.send("Algumas mensagens ja foram apagadas.", ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            pass
        return
    try:
        await interaction.followup.send(f"Apagadas {total_deleted} mensagens.", ephemeral=True)
    except (discord.NotFound, discord.HTTPException):
        pass


@bot.tree.command(name="limparall", description="Limpar todas as mensagens do canal")
@command_logger("limparall")
async def limparall(interaction: discord.Interaction):
    await safe_defer(interaction)
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_manage_messages(interaction.user, guild_config)
    ):
        await interaction.followup.send("Sem permissao para limpar mensagens.", ephemeral=True)
        return
    _, batch_size, delay_seconds = _get_clear_settings(guild_config)
    delay_seconds = max(1, int(delay_seconds))
    total_deleted = 0
    try:
        while True:
            try:
                deleted = await interaction.channel.purge(limit=batch_size)
            except discord.NotFound:
                deleted = []
            if not deleted:
                break
            total_deleted += len(deleted)
            if len(deleted) < batch_size:
                break
            await asyncio.sleep(delay_seconds)
    except discord.Forbidden:
        try:
            await interaction.followup.send(
                "Sem permissao para apagar mensagens neste canal.", ephemeral=True
            )
        except (discord.NotFound, discord.HTTPException):
            pass
        return
    except discord.NotFound:
        try:
            await interaction.followup.send("Algumas mensagens ja foram apagadas.", ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            pass
        return
    except discord.HTTPException:
        try:
            await interaction.followup.send("Falha ao apagar mensagens.", ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            pass
        return
    try:
        await interaction.followup.send(f"Apagadas {total_deleted} mensagens.", ephemeral=True)
    except (discord.NotFound, discord.HTTPException):
        pass


@bot.tree.command(name="purge", description="Apagar suas mensagens no canal")
@app_commands.describe(
    quantidade="Quantidade de mensagens (opcional)",
    dias="Limitar aos ultimos dias (opcional)",
)
@command_logger("purge")
async def purge(
    interaction: discord.Interaction,
    quantidade: app_commands.Range[int, 1, 10000] | None = None,
    dias: app_commands.Range[int, 1, 30] | None = None,
):
    await safe_defer(interaction)
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    command_name = getattr(interaction.command, "name", "")
    if not (
        has_command_role(interaction.user, guild_config, command_name)
        or can_manage_messages(interaction.user, guild_config)
    ):
        await _send_ephemeral(interaction, "Sem permissao para limpar mensagens.")
        return
    if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
        await _send_ephemeral(interaction, "Comando disponivel apenas em canais de texto.")
        return
    bot_member = interaction.guild.me if interaction.guild else None
    if bot_member:
        bot_perms = interaction.channel.permissions_for(bot_member)
        if not bot_perms.read_message_history:
            await _send_ephemeral(interaction, "Bot sem permissao para ler historico de mensagens.")
            return
        if not bot_perms.manage_messages:
            await _send_ephemeral(interaction, "Bot sem permissao para apagar mensagens.")
            return
    now = discord.utils.utcnow()
    after = None
    if dias is not None:
        after = now - timedelta(days=dias)
    max_age_seconds = 14 * 24 * 60 * 60
    deleted_total = 0
    bulk: list[discord.Message] = []
    max_to_delete = quantidade
    can_bulk = hasattr(interaction.channel, "delete_messages")

    try:
        async for msg in interaction.channel.history(limit=None, before=interaction.created_at, after=after):
            if max_to_delete is not None and deleted_total >= max_to_delete:
                break
            if msg.author.id != interaction.user.id:
                continue
            age_seconds = (now - msg.created_at).total_seconds()
            if age_seconds >= max_age_seconds or not can_bulk:
                if max_to_delete is not None and deleted_total >= max_to_delete:
                    break
                try:
                    await msg.delete()
                    deleted_total += 1
                except discord.Forbidden:
                    await interaction.followup.send(
                        "Sem permissao para apagar mensagens neste canal.", ephemeral=True
                    )
                    return
                except discord.NotFound:
                    continue
                except discord.HTTPException:
                    await interaction.followup.send("Falha ao apagar mensagens.", ephemeral=True)
                    return
                continue
            bulk.append(msg)
            if max_to_delete is not None and deleted_total + len(bulk) >= max_to_delete:
                remaining = max_to_delete - deleted_total
                to_delete = bulk[:remaining]
                try:
                    await interaction.channel.delete_messages(to_delete)
                except discord.NotFound:
                    to_delete = []
                deleted_total += len(to_delete)
                bulk.clear()
                break
            if len(bulk) >= 100:
                try:
                    await interaction.channel.delete_messages(bulk)
                except discord.NotFound:
                    bulk = []
                deleted_total += len(bulk)
                bulk.clear()
        if bulk:
            if max_to_delete is not None:
                remaining = max_to_delete - deleted_total
                bulk = bulk[:remaining]
            if bulk:
                try:
                    await interaction.channel.delete_messages(bulk)
                except discord.NotFound:
                    bulk = []
                deleted_total += len(bulk)
                bulk.clear()
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para apagar mensagens neste canal.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao apagar mensagens.", ephemeral=True)
        return

    if deleted_total == 0:
        await _send_ephemeral(interaction, "Nenhuma mensagem sua encontrada.")
        return
    await interaction.followup.send(f"Apagadas {deleted_total} mensagens suas.", ephemeral=True)


@bot.tree.command(name="nuke", description="Recriar o canal e apagar todas as mensagens")
@app_commands.describe(motivo="Motivo opcional")
@command_logger("nuke")
async def nuke(interaction: discord.Interaction, motivo: str | None = None):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "moderation", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    if not await _ensure_lock_access(interaction, guild_config):
        return
    if interaction.guild is None or not isinstance(interaction.channel, discord.TextChannel):
        await _send_ephemeral(interaction, "Comando disponivel apenas em canais de texto.")
        return

    channel = interaction.channel
    bot_member = interaction.guild.me
    if not bot_member or not channel.permissions_for(bot_member).manage_channels:
        await _send_ephemeral(interaction, "Sem permissao para gerenciar este canal.")
        return

    await safe_defer(interaction)
    reason = (motivo or "Nuke").strip() or "Nuke"

    try:
        new_channel = await channel.clone(reason=reason)
        await new_channel.edit(position=channel.position, category=channel.category, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para recriar este canal.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao recriar o canal.", ephemeral=True)
        return

    await interaction.followup.send(f"Canal recriado: {new_channel.mention}", ephemeral=True)

    try:
        await channel.delete(reason=reason)
    except discord.Forbidden:
        await interaction.followup.send("Nao consegui apagar o canal antigo.", ephemeral=True)
    except discord.HTTPException:
        await interaction.followup.send("Falha ao apagar o canal antigo.", ephemeral=True)
