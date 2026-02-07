import time
import asyncio
from datetime import timedelta

import discord
from discord import app_commands

from db import repositories as db
import config
from app.bot_instance import bot
from app.discord_helpers import (
    LOGS_CANAIS,
    LOGS_CARGOS,
    ensure_log_channel,
    ensure_punishment_role,
    log_ban_action,
    log_kick_action,
    log_punishment,
)
from app.commands.guard_helpers import ensure_command_ready
from app.commands.interaction_helpers import send_public_followup
from app.commands.moderation_helpers import (
    CASTIGO_ROLE_FALLBACK as _CASTIGO_ROLE_FALLBACK,
    MUTED_ROLE_FALLBACK as _MUTED_ROLE_FALLBACK,
    autocomplete_addcargo as _autocomplete_addcargo,
    autocomplete_removercargo as _autocomplete_removercargo,
    build_embed as _build_embed,
    ensure_ban_access as _ensure_ban_access,
    ensure_kick_access as _ensure_kick_access,
    ensure_lock_access as _ensure_lock_access,
    ensure_mod_access as _ensure_mod_access,
    ensure_role_access as _ensure_role_access,
    ensure_unban_access as _ensure_unban_access,
    get_castigo_role_id as _get_castigo_role_id,
    get_clear_settings as _get_clear_settings,
    get_muted_role_id as _get_muted_role_id,
    get_voice_channel as _get_voice_channel,
    resolve_role as _resolve_role,
    send_ephemeral as _send_ephemeral,
    send_ephemeral_embed as _send_ephemeral_embed,
)
from app.utils import (
    can_manage_messages,
    CommandLogError,
    command_logger,
    get_guild_config_for_interaction,
    has_command_role,
    is_admin,
    safe_defer,
    set_voice_mute,
    user_tag,
)
from utils.timeparse import parse_duration_to_seconds


async def _require_reason(interaction: discord.Interaction, motivo: str | None) -> str:
    reason = (motivo or "").strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        raise CommandLogError("Motivo obrigatorio.")
    return reason


async def _ensure_clear_access(interaction: discord.Interaction, guild_config) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if has_command_role(interaction.user, guild_config, command_name) or can_manage_messages(
        interaction.user, guild_config
    ):
        return True
    await _send_ephemeral(interaction, "Sem permissao para limpar mensagens.")
    return False


async def _get_moderation_config(interaction: discord.Interaction):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_command_ready(interaction, "moderation", guild_config):
        return None
    return guild_config


async def _safe_followup(interaction: discord.Interaction, content: str, ephemeral: bool = True) -> None:
    try:
        await interaction.followup.send(content, ephemeral=ephemeral)
    except (discord.NotFound, discord.HTTPException):
        pass


async def _ensure_admin_only(interaction: discord.Interaction, guild_config) -> bool:
    if is_admin(interaction.user, guild_config):
        return True
    await _send_ephemeral(interaction, "Apenas administradores podem usar este comando.")
    return False


async def _resolve_role_or_reply(
    interaction: discord.Interaction, cargo: str
) -> discord.Role | None:
    if interaction.guild is None:
        await _send_ephemeral(interaction, "Comando disponivel apenas em servidor.")
        return None
    role = _resolve_role(interaction.guild, cargo)
    if role is None:
        await _send_ephemeral(interaction, "Cargo invalido.")
        return None
    return role


def _normalize_reason(motivo: str | None, default: str) -> str:
    return (motivo or default).strip() or default


def _format_duration_text(tempo: str | None, duration_seconds: int | None) -> str:
    return tempo if duration_seconds else "Permanente"


async def _parse_duration_or_reply(
    interaction: discord.Interaction,
    tempo: str | None,
    default_minutes: int,
) -> tuple[int | None, str | None, bool]:
    duration_seconds = parse_duration_to_seconds(tempo)
    if tempo and duration_seconds is None:
        await interaction.followup.send("Tempo invalido. Use 10m, 2h, 1d.", ephemeral=True)
        return None, tempo, False
    if (tempo is None or not str(tempo).strip()) and duration_seconds is None and default_minutes > 0:
        duration_seconds = default_minutes * 60
        tempo = f"{default_minutes}m"
    return duration_seconds, tempo, True


def _get_default_timeout_minutes(guild_config) -> int:
    fallback = int(getattr(config, "DEFAULT_DEFAULT_TIMEOUT_MINUTES", 0) or 0)
    value = int(getattr(guild_config, "default_timeout_minutes", fallback) or 0)
    return max(0, value)


def _build_role_action_embed(
    title: str, color: discord.Color, usuario: discord.Member, role: discord.Role, reason: str
) -> discord.Embed:
    return _build_embed(
        title,
        color,
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Cargo", role.mention),
            ("Motivo", reason),
        ],
    )


def _parse_user_id(raw: str) -> int | None:
    cleaned = raw.strip().lstrip("<@!").rstrip(">")
    if not cleaned.isdigit():
        return None
    return int(cleaned)


async def _ensure_text_channel(
    interaction: discord.Interaction,
) -> discord.TextChannel | None:
    if interaction.guild is None or not isinstance(interaction.channel, discord.TextChannel):
        await _send_ephemeral(interaction, "Comando disponivel apenas em canais de texto.")
        return None
    return interaction.channel


def _resolve_message_channel(
    interaction: discord.Interaction,
) -> discord.abc.Messageable | None:
    channel = interaction.channel
    if isinstance(channel, (discord.TextChannel, discord.Thread)):
        return channel
    voice_text = getattr(channel, "text_channel", None)
    if isinstance(voice_text, discord.TextChannel):
        return voice_text
    if channel is not None and hasattr(channel, "history") and hasattr(channel, "delete_messages"):
        return channel
    return None


async def _apply_role_change(
    interaction: discord.Interaction,
    member: discord.Member,
    role: discord.Role,
    reason: str,
    *,
    add: bool,
    forbidden_message: str,
    error_message: str,
) -> bool:
    try:
        if add:
            await member.add_roles(role, reason=reason)
        else:
            await member.remove_roles(role, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send(forbidden_message, ephemeral=True)
        return False
    except discord.HTTPException:
        await interaction.followup.send(error_message, ephemeral=True)
        return False
    return True


async def _ensure_manage_channel_access(
    interaction: discord.Interaction, channel: discord.abc.GuildChannel
) -> bool:
    bot_member = interaction.guild.me if interaction.guild else None
    if not bot_member or not channel.permissions_for(bot_member).manage_channels:
        await _send_ephemeral(interaction, "Sem permissao para gerenciar este canal.")
        return False
    return True


async def _toggle_voice_connect(
    interaction: discord.Interaction,
    channel: discord.VoiceChannel | discord.StageChannel,
    connect: bool,
    already_message: str,
    forbid_message: str,
    fail_message: str,
    reason: str,
) -> bool:
    overwrite = channel.overwrites_for(channel.guild.default_role)
    if overwrite.connect is connect:
        await _send_ephemeral(interaction, already_message)
        return False
    overwrite.connect = connect
    try:
        await channel.set_permissions(channel.guild.default_role, overwrite=overwrite, reason=reason)
    except discord.Forbidden:
        await _send_ephemeral(interaction, forbid_message)
        return False
    except discord.HTTPException:
        await _send_ephemeral(interaction, fail_message)
        return False
    return True


async def _try_send_role_log(guild: discord.Guild, embed: discord.Embed, guild_config) -> None:
    try:
        log_channel = await ensure_log_channel(guild, LOGS_CARGOS, guild_config=guild_config)
        if log_channel:
            await log_channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        pass


@bot.tree.command(name="castigo", description="Castigo: nao escrever e nao falar")
@app_commands.describe(usuario="Usuario a ser castigado", tempo="Ex: 10m, 2h, 1d", motivo="Motivo")
@command_logger("castigo")
async def castigo(
    interaction: discord.Interaction, usuario: discord.Member, tempo: str | None = None, motivo: str = ""
):
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_mod_access(interaction, usuario, guild_config):
        return
    reason = await _require_reason(interaction, motivo)
    await safe_defer(interaction)

    castigo_role_id = _get_castigo_role_id(guild_config)
    role = await ensure_punishment_role(
        interaction.guild, _CASTIGO_ROLE_FALLBACK, castigo_role_id, "castigo"
    )
    if role is None:
        await interaction.followup.send("Cargo de castigo nao configurado.", ephemeral=True)
        return
    if role in usuario.roles:
        await interaction.followup.send("Este usuario ja esta em castigo.", ephemeral=True)
        return

    existing = await db.get_mute(interaction.guild.id, usuario.id)
    if existing and existing.get("role") == "castigo":
        await interaction.followup.send("Este usuario ja esta em castigo.", ephemeral=True)
        return

    default_minutes = _get_default_timeout_minutes(guild_config)
    duration_seconds, tempo, ok = await _parse_duration_or_reply(
        interaction, tempo, default_minutes
    )
    if not ok:
        return

    await usuario.add_roles(role, reason=reason)
    if usuario.voice and usuario.voice.channel:
        await set_voice_mute(usuario, True)

    expires_at = time.time() + duration_seconds if duration_seconds else None
    await db.upsert_mute(interaction.guild.id, usuario.id, "castigo", expires_at, reason)

    tempo_text = _format_duration_text(tempo, duration_seconds)
    embed = _build_embed(
        "Usuario em castigo",
        discord.Color.orange(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Motivo", reason),
            ("Tempo", tempo_text),
        ],
    )

    await send_public_followup(interaction, guild_config, embed=embed)

    await log_punishment(
        interaction.guild,
        "Castigo aplicado",
        discord.Color.orange(),
        f"{usuario.mention} castigado por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.tree.command(name="unmute", description="Remover castigo ou mute")
@app_commands.describe(usuario="Usuario a ser desmutado", motivo="Motivo")
@command_logger("unmute")
async def unmute(interaction: discord.Interaction, usuario: discord.Member, motivo: str | None = None):
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_mod_access(interaction, usuario, guild_config):
        return
    await safe_defer(interaction)

    castigo_role_id = _get_castigo_role_id(guild_config)
    role_castigo = await ensure_punishment_role(
        interaction.guild, _CASTIGO_ROLE_FALLBACK, castigo_role_id, "castigo"
    )
    muted_role_id = _get_muted_role_id(guild_config)
    role_mutado = await ensure_punishment_role(
        interaction.guild, _MUTED_ROLE_FALLBACK, muted_role_id, "mutado"
    )
    if role_castigo is None and role_mutado is None:
        await interaction.followup.send("Cargos de punicao nao configurados.", ephemeral=True)
        return
    removed_roles = []
    reason = motivo or "Sem motivo"
    if role_castigo and role_castigo in usuario.roles:
        await usuario.remove_roles(role_castigo, reason=reason)
        removed_roles.append("castigo")
    if role_mutado and role_mutado in usuario.roles:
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

    await send_public_followup(interaction, guild_config, embed=embed)

    await log_punishment(
        interaction.guild,
        "Punicao removida",
        discord.Color.green(),
        f"{usuario.mention} despunido por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.tree.command(name="kick", description="Expulsar um usuario")
@app_commands.describe(usuario="Usuario a ser expulso", motivo="Motivo")
@command_logger("kick")
async def kick(interaction: discord.Interaction, usuario: discord.Member, motivo: str = ""):
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_kick_access(interaction, usuario, guild_config):
        return
    reason = await _require_reason(interaction, motivo)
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
    await send_public_followup(interaction, guild_config, embed=embed)

    await log_kick_action(
        interaction.guild,
        "Kick aplicado",
        discord.Color.orange(),
        f"{usuario.mention} expulso por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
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
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    role = await _resolve_role_or_reply(interaction, cargo)
    if role is None:
        return
    if not await _ensure_role_access(interaction, usuario, role, guild_config):
        return
    if role in usuario.roles:
        await _send_ephemeral(interaction, "Este usuario ja possui este cargo.")
        return
    await safe_defer(interaction)

    reason = _normalize_reason(motivo, "Sem motivo")
    if not await _apply_role_change(
        interaction,
        usuario,
        role,
        reason,
        add=True,
        forbidden_message="Sem permissao para adicionar este cargo.",
        error_message="Falha ao adicionar o cargo.",
    ):
        return

    embed = _build_role_action_embed(
        "Cargo adicionado",
        discord.Color.green(),
        usuario,
        role,
        reason,
    )
    await send_public_followup(interaction, guild_config, embed=embed)

    await _try_send_role_log(interaction.guild, embed, guild_config)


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
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    role = await _resolve_role_or_reply(interaction, cargo)
    if role is None:
        return
    if not await _ensure_role_access(interaction, usuario, role, guild_config):
        return
    if role not in usuario.roles:
        await _send_ephemeral(interaction, "Este usuario nao possui este cargo.")
        return
    await safe_defer(interaction)

    reason = _normalize_reason(motivo, "Sem motivo")
    if not await _apply_role_change(
        interaction,
        usuario,
        role,
        reason,
        add=False,
        forbidden_message="Sem permissao para remover este cargo.",
        error_message="Falha ao remover o cargo.",
    ):
        return

    embed = _build_role_action_embed(
        "Cargo removido",
        discord.Color.red(),
        usuario,
        role,
        reason,
    )
    await send_public_followup(interaction, guild_config, embed=embed)

    await _try_send_role_log(interaction.guild, embed, guild_config)


@bot.tree.command(name="lock", description="Bloquear canal de voz")
@app_commands.describe(canal="Canal de voz (opcional)")
@command_logger("lock")
async def lock(
    interaction: discord.Interaction,
    canal: discord.VoiceChannel | discord.StageChannel | None = None,
):
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_lock_access(interaction, guild_config):
        return
    channel = _get_voice_channel(interaction, canal)
    if channel is None:
        await _send_ephemeral(interaction, "Entre em uma call ou informe o canal de voz.")
        return
    if not await _ensure_manage_channel_access(interaction, channel):
        return

    if not await _toggle_voice_connect(
        interaction,
        channel,
        False,
        "Canal ja esta bloqueado.",
        "Sem permissao para bloquear este canal.",
        "Falha ao bloquear o canal.",
        "Lock canal de voz",
    ):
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


@bot.tree.command(name="unlock", description="Desbloquear canal de voz")
@app_commands.describe(canal="Canal de voz (opcional)")
@command_logger("unlock")
async def unlock(
    interaction: discord.Interaction,
    canal: discord.VoiceChannel | discord.StageChannel | None = None,
):
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_lock_access(interaction, guild_config):
        return
    channel = _get_voice_channel(interaction, canal)
    if channel is None:
        await _send_ephemeral(interaction, "Entre em uma call ou informe o canal de voz.")
        return
    if not await _ensure_manage_channel_access(interaction, channel):
        return

    if not await _toggle_voice_connect(
        interaction,
        channel,
        True,
        "Canal ja esta desbloqueado.",
        "Sem permissao para desbloquear este canal.",
        "Falha ao desbloquear o canal.",
        "Unlock canal de voz",
    ):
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
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_ban_access(interaction, usuario, guild_config):
        return
    reason = await _require_reason(interaction, motivo)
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

    await send_public_followup(interaction, guild_config, embed=embed)

    await log_ban_action(
        interaction.guild,
        "Ban aplicado",
        discord.Color.red(),
        f"{usuario.mention} banido por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.tree.command(name="unban", description="Desbanir um usuario")
@app_commands.describe(usuario_id="ID do usuario banido", motivo="Motivo")
@command_logger("unban")
async def unban(
    interaction: discord.Interaction,
    usuario_id: str,
    motivo: str = "",
):
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_unban_access(interaction, guild_config):
        return
    reason = await _require_reason(interaction, motivo)
    await safe_defer(interaction)
    parsed_id = _parse_user_id(usuario_id)
    if parsed_id is None:
        await interaction.followup.send("ID invalido. Use apenas numeros.", ephemeral=True)
        return
    user_obj = discord.Object(id=parsed_id)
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
    await send_public_followup(interaction, guild_config, embed=embed)

    await log_ban_action(
        interaction.guild,
        "Unban aplicado",
        discord.Color.green(),
        f"{ban_entry.user.mention} desbanido por {interaction.user.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.tree.command(name="setusername", description="Alterar nome do bot")
@app_commands.describe(nome="Novo nome do bot")
@command_logger("setusername")
async def setusername(interaction: discord.Interaction, nome: str):
    await safe_defer(interaction, ephemeral=True)
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_admin_only(interaction, guild_config):
        return
    new_name = (nome or "").strip()
    if not new_name:
        await _safe_followup(interaction, "Nome invalido.")
        return
    try:
        await bot.user.edit(username=new_name)
    except discord.HTTPException:
        await _safe_followup(interaction, "Falha ao alterar o nome do bot.")
        return
    await _safe_followup(interaction, "Nome do bot atualizado.")


@bot.tree.command(name="setavatar", description="Alterar avatar do bot")
@app_commands.describe(avatar="Imagem para o avatar do bot")
@command_logger("setavatar")
async def setavatar(interaction: discord.Interaction, avatar: discord.Attachment):
    await safe_defer(interaction, ephemeral=True)
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_admin_only(interaction, guild_config):
        return
    if avatar is None:
        await _safe_followup(interaction, "Envie uma imagem valida.")
        return
    content_type = (avatar.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        await _safe_followup(interaction, "O arquivo precisa ser uma imagem.")
        return
    try:
        data = await avatar.read()
    except discord.HTTPException:
        await _safe_followup(interaction, "Nao foi possivel ler a imagem.")
        return
    try:
        await bot.user.edit(avatar=data)
    except discord.HTTPException:
        await _safe_followup(interaction, "Falha ao alterar o avatar do bot.")
        return
    await _safe_followup(interaction, "Avatar do bot atualizado.")


@bot.tree.command(name="setbanner", description="Alterar banner do bot")
@app_commands.describe(banner="Imagem para o banner do bot (requer Nitro)")
@command_logger("setbanner")
async def setbanner(interaction: discord.Interaction, banner: discord.Attachment):
    await safe_defer(interaction, ephemeral=True)
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_admin_only(interaction, guild_config):
        return
    if banner is None:
        await _safe_followup(interaction, "Envie uma imagem valida.")
        return
    content_type = (banner.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        await _safe_followup(interaction, "O arquivo precisa ser uma imagem.")
        return
    try:
        data = await banner.read()
    except discord.HTTPException:
        await _safe_followup(interaction, "Nao foi possivel ler a imagem.")
        return
    try:
        await bot.user.edit(banner=data)
    except (discord.Forbidden, discord.HTTPException):
        await _safe_followup(
            interaction,
            "Falha ao alterar o banner do bot. Verifique se o bot possui Nitro.",
        )
        return
    await _safe_followup(interaction, "Banner do bot atualizado.")


@bot.tree.command(name="limpar", description="Limpar mensagens do canal")
@app_commands.describe(quantidade="Quantidade de mensagens (1-200)")
@command_logger("limpar")
async def limpar(interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 200]):
    await safe_defer(interaction, ephemeral=True)
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_clear_access(interaction, guild_config):
        return
    limit, batch_size, delay_seconds = _get_clear_settings(guild_config)
    if limit and quantidade > limit:
        await _safe_followup(
            interaction, f"Limite maximo por operacao: {limit} mensagens."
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
        await _safe_followup(interaction, "Sem permissao para apagar mensagens neste canal.")
        return
    except discord.NotFound:
        await _safe_followup(interaction, "Algumas mensagens ja foram apagadas.")
        return
    await _safe_followup(interaction, f"Apagadas {total_deleted} mensagens.")


@bot.tree.command(name="limparall", description="Limpar todas as mensagens do canal")
@command_logger("limparall")
async def limparall(interaction: discord.Interaction):
    await safe_defer(interaction, ephemeral=True)
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_clear_access(interaction, guild_config):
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
        await _safe_followup(interaction, "Sem permissao para apagar mensagens neste canal.")
        return
    except discord.NotFound:
        await _safe_followup(interaction, "Algumas mensagens ja foram apagadas.")
        return
    except discord.HTTPException:
        await _safe_followup(interaction, "Falha ao apagar mensagens.")
        return
    await _safe_followup(interaction, f"Apagadas {total_deleted} mensagens.")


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
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_clear_access(interaction, guild_config):
        return
    target_channel = _resolve_message_channel(interaction)
    if target_channel is None:
        await _send_ephemeral(interaction, "Comando disponivel apenas em canais de texto.")
        return
    bot_member = interaction.guild.me if interaction.guild else None
    if bot_member:
        bot_perms = target_channel.permissions_for(bot_member)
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
    can_bulk = hasattr(target_channel, "delete_messages")

    try:
        async for msg in target_channel.history(limit=None, before=interaction.created_at, after=after):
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
                    await target_channel.delete_messages(to_delete)
                except discord.NotFound:
                    to_delete = []
                deleted_total += len(to_delete)
                bulk.clear()
                break
            if len(bulk) >= 100:
                try:
                    await target_channel.delete_messages(bulk)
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
                    await target_channel.delete_messages(bulk)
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
    guild_config = await _get_moderation_config(interaction)
    if guild_config is None:
        return
    if not await _ensure_lock_access(interaction, guild_config):
        return
    channel = await _ensure_text_channel(interaction)
    if channel is None:
        return
    if not await _ensure_manage_channel_access(interaction, channel):
        return

    await safe_defer(interaction)
    reason = _normalize_reason(motivo, "Nuke")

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

