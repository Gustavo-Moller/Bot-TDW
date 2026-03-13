import os
import time
import secrets
import json
import logging
import re
import unicodedata
import asyncio
from dataclasses import asdict, is_dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import discord
from fastapi import APIRouter, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER

import config
from app.events.messages import NotificationsRoleView
from app.commands.support_tickets import SupportTicketView
from app.commands.insta_verification import InstaVerificationView
from app.vip import revoke_vip_benefits, reconcile_vip_benefits
from app.discord_helpers import LOGS_VIP_EXPIRY, LOGS_VIP_RENEWAL, ensure_log_channel

from db.repositories import (
    get_custom_embed,
    list_custom_embeds,
    create_custom_embed,
    update_custom_embed,
    delete_custom_embed,
    set_custom_embed_sent_message,
    get_guild_config,
    update_guild_config,
    list_vip_members,
    count_vip_members,
    upsert_vip_member,
    deactivate_vip_member,
    delete_vip_member,
    list_active_vip_member_user_ids,
    list_vip_custom_roles,
    get_vip_member,
    extend_vip_member_expiration,
    reduce_vip_member_expiration,
    backfill_active_vip_expirations,
    list_vip_custom_role_ids,
    get_vip_payment_settings,
    upsert_vip_payment_settings,
    get_tenant_owner_sync,
    list_tenant_staff_ids_sync,
    list_member_growth_snapshots,
    upsert_member_growth_snapshot,
    get_guild_active_giveaways,
    get_giveaway,
    count_entries as count_giveaway_entries,
    cancel_giveaway,
)
from panel.auth import require_login
from panel.dependencies import (
    templates,
    template_context,
    _get_guild_or_error,
    _ensure_csrf_token,
    _render_guild_error,
    _safe_text,
    _normalize_embed_color,
    _normalize_image_url_for_send,
    _build_public_base,
    run_in_bot_loop_safe,
    DATA_DIR,
)
from panel.spa import has_spa_build, react_server_path
from panel.helpers import (
    MODULE_OPTIONS,
    ALLOWED_MODULES,
    build_emoji_catalog,
    list_commands,
    parse_category_id,
    parse_channel_id,
    parse_domain_list,
    parse_digit_emoji_map,
    parse_enabled_modules,
    parse_limited_int,
    parse_selected_commands,
    parse_valid_role_ids,
    parse_time_hhmm,
)

from .guild_helpers import (
    _parse_channel_field,
    _parse_channel_fields,
    _parse_category_fields,
    _parse_role_fields,
    _parse_int_fields,
    _parse_float_fields,
    _fix_mojibake,
    _coerce_embed_image_url,
    _default_rules_text,
    _default_booster_text,
    _default_influencer_text,
    _default_notifications_text,
    _build_rules_embed,
    _build_booster_embed,
    _build_influencer_embed,
    _build_notifications_embed,
)

router = APIRouter()
logger = logging.getLogger("panel.guild")

UPLOADS_DIR = os.path.join(DATA_DIR, "panel_uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)

_PUBLISH_SYNC_CACHE_TTL_SECONDS = 25.0
_publish_sync_cache: dict[int, tuple[float, dict[str, dict[str, object]]]] = {}
_GUILD_CONTEXT_CACHE_TTL_SECONDS = 20.0
_guild_context_cache: dict[int, tuple[float, tuple]] = {}


def _invalidate_publish_sync_cache(guild_id: int) -> None:
    _publish_sync_cache.pop(int(guild_id), None)


def _invalidate_guild_context_cache(guild_id: int) -> None:
    _guild_context_cache.pop(int(guild_id), None)


def _growth_timezone() -> timezone | ZoneInfo:
    try:
        return ZoneInfo("America/Sao_Paulo")
    except Exception:
        return timezone.utc


def _growth_last_7_day_keys() -> list[str]:
    tz = _growth_timezone()
    today = datetime.now(tz=tz).date()
    return [(today - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]

# ============================================================================
# Helpers
# ============================================================================

@router.get("/guild/{guild_id}/stats_json")
async def guild_stats_json(
    request: Request,
    guild_id: int,
):
    guild, err = _get_guild_or_error(request, guild_id)
    if err:
        return err

    async def _fetch():
        member_count = int(getattr(guild, "member_count", 0) or 0)

        online_count = 0
        humans_count = 0
        bots_count = 0
        female_count = 0
        male_count = 0
        unknown_gender_count = 0
        if hasattr(guild, "members"):
            members = list(guild.members or [])
            online_count = len([m for m in members if str(m.status) != "offline"])
            humans_count = len([m for m in members if not getattr(m, "bot", False)])
            bots_count = len([m for m in members if getattr(m, "bot", False)])
            for member in members:
                if getattr(member, "bot", False):
                    continue
                gender = _detect_gender_from_member_roles(member)
                if gender == "female":
                    female_count += 1
                elif gender == "male":
                    male_count += 1
                else:
                    unknown_gender_count += 1

        return {
            "member_count": member_count,
            "online_count": online_count,
            "human_count": humans_count,
            "bot_count": bots_count,
            "role_count": len(guild.roles),
            "category_count": len(guild.categories),
            "text_channel_count": len(guild.text_channels),
            "voice_channel_count": len(guild.voice_channels),
            "boost_count": int(guild.premium_subscription_count),
            "gender_female_count": int(female_count),
            "gender_male_count": int(male_count),
            "gender_unknown_count": int(unknown_gender_count),
            "gender_total": int(female_count + male_count + unknown_gender_count),
        }

    stats, err = await run_in_bot_loop_safe(_fetch())
    if err:
        return JSONResponse({"error": str(err)}, status_code=500)

    # Persiste snapshot diario para o grafico de crescimento.
    day_keys = _growth_last_7_day_keys()
    today_key = day_keys[-1]
    current_members = int(stats.get("member_count", 0) or 0)
    try:
        upsert_member_growth_snapshot(guild_id, today_key, current_members)
        snapshots = list_member_growth_snapshots(guild_id, day_keys)
    except Exception:
        logger.exception("Falha ao montar serie de crescimento para guild_id=%s", guild_id)
        snapshots = {}

    # Preenche lacunas com o ultimo valor conhecido (sem inventar crescimento linear).
    growth_points: list[int] = []
    last_value: int | None = None
    for key in day_keys:
        if key in snapshots:
            last_value = int(snapshots[key] or 0)
        if last_value is None:
            last_value = current_members
        growth_points.append(last_value)

    stats["growth_labels"] = ["D-6", "D-5", "D-4", "D-3", "D-2", "Ontem", "Hoje"]
    stats["growth_points"] = growth_points
    stats["growth_day_keys"] = day_keys

    return JSONResponse(stats)

def _guess_image_extension(filename: str | None, content_type: str | None) -> str:
    name = (filename or "").lower().strip()
    if "." in name:
        ext = name.rsplit(".", 1)[-1]
        if ext in {"png", "jpg", "jpeg", "gif", "webp"}:
            return f".{ext}"
    content_type = (content_type or "").lower().strip()
    if content_type == "image/png":
        return ".png"
    if content_type in {"image/jpg", "image/jpeg"}:
        return ".jpg"
    if content_type == "image/gif":
        return ".gif"
    if content_type == "image/webp":
        return ".webp"
    return ".png"


def _is_supported_image_bytes(data: bytes) -> bool:
    raw = bytes(data or b"")
    if len(raw) < 6:
        return False
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if raw.startswith(b"\xff\xd8\xff"):
        return True
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return True
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return True
    return False


def _guild_asset_url(asset) -> str:
    try:
        if asset and getattr(asset, "url", None):
            return str(asset.url)
    except Exception:
        return ""
    return ""


def _normalize_match_text(value: object) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


_GENDER_FEMALE_KEYS = (
    "mulher",
    "feminino",
    "female",
    "girl",
    "garota",
    "menina",
    "mina",
)
_GENDER_MALE_KEYS = (
    "homem",
    "masculino",
    "male",
    "boy",
    "garoto",
    "menino",
    "macho",
)


def _detect_gender_from_member_roles(member: discord.Member) -> str:
    female_score = 0
    male_score = 0
    for role in list(getattr(member, "roles", []) or []):
        role_name = _normalize_match_text(getattr(role, "name", ""))
        if not role_name:
            continue
        for key in _GENDER_FEMALE_KEYS:
            if key in role_name:
                female_score += 1
        for key in _GENDER_MALE_KEYS:
            if key in role_name:
                male_score += 1
    if female_score > male_score and female_score > 0:
        return "female"
    if male_score > female_score and male_score > 0:
        return "male"
    return "unknown"


def _message_has_custom_id_component(message: discord.Message, custom_id: str) -> bool:
    for row in (getattr(message, "components", None) or []):
        for child in (getattr(row, "children", None) or []):
            if str(getattr(child, "custom_id", "") or "") == custom_id:
                return True
    return False


def _message_has_any_component(message: discord.Message) -> bool:
    for row in (getattr(message, "components", None) or []):
        if getattr(row, "children", None):
            return True
    return False


def _message_title_or_author(message: discord.Message) -> str:
    embeds = list(getattr(message, "embeds", None) or [])
    if not embeds:
        return ""
    first = embeds[0]
    title = str(getattr(first, "title", "") or "").strip()
    if title:
        return title
    author = getattr(first, "author", None)
    return str(getattr(author, "name", "") or "").strip()


def _message_matches_signature(
    message: discord.Message,
    *,
    custom_id: str = "",
    title: str = "",
    match_mode: str = "component",
) -> bool:
    if custom_id and _message_has_custom_id_component(message, custom_id):
        return True
    if not title:
        return False
    expected = _normalize_match_text(title)
    current = _normalize_match_text(_message_title_or_author(message))
    if not (expected and current and expected == current):
        return False
    mode = str(match_mode or "").strip().lower()
    if mode == "title":
        return True
    return _message_has_any_component(message)


def _publish_sync_specs(config_obj) -> dict[str, dict[str, object]]:
    return {
        "rules": {
            "channel_id": int(getattr(config_obj, "rules_channel_id", 0) or 0),
            "title": "Regras",
            "match_mode": "title",
            "custom_id": "",
        },
        "booster": {
            "channel_id": int(getattr(config_obj, "booster_channel_id", 0) or 0),
            "title": "Seja Booster",
            "match_mode": "title",
            "custom_id": "",
        },
        "influencer": {
            "channel_id": int(getattr(config_obj, "influencer_channel_id", 0) or 0),
            "title": "Seja Influencer",
            "match_mode": "title",
            "custom_id": "",
        },
        "notifications": {
            "channel_id": int(getattr(config_obj, "notifications_channel_id", 0) or 0),
            "title": "NCT - Notificacoes",
            "match_mode": "title",
            "custom_id": "",
        },
        "support": {
            "channel_id": int(getattr(config_obj, "support_form_channel_id", 0) or 0),
            "title": "Suporte",
            "match_mode": "component",
            "custom_id": "support_ticket_select_type",
        },
        "insta_verification": {
            "channel_id": int(
                getattr(config_obj, "insta_verification_form_channel_id", 0) or 0
            ),
            "title": "Verificação",
            "match_mode": "component",
            "custom_id": "insta_verification_open",
        },
    }


async def _count_published_messages(
    guild: discord.Guild,
    *,
    channel_id: int,
    custom_id: str = "",
    title: str = "",
    match_mode: str = "component",
) -> tuple[int, str]:
    if int(channel_id or 0) <= 0:
        return 0, "missing_channel"
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return 0, "invalid_channel"

    async def _count_from_history() -> int:
        me = guild.me
        me_id = int(getattr(me, "id", 0) or 0)
        count = 0
        async for message in channel.history(limit=80):
            if me_id > 0 and int(getattr(message.author, "id", 0) or 0) != me_id:
                continue
            if _message_matches_signature(
                message,
                custom_id=custom_id,
                title=title,
                match_mode=match_mode,
            ):
                count += 1
        return count

    count, loop_err = await run_in_bot_loop_safe(_count_from_history())
    if loop_err:
        try:
            return int(await _count_from_history()), "ok"
        except Exception:
            return 0, str(loop_err)
    return int(count or 0), "ok"


async def _cleanup_duplicate_published_messages(
    guild: discord.Guild,
    *,
    channel_id: int,
    custom_id: str = "",
    title: str = "",
    match_mode: str = "component",
) -> tuple[int, str]:
    if int(channel_id or 0) <= 0:
        return 0, "missing_channel"
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return 0, "invalid_channel"

    async def _cleanup_from_history() -> int:
        me = guild.me
        me_id = int(getattr(me, "id", 0) or 0)
        matches: list[discord.Message] = []
        async for message in channel.history(limit=80):
            if me_id > 0 and int(getattr(message.author, "id", 0) or 0) != me_id:
                continue
            if _message_matches_signature(
                message,
                custom_id=custom_id,
                title=title,
                match_mode=match_mode,
            ):
                matches.append(message)
        removed = 0
        for message in matches[1:]:
            try:
                await message.delete()
                removed += 1
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                pass
        return removed

    removed, loop_err = await run_in_bot_loop_safe(_cleanup_from_history())
    if loop_err:
        try:
            return int(await _cleanup_from_history()), "ok"
        except Exception:
            return 0, str(loop_err)
    return int(removed or 0), "ok"


async def _build_publish_sync_status(guild: discord.Guild, config_obj) -> dict[str, dict[str, object]]:
    checks = _publish_sync_specs(config_obj)
    status: dict[str, dict[str, object]] = {}
    keys = list(checks.keys())
    tasks = [
        _count_published_messages(
            guild,
            channel_id=int(checks[key]["channel_id"]),
            custom_id=str(checks[key]["custom_id"]),
            title=str(checks[key]["title"]),
            match_mode=str(checks[key]["match_mode"]),
        )
        for key in keys
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    for key, result in zip(keys, results):
        if isinstance(result, Exception):
            count, state = 0, str(result)
        else:
            count, state = result
        synced = int(count or 0) == 1 and state == "ok"
        status[key] = {
            "state": state,
            "count": int(count or 0),
            "synced": bool(synced),
            "has_duplicates": bool(int(count or 0) > 1),
            "missing": bool(int(count or 0) == 0),
        }
    return status


async def _get_publish_sync_status_cached(guild: discord.Guild, config_obj) -> dict[str, dict[str, object]]:
    guild_id = int(getattr(guild, "id", 0) or 0)
    if guild_id <= 0:
        return await _build_publish_sync_status(guild, config_obj)
    now = time.time()
    cached = _publish_sync_cache.get(guild_id)
    if cached and (now - float(cached[0])) <= _PUBLISH_SYNC_CACHE_TTL_SECONDS:
        return dict(cached[1] or {})
    status = await _build_publish_sync_status(guild, config_obj)
    _publish_sync_cache[guild_id] = (now, dict(status or {}))
    return status


_EMBED_FIELD_MAP: dict[str, dict[str, str]] = {
    "rules": {
        "text": "rules_embed_text",
        "image": "rules_embed_image_url",
    },
    "booster": {
        "text": "booster_embed_text",
        "image": "booster_embed_image_url",
    },
    "influencer": {
        "text": "influencer_embed_text",
        "image": "influencer_embed_image_url",
    },
    "notifications": {
        "text": "notifications_embed_text",
        "image": "notifications_embed_image_url",
    },
    "support": {
        "text": "support_embed_text",
        "image": "support_embed_image_url",
        "color": "support_embed_color",
    },
    "insta_verification": {
        "text": "insta_verification_embed_text",
        "image": "insta_verification_embed_image_url",
        "color": "insta_verification_embed_color",
    },
}


def _hex_color_from_embed(embed: discord.Embed | None) -> str:
    if embed is None:
        return ""
    try:
        color = getattr(embed, "color", None)
        value = int(getattr(color, "value", 0) or 0)
    except Exception:
        return ""
    if value <= 0:
        return ""
    return f"#{value:06x}"


async def _find_latest_published_embed_payload(
    guild: discord.Guild,
    *,
    channel_id: int,
    custom_id: str = "",
    title: str = "",
    match_mode: str = "component",
) -> dict[str, str] | None:
    if int(channel_id or 0) <= 0:
        return None
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return None

    async def _read_history():
        me = guild.me
        me_id = int(getattr(me, "id", 0) or 0)
        async for message in channel.history(limit=80):
            if me_id > 0 and int(getattr(message.author, "id", 0) or 0) != me_id:
                continue
            if not _message_matches_signature(
                message,
                custom_id=custom_id,
                title=title,
                match_mode=match_mode,
            ):
                continue
            embeds = list(getattr(message, "embeds", None) or [])
            if not embeds:
                continue
            first = embeds[0]
            image_url = ""
            try:
                image_url = str(getattr(getattr(first, "image", None), "url", "") or "").strip()
            except Exception:
                image_url = ""
            return {
                "text": str(getattr(first, "description", "") or "").strip(),
                "image_url": image_url,
                "color": _hex_color_from_embed(first),
            }
        return None

    payload, loop_err = await run_in_bot_loop_safe(_read_history())
    if loop_err:
        try:
            return await _read_history()
        except Exception:
            return None
    return payload if isinstance(payload, dict) else None


async def _backfill_missing_embed_fields_from_published_messages(guild: discord.Guild, config_obj):
    specs = _publish_sync_specs(config_obj)
    updates: dict[str, str] = {}

    for key, fields in _EMBED_FIELD_MAP.items():
        text_field = fields.get("text", "")
        image_field = fields.get("image", "")
        color_field = fields.get("color", "")
        current_text = str(getattr(config_obj, text_field, "") or "").strip()
        current_image = str(getattr(config_obj, image_field, "") or "").strip()
        current_color = str(getattr(config_obj, color_field, "") or "").strip() if color_field else ""
        needs_text = not current_text
        needs_image = not current_image
        needs_color = bool(color_field) and not current_color

        if not (needs_text or needs_image or needs_color):
            continue

        spec = specs.get(key) or {}
        payload = await _find_latest_published_embed_payload(
            guild,
            channel_id=int(spec.get("channel_id") or 0),
            custom_id=str(spec.get("custom_id") or ""),
            title=str(spec.get("title") or ""),
            match_mode=str(spec.get("match_mode") or "component"),
        )
        if not payload:
            continue

        if needs_text and str(payload.get("text") or "").strip():
            updates[text_field] = str(payload.get("text") or "").strip()
        if needs_image and str(payload.get("image_url") or "").strip():
            updates[image_field] = str(payload.get("image_url") or "").strip()
        if needs_color and str(payload.get("color") or "").strip():
            updates[color_field] = _normalize_embed_color(str(payload.get("color") or ""))

    if not updates:
        return config_obj
    try:
        return await update_guild_config(int(guild.id), updates)
    except Exception:
        logger.exception(
            "Falha ao auto-backfill de embeds a partir de mensagens publicadas para guild_id=%s",
            int(getattr(guild, "id", 0) or 0),
        )
        return config_obj

_SECTION_ALIASES = {
    "overview": "sec-overview",
    "dashboard": "sec-overview",
    "stats": "sec-overview",
    "basico": "sec-basico",
    "canais": "sec-canais",
    "embeds": "sec-embeds",
    "boas": "sec-boas",
    "boas-vindas": "sec-boas",
    "boasvindas": "sec-boas",
    "tempos": "sec-tempos",
    "admins": "sec-admins",
    "modulos": "sec-modulos",
    "m????dulos": "sec-modulos",
    "slash": "sec-slash",
    "perms": "sec-perms",
    "permissoes": "sec-perms",
    "permiss????es": "sec-perms",
    "vip": "sec-vip",
    "seguranca": "sec-seguranca",
    "seguran????a": "sec-seguranca",
    "avancado": "sec-avancado",
    "avan????ado": "sec-avancado",
}

_ALLOWED_SECTIONS = set(_SECTION_ALIASES.values())

def _normalize_section(value) -> str:
    value = str(value or "").strip()
    if value in _ALLOWED_SECTIONS:
        return value
    return _SECTION_ALIASES.get(value, "sec-overview")


def _wants_json_response(request: Request) -> bool:
    requested_with = str(request.headers.get("x-requested-with") or "").lower()
    accept = str(request.headers.get("accept") or "").lower()
    return requested_with in {"fetch", "xmlhttprequest"} or "application/json" in accept

def _section_slug(value: str) -> str:
    value = _normalize_section(value)
    return value.replace("sec-", "", 1)


def _default_support_form_embed_text(guild_config=None) -> str:
    hours_start = str(getattr(guild_config, "support_business_hours_start", "13:00") or "13:00")
    hours_end = str(getattr(guild_config, "support_business_hours_end", "23:00") or "23:00")
    return (
        "Alguem no servidor esta te incomodando?\n"
        "Utilize esse sistema para reportar um membro ou pedir suporte.\n\n"
        "**Como usar:**\n"
        "01 Escolha uma das opcoes abaixo;\n"
        "02 Preencha o formulario;\n"
        "03 Aguarde nosso atendimento.\n\n"
        f"Horario de atendimento garantido: {hours_start} ate as {hours_end}."
    )


def _default_insta_verification_embed_text() -> str:
    return (
        "A verificação garante a veracidade das postagens.\n"
        "Verifique-se para ter acesso aos canais de mídia.\n\n"
        "**Como funciona?**\n"
        "01 Você deverá mostrar seu rosto para um admin;\n"
        "02 Ninguém terá acesso às provas da sua verificação.\n\n"
        "Este canal é exclusivo para fotos do seu próprio rosto.\n"
        "Evite postar imagens de terceiros e conteúdo enganoso.\n"
        "O descumprimento pode resultar em remoção da verificação."
    )


def _format_ts(ts: float | None) -> str:
    if not ts:
        return "-"
    try:
        dt_local = datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(ZoneInfo("America/Sao_Paulo"))
        return dt_local.strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OSError):
        return "-"


def _build_active_giveaways_payload(guild, channels) -> list[dict]:
    active_giveaways_raw = get_guild_active_giveaways(int(guild.id)) if guild else []
    channel_name_map = {int(ch.id): str(ch.name) for ch in (channels or [])}
    active_giveaways: list[dict] = []
    now_ts = time.time()
    for giveaway in active_giveaways_raw:
        giveaway_id = int(giveaway.get("id") or 0)
        channel_id = int(giveaway.get("channel_id") or 0)
        host_id = int(giveaway.get("host_id") or 0)
        ends_at = float(giveaway.get("ends_at") or 0.0)
        remaining_seconds = max(0, int(ends_at - now_ts))
        remaining_minutes = remaining_seconds // 60
        host_member = guild.get_member(host_id) if guild else None
        host_label = (
            str(getattr(host_member, "display_name", "") or "")
            or str(getattr(host_member, "name", "") or "")
            or f"ID {host_id}"
        )
        active_giveaways.append(
            {
                "id": giveaway_id,
                "prize": str(giveaway.get("prize") or ""),
                "winners_count": int(giveaway.get("winners_count") or 1),
                "channel_id": channel_id,
                "channel_name": channel_name_map.get(channel_id, f"canal-{channel_id}"),
                "host_id": host_id,
                "host_label": host_label,
                "entries_count": int(count_giveaway_entries(giveaway_id)),
                "ends_at_ts": float(ends_at),
                "ends_at_label": _format_ts(ends_at),
                "remaining_minutes": int(remaining_minutes),
            }
        )
    return active_giveaways


def _present_vip_source(source: object) -> str:
    raw = str(source or "").strip().lower()
    if not raw:
        return "desconhecida"
    if raw.startswith("payment_") or raw in {"webhook", "button_recheck", "button_cancel", "scheduler"}:
        return "mercado_pago"
    if raw.startswith("painel") or raw in {"manual", "comando", "automatico"}:
        return "manual"
    return raw


def _parse_extend_days(raw: object) -> int | None:
    text = str(raw or "").strip()
    if not text or not text.isdigit():
        return None
    value = int(text)
    if value < 1 or value > 3650:
        return None
    return value


def _parse_brl_amount(raw: object) -> str | None:
    text = str(raw or "").strip().replace("R$", "").replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if value < 0.01:
        return None
    return f"{value:.2f}"


GUILD_CHANNEL_FIELD_NAMES = [
    "log_channel_id",
    "command_channel_id",
    "welcome_channel_id",
    "suggestion_channel_id",
    "rules_channel_id",
    "booster_channel_id",
    "influencer_channel_id",
    "notifications_channel_id",
    "support_form_channel_id",
    "support_ticket_channel_id",
    "support_ticket_log_channel_id",
    "insta_verification_form_channel_id",
    "insta_verification_ticket_channel_id",
    "insta_verification_log_channel_id",
    "insta_boys_channel_id",
    "insta_girls_channel_id",
    "member_topic_channel_id",
    "vip_expiry_log_channel_id",
    "vip_renewal_log_channel_id",
]

GUILD_ROLE_FIELD_NAMES = [
    "castigo_role_id",
    "muted_role_id",
    "notifications_role_id",
    "shawty_role_id",
]

GUILD_INT_FIELD_SPECS = [
    ("welcome_delete_seconds", 0, 86400),
    ("command_delete_seconds", 0, 86400),
    ("default_timeout_minutes", 0, 10080),
    ("invites_fetch_cooldown_seconds", 0, 3600),
    ("audit_log_cache_seconds", 0, 3600),
    ("channel_audit_cache_seconds", 0, 3600),
    ("voice_audit_delay_seconds", 0, 60),
    ("voice_audit_max_age_seconds", 0, 120),
    ("voice_call_min_seconds", 0, 86400),
    ("clear_purge_limit", 0, 10000),
    ("clear_purge_batch_size", 1, 100),
    ("clear_purge_batch_delay_seconds", 0, 30),
    ("call_time_delete_seconds", 0, 86400),
    ("top_call_delete_seconds", 0, 86400),
    ("vip_expiry_notice_window_seconds", 60, 86400),
    ("member_topic_cooldown_seconds", 0, 3600),
    ("anti_spam_message_limit", 2, 50),
    ("anti_spam_window_seconds", 2, 120),
    ("anti_spam_timeout_minutes", 0, 1440),
    ("anti_link_timeout_minutes", 0, 1440),
    ("anti_role_delete_limit", 1, 50),
    ("anti_role_delete_window_minutes", 1, 120),
    ("anti_kick_limit", 1, 50),
    ("anti_kick_window_minutes", 1, 120),
    ("anti_ban_limit", 1, 50),
    ("anti_ban_window_minutes", 1, 120),
    ("anti_channel_delete_limit", 1, 50),
    ("anti_channel_delete_window_minutes", 1, 120),
    ("min_account_age_days", 0, 3650),
    ("xp_message_points", 0, 1000),
    ("xp_message_batch_size", 1, 1000),
    ("xp_message_batch_points", 0, 1000),
    ("xp_message_cooldown_seconds", 0, 3600),
    ("xp_voice_points_per_hour", 0, 10000),
]


def _normalize_protection_action(raw_value: object, default: str = "remove_roles") -> str:
    value = str(raw_value or "").strip().lower()
    allowed = {"none", "remove_roles", "kick", "ban", "timeout"}
    if value in allowed:
        return value
    return default


def _preserve_or_current(config_obj, name: str, value):
    if value is None:
        return getattr(config_obj, name, None)
    return value


def _preserve_mapping(config_obj, data: dict[str, object]) -> dict[str, object]:
    return {key: _preserve_or_current(config_obj, key, value) for key, value in data.items()}


def _parse_vip_settings(
    *,
    guild: discord.Guild,
    form,
    vip_role_ids: list[int],
    current_vip_settings: dict[str, object] | None,
    errors: list[str],
) -> dict[str, dict[str, object]]:
    current_map = (
        dict(current_vip_settings)
        if isinstance(current_vip_settings, dict)
        else {}
    )

    role_ids: set[int] = {int(role_id) for role_id in (vip_role_ids or []) if int(role_id)}
    for key in list(form.keys()):
        name = str(key or "").strip()
        match = re.match(r"^vip_(?:call_category|shawty_limit|allow_shawty)_(\d+)$", name)
        if match:
            role_ids.add(int(match.group(1)))
    for key in list(current_map.keys()):
        key_txt = str(key or "").strip()
        if key_txt.isdigit():
            role_ids.add(int(key_txt))

    vip_settings: dict[str, dict[str, object]] = {}
    for role_id in sorted(role_ids):
        role_key = str(role_id)
        current_cfg = current_map.get(role_key) if isinstance(current_map.get(role_key), dict) else {}

        raw_category = form.get(f"vip_call_category_{role_id}")
        if raw_category is None:
            call_category_id = int(current_cfg.get("call_category_id", 0) or 0)
        else:
            call_category_id, err = parse_category_id(
                guild,
                raw_category,
                f"vip_call_category_{role_id}",
            )
            if err:
                errors.append(err)
                call_category_id = 0

        raw_limit = form.get(f"vip_shawty_limit_{role_id}")
        if raw_limit is None:
            shawty_limit = int(current_cfg.get("shawty_limit", 0) or 0)
        elif raw_limit == "":
            shawty_limit = 0
        else:
            shawty_limit, err = parse_limited_int(raw_limit, 0, 50)
            if err:
                errors.append(f"vip_shawty_limit_{role_id}: {err}")
                shawty_limit = 0

        raw_allow = form.get(f"vip_allow_shawty_{role_id}")
        if raw_allow is None:
            allow_shawty = bool(current_cfg.get("allow_shawty", False))
        else:
            allow_shawty = bool(raw_allow)

        vip_settings[role_key] = {
            "call_category_id": int(call_category_id or 0),
            "shawty_limit": int(shawty_limit or 0),
            "allow_shawty": bool(allow_shawty),
        }
    return vip_settings


def _parse_boolean_fields(form, field_names: list[str]) -> dict[str, bool]:
    return {name: bool(form.get(name)) for name in field_names}


def _parse_command_role_ids(guild: discord.Guild, form, commands: list[dict]) -> dict[str, list[int]]:
    command_role_ids: dict[str, list[int]] = {}
    for cmd in commands:
        key = f"command_roles_{cmd['name']}"
        selected = parse_valid_role_ids(guild, form.getlist(key))
        if selected:
            command_role_ids[cmd["name"]] = selected
    return command_role_ids


def _parse_support_types(raw_value: object) -> list[str]:
    return [
        item.strip()
        for item in str(raw_value or "").replace(",", "\n").splitlines()
        if item.strip()
    ]


def _parse_role_and_module_selections(guild: discord.Guild, form) -> dict[str, object]:
    return {
        "admin_user_ids": [],
        "admin_role_ids": parse_valid_role_ids(guild, form.getlist("admin_role_ids")),
        "support_staff_role_ids": parse_valid_role_ids(
            guild, form.getlist("support_staff_role_ids")
        ),
        "insta_verification_staff_role_ids": parse_valid_role_ids(
            guild, form.getlist("insta_verification_staff_role_ids")
        ),
        "vip_role_ids": parse_valid_role_ids(guild, form.getlist("vip_role_ids")),
        "enabled_modules": parse_enabled_modules(form.getlist("enabled_modules"), ALLOWED_MODULES),
    }


def _parse_policy_fields(form, errors: list[str]) -> dict[str, object]:
    anti_link_allowed_domains = parse_domain_list(form.get("anti_link_allowed_domains"))
    anti_role_delete_action = _normalize_protection_action(form.get("anti_role_delete_action"))
    anti_kick_action = _normalize_protection_action(form.get("anti_kick_action"))
    anti_ban_action = _normalize_protection_action(form.get("anti_ban_action"))
    anti_channel_delete_action = _normalize_protection_action(form.get("anti_channel_delete_action"))
    voice_chat_cleanup_time, err = parse_time_hhmm(
        form.get("voice_chat_cleanup_time"),
        config.DEFAULT_VOICE_CHAT_CLEANUP_TIME,
    )
    if err:
        errors.append(f"voice_chat_cleanup_time: {err}")
    support_business_hours_start, err = parse_time_hhmm(
        form.get("support_business_hours_start"),
        str(config.DEFAULT_SUPPORT_BUSINESS_HOURS_START or "13:00"),
    )
    if err:
        errors.append(f"support_business_hours_start: {err}")
    support_business_hours_end, err = parse_time_hhmm(
        form.get("support_business_hours_end"),
        str(config.DEFAULT_SUPPORT_BUSINESS_HOURS_END or "23:00"),
    )
    if err:
        errors.append(f"support_business_hours_end: {err}")
    insta_verification_business_hours_start, err = parse_time_hhmm(
        form.get("insta_verification_business_hours_start"),
        str(config.DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_START or "13:00"),
    )
    if err:
        errors.append(f"insta_verification_business_hours_start: {err}")
    insta_verification_business_hours_end, err = parse_time_hhmm(
        form.get("insta_verification_business_hours_end"),
        str(config.DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_END or "23:00"),
    )
    if err:
        errors.append(f"insta_verification_business_hours_end: {err}")
    return {
        "anti_link_allowed_domains": anti_link_allowed_domains,
        "anti_role_delete_action": anti_role_delete_action,
        "anti_kick_action": anti_kick_action,
        "anti_ban_action": anti_ban_action,
        "anti_channel_delete_action": anti_channel_delete_action,
        "voice_chat_cleanup_time": voice_chat_cleanup_time,
        "support_business_hours_start": support_business_hours_start,
        "support_business_hours_end": support_business_hours_end,
        "insta_verification_business_hours_start": insta_verification_business_hours_start,
        "insta_verification_business_hours_end": insta_verification_business_hours_end,
    }


def _parse_embed_form_fields(form) -> dict[str, str]:
    default_color = _normalize_embed_color(form.get("default_embed_color")) or "#5865f2"
    return {
        "rules_embed_text": _safe_text(form.get("rules_embed_text"), 4000, ""),
        "rules_embed_image_url": _safe_text(form.get("rules_embed_image_url"), 500, ""),
        "booster_embed_text": _safe_text(form.get("booster_embed_text"), 4000, ""),
        "booster_embed_image_url": _safe_text(form.get("booster_embed_image_url"), 500, ""),
        "influencer_embed_text": _safe_text(form.get("influencer_embed_text"), 4000, ""),
        "influencer_embed_image_url": _safe_text(form.get("influencer_embed_image_url"), 500, ""),
        "notifications_embed_text": _safe_text(form.get("notifications_embed_text"), 4000, ""),
        "notifications_embed_image_url": _safe_text(form.get("notifications_embed_image_url"), 500, ""),
        "support_embed_text": _safe_text(form.get("support_embed_text"), 4000, ""),
        "support_embed_image_url": _safe_text(form.get("support_embed_image_url"), 500, ""),
        "support_embed_color": _normalize_embed_color(form.get("support_embed_color")) or default_color,
        "insta_verification_embed_text": _safe_text(form.get("insta_verification_embed_text"), 4000, ""),
        "insta_verification_embed_image_url": _safe_text(form.get("insta_verification_embed_image_url"), 500, ""),
        "insta_verification_embed_color": _normalize_embed_color(form.get("insta_verification_embed_color")) or default_color,
        "default_embed_color": default_color,
    }


def _build_basic_payload(
    *,
    prefix: str,
    language: str,
    welcome_message_text: str,
    welcome_message_prefix: str,
    member_topic_template: str,
) -> dict[str, object]:
    return {
        "prefix": prefix,
        "language": language,
        "welcome_message_text": welcome_message_text,
        "welcome_message_prefix": welcome_message_prefix,
        "member_topic_template": member_topic_template,
    }


def _parse_and_preserve_core_fields(
    *,
    guild: discord.Guild,
    form,
    config_obj,
    errors: list[str],
) -> dict[str, object]:
    channel_fields = _parse_channel_fields(guild, form, GUILD_CHANNEL_FIELD_NAMES, errors)
    role_fields = _parse_role_fields(guild, form, GUILD_ROLE_FIELD_NAMES, errors)
    category_fields = _parse_category_fields(guild, form, ["log_category_id"], errors)
    anti_role_delete_log_channel_id = _parse_channel_field(
        guild, form, "anti_role_delete_log_channel_id", errors
    )
    anti_kick_log_channel_id = _parse_channel_field(
        guild, form, "anti_kick_log_channel_id", errors
    )
    anti_ban_log_channel_id = _parse_channel_field(
        guild, form, "anti_ban_log_channel_id", errors
    )
    anti_channel_delete_log_channel_id = _parse_channel_field(
        guild, form, "anti_channel_delete_log_channel_id", errors
    )
    int_fields = _parse_int_fields(form, GUILD_INT_FIELD_SPECS, errors)
    float_fields = _parse_float_fields(form, [], errors)

    return {
        "channel_fields": _preserve_mapping(config_obj, channel_fields),
        "role_fields": _preserve_mapping(config_obj, role_fields),
        "category_fields": _preserve_mapping(config_obj, category_fields),
        "int_fields": _preserve_mapping(config_obj, int_fields),
        "float_fields": _preserve_mapping(config_obj, float_fields),
        "anti_role_delete_log_channel_id": _preserve_or_current(
            config_obj,
            "anti_role_delete_log_channel_id",
            anti_role_delete_log_channel_id,
        ),
        "anti_kick_log_channel_id": _preserve_or_current(
            config_obj,
            "anti_kick_log_channel_id",
            anti_kick_log_channel_id,
        ),
        "anti_ban_log_channel_id": _preserve_or_current(
            config_obj,
            "anti_ban_log_channel_id",
            anti_ban_log_channel_id,
        ),
        "anti_channel_delete_log_channel_id": _preserve_or_current(
            config_obj,
            "anti_channel_delete_log_channel_id",
            anti_channel_delete_log_channel_id,
        ),
    }


def _parse_member_topic_digit_emoji_ids(
    *,
    form,
    guild_emoji_ids: set[int],
    current_map: dict[str, str] | None,
    errors: list[str],
) -> dict[str, str]:
    member_topic_digit_emoji_ids: dict[str, str] = {}
    has_digit_select_fields = False
    for digit in range(10):
        field_name = f"member_topic_digit_emoji_{digit}"
        raw_value = form.get(field_name)
        if raw_value is None:
            continue
        has_digit_select_fields = True
        value = str(raw_value).strip()
        if not value:
            continue
        if not value.isdigit():
            errors.append(f"{field_name}: valor invalido")
            continue
        emoji_id = int(value)
        if emoji_id not in guild_emoji_ids:
            errors.append(f"{field_name}: emoji nao encontrado neste servidor")
            continue
        member_topic_digit_emoji_ids[str(digit)] = str(emoji_id)
    if has_digit_select_fields:
        return member_topic_digit_emoji_ids

    raw_map = form.get("member_topic_digit_emoji_ids")
    if raw_map in {None, ""}:
        return dict(current_map or {})

    parsed_map, err = parse_digit_emoji_map(raw_map)
    if err:
        errors.append(f"member_topic_digit_emoji_ids: {err}")
        return dict(current_map or {})
    return parsed_map


def _parse_checkbox_with_default(form, field_name: str, default: bool) -> bool:
    values = list(form.getlist(field_name) or [])
    if not values:
        return bool(default)
    raw = str(values[-1] or "").strip().lower()
    return raw in {"1", "true", "on", "yes"}


def _log_guild_save_payload(
    *,
    request: Request,
    guild: discord.Guild,
    active_section: str,
    prefix: str,
    language: str,
    role_fields: dict[str, object],
    channel_fields: dict[str, object],
    form,
) -> None:
    logger.info(
        json.dumps(
            {
                "event": "guild.save.payload",
                "request_id": str(getattr(request.state, "request_id", "") or ""),
                "guild_id": int(guild.id),
                "active_section": active_section,
                "prefix": prefix,
                "language": language,
                "castigo_role_id": role_fields.get("castigo_role_id"),
                "muted_role_id": role_fields.get("muted_role_id"),
                "log_channel_id": channel_fields.get("log_channel_id"),
                "command_channel_id": channel_fields.get("command_channel_id"),
                "form_keys_count": len(list(form.keys())),
            },
            ensure_ascii=True,
        )
    )


def _log_guild_save_updates(*, request: Request, guild: discord.Guild, updates: dict[str, object]) -> None:
    logger.info(
        json.dumps(
            {
                "event": "guild.save.updates",
                "request_id": str(getattr(request.state, "request_id", "") or ""),
                "guild_id": int(guild.id),
                "updates_keys_count": len(updates.keys()),
                "updates_has_prefix": "prefix" in updates,
                "updates_has_language": "language" in updates,
                "updates_has_castigo_role_id": "castigo_role_id" in updates,
                "updates_has_log_channel_id": "log_channel_id" in updates,
            },
            ensure_ascii=True,
        )
    )


def _log_guild_save_readback(*, request: Request, guild: discord.Guild, readback) -> None:
    logger.info(
        json.dumps(
            {
                "event": "guild.save.readback",
                "request_id": str(getattr(request.state, "request_id", "") or ""),
                "guild_id": int(guild.id),
                "prefix": str(getattr(readback, "prefix", "") or ""),
                "language": str(getattr(readback, "language", "") or ""),
                "castigo_role_id": int(getattr(readback, "castigo_role_id", 0) or 0),
                "muted_role_id": int(getattr(readback, "muted_role_id", 0) or 0),
                "log_channel_id": int(getattr(readback, "log_channel_id", 0) or 0),
                "command_channel_id": int(getattr(readback, "command_channel_id", 0) or 0),
            },
            ensure_ascii=True,
        )
    )


def _build_security_payload(
    *,
    anti_role_delete_log_channel_id: int,
    anti_kick_log_channel_id: int,
    anti_ban_log_channel_id: int,
    anti_channel_delete_log_channel_id: int,
    anti_spam_enabled: bool,
    anti_spam_delete_messages: bool,
    anti_spam_log: bool,
    anti_link_enabled: bool,
    anti_link_delete_messages: bool,
    anti_link_log: bool,
    anti_link_allowed_domains: list[str],
    anti_crash_enabled: bool,
    anti_crash_log: bool,
    anti_role_delete_enabled: bool,
    anti_kick_enabled: bool,
    anti_ban_enabled: bool,
    anti_channel_delete_enabled: bool,
    anti_role_delete_action: str,
    anti_kick_action: str,
    anti_ban_action: str,
    anti_channel_delete_action: str,
    min_account_age_enabled: bool,
    voice_chat_cleanup_enabled: bool,
    voice_chat_cleanup_time: str,
    xp_enabled: bool,
    slash_enabled_commands: list[str],
    command_role_ids: dict[str, list[int]],
    anti_bot_enabled: bool,
    warn_limit: int,
    warn_action: str,
) -> dict[str, object]:
    return {
        "anti_role_delete_log_channel_id": anti_role_delete_log_channel_id,
        "anti_kick_log_channel_id": anti_kick_log_channel_id,
        "anti_ban_log_channel_id": anti_ban_log_channel_id,
        "anti_channel_delete_log_channel_id": anti_channel_delete_log_channel_id,
        "anti_spam_enabled": anti_spam_enabled,
        "anti_spam_delete_messages": anti_spam_delete_messages,
        "anti_spam_log": anti_spam_log,
        "anti_link_enabled": anti_link_enabled,
        "anti_link_delete_messages": anti_link_delete_messages,
        "anti_link_log": anti_link_log,
        "anti_link_allowed_domains": anti_link_allowed_domains,
        "anti_crash_enabled": anti_crash_enabled,
        "anti_crash_log": anti_crash_log,
        "anti_role_delete_enabled": anti_role_delete_enabled,
        "anti_kick_enabled": anti_kick_enabled,
        "anti_ban_enabled": anti_ban_enabled,
        "anti_channel_delete_enabled": anti_channel_delete_enabled,
        "anti_role_delete_action": anti_role_delete_action,
        "anti_kick_action": anti_kick_action,
        "anti_ban_action": anti_ban_action,
        "anti_channel_delete_action": anti_channel_delete_action,
        "min_account_age_enabled": min_account_age_enabled,
        "voice_chat_cleanup_enabled": voice_chat_cleanup_enabled,
        "voice_chat_cleanup_time": voice_chat_cleanup_time,
        "xp_enabled": xp_enabled,
        "slash_enabled_commands": slash_enabled_commands,
        "command_role_ids": command_role_ids,
        "anti_bot_enabled": anti_bot_enabled,
        "warn_limit": warn_limit,
        "warn_action": warn_action,
    }


def _build_guild_form_data(
    *,
    config_obj,
    basic_payload: dict[str, object],
    channel_fields: dict[str, object],
    role_fields: dict[str, object],
    category_fields: dict[str, object],
    int_fields: dict[str, object],
    float_fields: dict[str, object],
    admin_user_ids: list[int],
    admin_role_ids: list[int],
    enabled_modules: list[str],
    embed_fields: dict[str, str],
    voice_audit_strict: bool,
    voice_audit_allow_multi_disconnect: bool,
    member_topic_use_emoji: bool,
    member_topic_digit_emoji_ids: dict[str, str],
    support_mention_staff: bool,
    support_require_close_reason: bool,
    support_lock_to_claimer: bool,
    support_business_hours_start: str,
    support_business_hours_end: str,
    support_enforce_business_hours: bool,
    insta_verification_business_hours_start: str,
    insta_verification_business_hours_end: str,
    insta_verification_enforce_business_hours: bool,
    support_staff_role_ids: list[int],
    insta_verification_staff_role_ids: list[int],
    support_types: list[str],
    vip_role_ids: list[int],
    vip_settings: dict[str, dict[str, object]],
    vip_expiry_notice_days: list[int],
    anti_bot_enabled: bool,
    warn_limit: int,
    warn_action: str,
    security_payload: dict[str, object],

) -> dict[str, object]:
    return {
        **basic_payload,
        **channel_fields,
        **role_fields,
        **category_fields,
        **int_fields,
        **float_fields,
        "admin_user_ids": admin_user_ids,
        "admin_role_ids": admin_role_ids,
        "enabled_modules": enabled_modules,
        **embed_fields,
        "voice_audit_strict": voice_audit_strict,
        "voice_audit_allow_multi_disconnect": voice_audit_allow_multi_disconnect,
        "member_topic_use_emoji": member_topic_use_emoji,
        "member_topic_digit_emoji_ids": member_topic_digit_emoji_ids,
        "support_mention_staff": support_mention_staff,
        "support_require_close_reason": support_require_close_reason,
        "support_lock_to_claimer": support_lock_to_claimer,
        "support_business_hours_start": support_business_hours_start,
        "support_business_hours_end": support_business_hours_end,
        "support_enforce_business_hours": support_enforce_business_hours,
        "insta_verification_business_hours_start": insta_verification_business_hours_start,
        "insta_verification_business_hours_end": insta_verification_business_hours_end,
        "insta_verification_enforce_business_hours": insta_verification_enforce_business_hours,
        "support_staff_role_ids": support_staff_role_ids,
        "insta_verification_staff_role_ids": insta_verification_staff_role_ids,
        "support_types": support_types,
        "vip_role_ids": vip_role_ids,
        "vip_settings": vip_settings,
        "vip_call_limit": int(getattr(config_obj, "vip_call_limit", 1) or 1),
        "vip_expiry_notice_days": vip_expiry_notice_days,
        "anti_bot_enabled": anti_bot_enabled,
        "warn_limit": warn_limit,
        "warn_action": warn_action,
        **security_payload,
    }


def _should_auto_send_support_form(previous_config, updates: dict[str, object]) -> bool:
    support_keys = {
        "support_form_channel_id",
        "support_types",
        "support_embed_text",
        "support_embed_image_url",
        "support_embed_color",
        "support_business_hours_start",
        "support_business_hours_end",
    }
    for key in support_keys:
        if key not in updates:
            continue
        if updates.get(key) != getattr(previous_config, key, None):
            return True
    return False


def _should_auto_send_insta_verification_form(previous_config, updates: dict[str, object]) -> bool:
    insta_keys = {
        "insta_verification_form_channel_id",
        "insta_verification_embed_text",
        "insta_verification_embed_image_url",
        "insta_verification_embed_color",
        "insta_verification_staff_role_ids",
        "insta_verification_business_hours_start",
        "insta_verification_business_hours_end",
        "insta_verification_enforce_business_hours",
    }
    for key in insta_keys:
        if key not in updates:
            continue
        if updates.get(key) != getattr(previous_config, key, None):
            return True
    return False


async def _ensure_vip_log_channels_now(guild: discord.Guild, config_obj):
    updates: dict[str, int] = {}

    expiry_id = int(getattr(config_obj, "vip_expiry_log_channel_id", 0) or 0)
    expiry_channel = guild.get_channel(expiry_id) if expiry_id > 0 else None
    if expiry_id > 0 and expiry_channel is None:
        try:
            expiry_channel = await guild.fetch_channel(expiry_id)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            expiry_channel = None
    if expiry_channel is None:
        channel = await ensure_log_channel(guild, LOGS_VIP_EXPIRY, guild_config=config_obj)
        if channel is not None:
            updates["vip_expiry_log_channel_id"] = int(channel.id)

    renewal_id = int(getattr(config_obj, "vip_renewal_log_channel_id", 0) or 0)
    renewal_channel = guild.get_channel(renewal_id) if renewal_id > 0 else None
    if renewal_id > 0 and renewal_channel is None:
        try:
            renewal_channel = await guild.fetch_channel(renewal_id)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            renewal_channel = None
    if renewal_channel is None:
        channel = await ensure_log_channel(guild, LOGS_VIP_RENEWAL, guild_config=config_obj)
        if channel is not None:
            updates["vip_renewal_log_channel_id"] = int(channel.id)

    if updates:
        return await update_guild_config(guild.id, updates)
    return config_obj


async def _run_post_save_actions(
    *,
    form,
    guild: discord.Guild,
    form_data: dict[str, object],
    previous_config,
    config_obj,
) -> str | None:
    try:
        await _ensure_vip_log_channels_now(guild, config_obj)
    except Exception:
        # Nao bloqueia o salvamento caso falhe criacao automatica dos canais.
        pass

    if form.get("send_rules"):
        rules_channel_id = int(form_data.get("rules_channel_id") or 0)
        err = await _send_rules_embed(guild, rules_channel_id, config_obj)
        if err:
            return err

    if form.get("send_booster"):
        booster_channel_id = int(form_data.get("booster_channel_id") or 0)
        err = await _send_booster_embed(guild, booster_channel_id, config_obj)
        if err:
            return err

    if form.get("send_influencer"):
        influencer_channel_id = int(form_data.get("influencer_channel_id") or 0)
        err = await _send_influencer_embed(guild, influencer_channel_id, config_obj)
        if err:
            return err

    if form.get("send_notifications"):
        notifications_channel_id = int(form_data.get("notifications_channel_id") or 0)
        err = await _send_notifications_embed(guild, notifications_channel_id, config_obj)
        if err:
            return err

    support_form_channel_id = int(form_data.get("support_form_channel_id") or 0)
    manual_send_support_form = bool(form.get("send_support_form"))
    if manual_send_support_form:
        err = await _send_support_form_message(guild, support_form_channel_id, config_obj)
        if err:
            return err

    verification_channel_id = int(form_data.get("insta_verification_form_channel_id") or 0)
    manual_send_insta_verification = bool(form.get("send_insta_verification"))
    if manual_send_insta_verification:
        err = await _send_insta_verification_message(guild, verification_channel_id, config_obj)
        if err:
            return err

    # Nao reenviar automaticamente no salvamento geral.
    # Reenvio deve ocorrer apenas por acao explicita (botoes de reenvio/correcao).
    return None


def _infer_redirect_tab(active_section: str, form, updates: dict[str, object]) -> str:
    final_tab = _section_slug(active_section)
    if final_tab != "canais":
        return final_tab
    if str(form.get("active_section") or "").strip():
        return final_tab
    if "vip_role_ids" in updates or "vip_call_limit" in updates:
        return "vip"
    if "xp_enabled" in updates:
        return "modulos"
    if "anti_spam_enabled" in updates:
        return "seguranca"
    if "prefix" in updates:
        return "basico"
    return final_tab


async def _render_guild_validation_errors(
    *,
    request: Request,
    wants_json: bool,
    errors: list[str],
    guild: discord.Guild,
    config_obj,
    commands: list[dict],
    form_data: dict[str, object],
    active_section: str,
):
    if wants_json:
        return JSONResponse({"ok": False, "errors": errors}, status_code=400)

    channels, categories, roles, emoji_catalog, _ = _build_guild_context(
        guild,
        config_obj,
        commands=commands,
    )
    vip_members_data = await _load_vip_members_panel_data(request, guild, config_obj)
    vip_payment_settings = await get_vip_payment_settings(guild.id)
    return _render_guild_page(
        request,
        guild=guild,
        config_obj=config_obj,
        channels=channels,
        categories=categories,
        roles=roles,
        emoji_catalog=emoji_catalog,
        errors=errors,
        form_data=form_data,
        saved=False,
        commands=commands,
        active_section=active_section,
        vip_members_data=vip_members_data,
        vip_payment_settings=vip_payment_settings,
    )


async def _load_vip_members_panel_data(request: Request, guild: discord.Guild, guild_config) -> dict:
    filled = await backfill_active_vip_expirations(guild.id)
    if filled:
        logger.info(
            json.dumps(
                {
                    "event": "vip.backfill_expiration",
                    "guild_id": int(guild.id),
                    "filled": int(filled),
                },
                ensure_ascii=True,
            )
        )
    q = str(request.query_params.get("vip_q") or "").strip()
    status = str(request.query_params.get("vip_status") or "active").strip().lower()
    if status not in {"active", "inactive", "all"}:
        status = "active"
    try:
        page = int(request.query_params.get("vip_page") or "1")
    except ValueError:
        page = 1
    page = max(1, page)
    page_size = 15
    total = await count_vip_members(guild.id, q=q, status=status)
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    offset = (page - 1) * page_size
    rows = await list_vip_members(guild.id, q=q, status=status, limit=page_size, offset=offset)
    role_map = {int(role.id): role for role in guild.roles}
    vip_ids = {int(role_id) for role_id in (getattr(guild_config, "vip_role_ids", []) or []) if int(role_id)}
    custom_role_map = {int(owner_id): int(role_id) for owner_id, role_id in (await list_vip_custom_roles(guild.id))}
    items = []
    cleaned_invalid = 0
    for row in rows:
        user_id = int(row["user_id"])
        member = guild.get_member(user_id)
        member_missing = False
        if member is None and hasattr(guild, "fetch_member"):
            try:
                fetched_member, fetch_err = await run_in_bot_loop_safe(guild.fetch_member(user_id))
                if not fetch_err and fetched_member is not None:
                    member = fetched_member
                elif fetch_err:
                    logger.debug(
                        json.dumps(
                            {
                                "event": "vip.member_probe_error",
                                "guild_id": int(guild.id),
                                "user_id": int(user_id),
                                "error": str(fetch_err),
                            },
                            ensure_ascii=True,
                        )
                    )
            except discord.NotFound:
                member_missing = True
            except Exception as exc:
                message = str(exc or "")
                if "10007" in message or "Unknown Member" in message:
                    member_missing = True
                else:
                    logger.debug(
                        json.dumps(
                            {
                                "event": "vip.member_probe_exception",
                                "guild_id": int(guild.id),
                                "user_id": int(user_id),
                                "error": message,
                            },
                            ensure_ascii=True,
                        )
                    )
        if member is None and member_missing:
            await delete_vip_member(guild.id, user_id)
            cleaned_invalid += 1
            continue
        role = role_map.get(int(row["vip_role_id"]))
        user_name = str(getattr(member, "display_name", "") or getattr(member, "name", "") or "").strip()
        role_name = str(getattr(role, "name", "") or "").strip()
        is_active = bool(row.get("active"))
        role_id = int(row["vip_role_id"])
        is_valid_role = (role_id in vip_ids) or (custom_role_map.get(user_id) == role_id)
        effective_active = bool(is_active and is_valid_role)
        if not is_valid_role:
            if is_active:
                await deactivate_vip_member(guild.id, user_id, source="painel_cleanup")
            else:
                await delete_vip_member(guild.id, user_id)
            cleaned_invalid += 1
            continue
        items.append(
            {
                **row,
                "source": _present_vip_source(row.get("source")),
                "user_id_text": str(user_id),
                "vip_role_id_text": str(role_id),
                "user_label": user_name or "Usuario indisponivel",
                "role_label": (role_name or "Cargo indisponivel") if effective_active else "Sem cargo VIP",
                "active": effective_active,
                "created_at_text": _format_ts(row.get("created_at")),
                "updated_at_text": _format_ts(row.get("updated_at")),
                "expires_at_text": _format_ts(row.get("expires_at")),
            }
        )
    if cleaned_invalid:
        logger.info(
            json.dumps(
                {
                    "event": "vip.cleanup.invalid_rows",
                    "guild_id": int(guild.id),
                    "cleaned": int(cleaned_invalid),
                },
                ensure_ascii=True,
            )
        )
        total = await count_vip_members(guild.id, q=q, status=status)
        pages = max(1, (total + page_size - 1) // page_size)
        if page > pages:
            page = pages
    return {
        "items": items,
        "page": page,
        "pages": pages,
        "total": total,
        "q": q,
        "status": status,
        "page_size": page_size,
    }


def _role_positions(guild: discord.Guild) -> dict[int, int]:
    return {int(role.id): int(role.position) for role in guild.roles}


def _pick_higher_role(existing_role_id: int | None, candidate_role_id: int, positions: dict[int, int]) -> int:
    if existing_role_id is None:
        return int(candidate_role_id)
    existing_pos = int(positions.get(int(existing_role_id), -1))
    candidate_pos = int(positions.get(int(candidate_role_id), -1))
    if candidate_pos > existing_pos:
        return int(candidate_role_id)
    return int(existing_role_id)


def _best_member_vip_role_id(member: discord.Member, vip_ids: set[int], positions: dict[int, int]) -> int | None:
    best_role_id: int | None = None
    for role in member.roles:
        role_id = int(getattr(role, "id", 0) or 0)
        if role_id in vip_ids:
            best_role_id = _pick_higher_role(best_role_id, role_id, positions)
    return best_role_id


def _merge_member_candidates(
    current: dict[int, int],
    members: list[discord.Member],
    vip_ids: set[int],
    positions: dict[int, int],
) -> int:
    hits = 0
    for member in members:
        best_role_id = _best_member_vip_role_id(member, vip_ids, positions)
        if best_role_id is None:
            continue
        hits += 1
        uid = int(member.id)
        current[uid] = _pick_higher_role(current.get(uid), best_role_id, positions)
    return hits


async def _collect_current_vips(
    guild: discord.Guild,
    vip_ids: set[int],
    fetched_members: list[discord.Member] | None = None,
) -> tuple[dict[int, int], dict[str, int]]:
    positions = _role_positions(guild)
    current: dict[int, int] = {}
    role_hits = 0
    missing_roles = 0
    role_member_counts: dict[str, int] = {}
    role_member_user_ids: set[int] = set()

    for role_id in vip_ids:
        role = guild.get_role(int(role_id))
        if role is None:
            missing_roles += 1
            continue
        role_member_counts[str(int(role_id))] = len(getattr(role, "members", []) or [])
        for member in role.members:
            role_hits += 1
            uid = int(member.id)
            role_member_user_ids.add(uid)
            current[uid] = _pick_higher_role(current.get(uid), int(role.id), positions)

    member_scan_hits = _merge_member_candidates(current, list(guild.members), vip_ids, positions)
    fetched_scan_hits = _merge_member_candidates(current, list(fetched_members or []), vip_ids, positions)
    missing_from_current_ids = sorted(role_member_user_ids.difference(set(current.keys())))

    metrics = {
        "vip_roles_total": len(vip_ids),
        "vip_role_ids": sorted(int(role_id) for role_id in vip_ids),
        "missing_vip_roles": int(missing_roles),
        "role_member_hits": int(role_hits),
        "member_scan_hits": int(member_scan_hits),
        "fetched_scan_hits": int(fetched_scan_hits),
        "unique_vips_found": len(current),
        "role_member_counts": role_member_counts,
        "missing_from_current_total": len(missing_from_current_ids),
        "missing_from_current_ids_sample": missing_from_current_ids[:20],
    }
    return current, metrics


async def _fetch_all_members(guild: discord.Guild) -> tuple[list[discord.Member], str | None]:
    if not hasattr(guild, "fetch_members"):
        return [], None

    async def _run():
        result: list[discord.Member] = []
        async for member in guild.fetch_members(limit=None):
            result.append(member)
        return result

    fetched_members, fetch_err = await run_in_bot_loop_safe(_run())
    if fetch_err:
        return [], str(fetch_err)
    return list(fetched_members or []), None


async def _collect_current_vips_http(
    guild: discord.Guild,
    vip_ids: set[int],
) -> tuple[dict[int, int], str | None, int]:
    if not vip_ids:
        return {}, None, 0
    state = getattr(guild, "_state", None)
    http_client = getattr(state, "http", None)
    if http_client is None or not hasattr(http_client, "get_members"):
        return {}, "http_members_unavailable", 0
    positions = _role_positions(guild)

    async def _run():
        result: dict[int, int] = {}
        after = 0
        scanned = 0
        while True:
            batch = await http_client.get_members(int(guild.id), limit=1000, after=after)
            if not batch:
                break
            for payload in batch:
                user_obj = payload.get("user") or {}
                user_id = int(user_obj.get("id") or 0)
                if not user_id:
                    continue
                scanned += 1
                best_role_id: int | None = None
                for raw_role_id in payload.get("roles", []) or []:
                    try:
                        role_id = int(raw_role_id)
                    except (TypeError, ValueError):
                        continue
                    if role_id in vip_ids:
                        best_role_id = _pick_higher_role(best_role_id, role_id, positions)
                if best_role_id is not None:
                    result[user_id] = _pick_higher_role(result.get(user_id), best_role_id, positions)
                after = max(after, user_id)
            if len(batch) < 1000:
                break
        return result, scanned

    data, err = await run_in_bot_loop_safe(_run())
    if err:
        return {}, str(err), 0
    if not isinstance(data, tuple) or len(data) != 2:
        return {}, "http_members_invalid_result", 0
    current_map, scanned = data
    return dict(current_map or {}), None, int(scanned or 0)


def _can_deactivate_stale_vips(
    *,
    guild: discord.Guild,
    fetch_err: str | None,
    fetched_members: list[discord.Member],
    http_err: str | None,
) -> tuple[bool, str]:
    if fetch_err:
        if http_err:
            return False, "fetch_members_failed"
        return True, ""
    if http_err:
        return False, "http_members_failed"
    if not fetched_members:
        try:
            expected = int(getattr(guild, "member_count", 0) or 0)
            cached = int(len(getattr(guild, "members", []) or []))
            if expected > 0 and cached > 0 and cached < expected:
                return False, "partial_member_cache"
        except Exception:
            return False, "member_cache_check_failed"
    return True, ""


async def _ensure_vip_member_by_id(guild: discord.Guild, guild_config, user_id: int) -> tuple[bool, int | None, str]:
    vip_ids = {int(role_id) for role_id in (getattr(guild_config, "vip_role_ids", []) or []) if int(role_id)}
    try:
        custom_ids = await list_vip_custom_role_ids(guild.id)
    except Exception:
        custom_ids = []
    vip_ids.update(int(role_id) for role_id in custom_ids if int(role_id))
    if not vip_ids:
        return False, None, "Nenhum cargo VIP configurado."

    member = guild.get_member(int(user_id))
    if member is None and hasattr(guild, "fetch_member"):
        try:
            member, fetch_err = await run_in_bot_loop_safe(guild.fetch_member(int(user_id)))
        except discord.NotFound:
            return False, None, "Membro nao encontrado no servidor."
        except discord.Forbidden:
            return False, None, "Sem permissao para buscar membro no servidor."
        except discord.HTTPException as exc:
            return False, None, f"Falha ao buscar membro: {exc}"
        except Exception as exc:
            return False, None, f"Falha ao buscar membro: {exc}"
        if fetch_err:
            return False, None, str(fetch_err)
    if member is None:
        return False, None, "Membro não encontrado no servidor."

    role_id = _best_member_vip_role_id(member, vip_ids, _role_positions(guild))
    if role_id is None:
        return False, None, "Membro não possui cargo VIP válido."
    await upsert_vip_member(guild.id, int(user_id), int(role_id), source="painel_probe")
    return True, int(role_id), ""


# ============================================================================
# Parsing Helpers
# ============================================================================



# ============================================================================
# Embed Builders & Senders
# ============================================================================


async def _send_embed_to_channel(
    *,
    guild: discord.Guild,
    channel_id: int,
    embed: discord.Embed,
    image_path: str,
    image_url: str,
    view: discord.ui.View | None = None,
    upsert_custom_id: str | None = None,
    upsert_title: str | None = None,
    upsert_match_mode: str = "component",
    missing_channel_message: str,
    invalid_channel_message: str,
    forbidden_message: str,
    failure_prefix: str,
) -> str | None:
    if not channel_id:
        return missing_channel_message
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return invalid_channel_message
    if guild.icon:
        try:
            has_author = bool(getattr(embed, "author", None) and embed.author.name)
        except AttributeError:
            has_author = False
        if not has_author:
            author_name = embed.title or guild.name or "Servidor"
            embed.set_author(name=author_name, icon_url=guild.icon.url)
            if embed.title:
                embed.title = None

    def _message_has_custom_id(message: discord.Message, custom_id: str) -> bool:
        for row in (getattr(message, "components", None) or []):
            for child in (getattr(row, "children", None) or []):
                if str(getattr(child, "custom_id", "") or "") == custom_id:
                    return True
        return False

    def _normalize_compare_text(value: object) -> str:
        text = str(value or "").strip().lower()
        if not text:
            return ""
        normalized = unicodedata.normalize("NFD", text)
        return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")

    def _message_has_any_component(message: discord.Message) -> bool:
        for row in (getattr(message, "components", None) or []):
            if getattr(row, "children", None):
                return True
        return False

    def _first_embed_title_or_author(message: discord.Message) -> str:
        embeds = list(getattr(message, "embeds", None) or [])
        if not embeds:
            return ""
        first = embeds[0]
        title = str(getattr(first, "title", "") or "").strip()
        if title:
            return title
        author = getattr(first, "author", None)
        return str(getattr(author, "name", "") or "").strip()

    def _message_matches_upsert_signature(
        message: discord.Message,
        custom_id: str,
        upsert_title_value: str | None,
        match_mode: str,
    ) -> bool:
        if custom_id and _message_has_custom_id(message, custom_id):
            return True
        if not upsert_title_value:
            return False
        expected = _normalize_compare_text(upsert_title_value)
        current = _normalize_compare_text(_first_embed_title_or_author(message))
        if not (expected and current and expected == current):
            return False
        mode = str(match_mode or "").strip().lower()
        if mode == "title":
            return True
        # Modo padrão: evita falso positivo exigindo componente interativa.
        return _message_has_any_component(message)

    async def _send():
        def _build_send_kwargs() -> dict:
            if image_url:
                embed.set_image(url=image_url)
                return {"embed": embed, "view": view}
            if image_path and os.path.exists(image_path):
                filename = os.path.basename(image_path)
                embed.set_image(url=f"attachment://{filename}")
                return {
                    "embed": embed,
                    "file": discord.File(image_path, filename=filename),
                    "view": view,
                }
            return {"embed": embed, "view": view}

        # Upsert mode: always re-send to avoid Discord "(editado)" marker.
        upsert_enabled = bool(upsert_custom_id) or (
            bool(upsert_title)
            and str(upsert_match_mode or "").strip().lower() == "title"
        )
        if upsert_enabled:
            matches: list[discord.Message] = []
            me = guild.me
            me_id = int(getattr(me, "id", 0) or 0)
            async for message in channel.history(limit=80):
                if me_id > 0 and int(getattr(message.author, "id", 0) or 0) != me_id:
                    continue
                if not _message_matches_upsert_signature(
                    message, upsert_custom_id, upsert_title, upsert_match_mode
                ):
                    continue
                matches.append(message)
            for matched in matches:
                try:
                    await matched.delete()
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass
            await channel.send(**_build_send_kwargs())
            return

        # Default: send new message.
        if image_url:
            embed.set_image(url=image_url)
            await channel.send(embed=embed, view=view)
            return
        if image_path and os.path.exists(image_path):
            filename = os.path.basename(image_path)
            embed.set_image(url=f"attachment://{filename}")
            await channel.send(
                embed=embed,
                file=discord.File(image_path, filename=filename),
                view=view,
            )
            return
        await channel.send(embed=embed, view=view)

    try:
        _, loop_err = await run_in_bot_loop_safe(_send())
        if loop_err:
            return loop_err
    except discord.Forbidden:
        return forbidden_message
    except discord.HTTPException as exc:
        return f"{failure_prefix}: {exc}"
    except Exception as exc:
        return f"{failure_prefix}: {exc}"
    return None

async def _send_rules_embed(
    guild: discord.Guild, channel_id: int, guild_config=None
) -> str | None:
    embed = _build_rules_embed(guild_config)
    image_path = getattr(config, "RULES_IMAGE_PATH", "")
    image_url = _normalize_image_url_for_send(
        _coerce_embed_image_url(getattr(guild_config, "rules_embed_image_url", "")),
        None,
    )
    return await _send_embed_to_channel(
        guild=guild,
        channel_id=channel_id,
        embed=embed,
        image_path=image_path,
        image_url=image_url,
        view=None,
        upsert_title="Regras",
        upsert_match_mode="title",
        missing_channel_message="Canal de regras nao definido.",
        invalid_channel_message="Canal de regras invalido.",
        forbidden_message="Sem permissao para enviar mensagens no canal de regras.",
        failure_prefix="Falha ao enviar regras",
    )

async def _send_booster_embed(
    guild: discord.Guild, channel_id: int, guild_config=None
) -> str | None:
    embed = _build_booster_embed(guild_config)
    image_path = getattr(config, "BOOSTER_IMAGE_PATH", "")
    image_url = _normalize_image_url_for_send(
        _coerce_embed_image_url(getattr(guild_config, "booster_embed_image_url", "")),
        None,
    )
    return await _send_embed_to_channel(
        guild=guild,
        channel_id=channel_id,
        embed=embed,
        image_path=image_path,
        image_url=image_url,
        view=None,
        upsert_title="Seja Booster",
        upsert_match_mode="title",
        missing_channel_message="Canal de booster nao definido.",
        invalid_channel_message="Canal de booster invalido.",
        forbidden_message="Sem permissao para enviar mensagens no canal de booster.",
        failure_prefix="Falha ao enviar booster",
    )

async def _send_influencer_embed(
    guild: discord.Guild, channel_id: int, guild_config=None
) -> str | None:
    embed = _build_influencer_embed(guild_config)
    image_path = getattr(config, "INFLUENCER_IMAGE_PATH", "")
    image_url = _normalize_image_url_for_send(
        _coerce_embed_image_url(getattr(guild_config, "influencer_embed_image_url", "")),
        None,
    )
    return await _send_embed_to_channel(
        guild=guild,
        channel_id=channel_id,
        embed=embed,
        image_path=image_path,
        image_url=image_url,
        view=None,
        upsert_title="Seja Influencer",
        upsert_match_mode="title",
        missing_channel_message="Canal de influencer nao definido.",
        invalid_channel_message="Canal de influencer invalido.",
        forbidden_message="Sem permissao para enviar mensagens no canal de influencer.",
        failure_prefix="Falha ao enviar influencer",
    )

async def _send_notifications_embed(
    guild: discord.Guild, channel_id: int, guild_config=None
) -> str | None:
    embed = _build_notifications_embed(guild_config)
    image_path = getattr(config, "NOTIFICATIONS_IMAGE_PATH", "")
    image_url = _normalize_image_url_for_send(
        _coerce_embed_image_url(getattr(guild_config, "notifications_embed_image_url", "")),
        None,
    )
    view = NotificationsRoleView()
    return await _send_embed_to_channel(
        guild=guild,
        channel_id=channel_id,
        embed=embed,
        image_path=image_path,
        image_url=image_url,
        view=view,
        upsert_title="NCT - Notificacoes",
        upsert_match_mode="title",
        missing_channel_message="Canal de notificacoes nao definido.",
        invalid_channel_message="Canal de notificacoes invalido.",
        forbidden_message="Sem permissao para enviar mensagens no canal de notificacoes.",
        failure_prefix="Falha ao enviar notificacoes",
    )

async def _send_support_form_message(
    guild: discord.Guild, channel_id: int, guild_config=None
) -> str | None:
    if guild_config is None:
        guild_config = await get_guild_config(guild.id)
    support_types = list(getattr(guild_config, "support_types", []) or [])
    view = SupportTicketView(
        support_types=support_types,
        support_require_close_reason=bool(
            getattr(guild_config, "support_require_close_reason", False)
        ),
        support_lock_to_claimer=bool(getattr(guild_config, "support_lock_to_claimer", False)),
    )
    description = str(getattr(guild_config, "support_embed_text", "") or "").strip()
    if not description:
        description = _default_support_form_embed_text(guild_config)
    embed = discord.Embed(
        title="Suporte",
        description=description,
        color=discord.Color(
            int(
                (
                    _normalize_embed_color(
                        getattr(guild_config, "support_embed_color", "#5865f2")
                    )
                    or "#5865f2"
                )[1:],
                16,
            )
        ),
    )
    image_url = _normalize_image_url_for_send(
        _coerce_embed_image_url(getattr(guild_config, "support_embed_image_url", "")),
        None,
    )
    return await _send_embed_to_channel(
        guild=guild,
        channel_id=channel_id,
        embed=embed,
        image_path="",
        image_url=image_url,
        view=view,
        upsert_custom_id="support_ticket_select_type",
        upsert_title="Suporte",
        missing_channel_message="Canal do suporte nao definido.",
        invalid_channel_message="Canal do suporte invalido.",
        forbidden_message="Sem permissao para enviar mensagens no canal do suporte.",
        failure_prefix="Falha ao enviar suporte",
    )

async def _send_insta_verification_message(
    guild: discord.Guild, channel_id: int, guild_config=None
) -> str | None:
    if guild_config is None:
        guild_config = await get_guild_config(guild.id)
    view = InstaVerificationView()
    description = str(getattr(guild_config, "insta_verification_embed_text", "") or "").strip()
    if not description:
        description = _default_insta_verification_embed_text()
    embed = discord.Embed(
        title="Verificação",
        description=description,
        color=discord.Color(
            int(
                (
                    _normalize_embed_color(
                        getattr(guild_config, "insta_verification_embed_color", "#5865f2")
                    )
                    or "#5865f2"
                )[1:],
                16,
            )
        ),
    )
    image_url = _normalize_image_url_for_send(
        _coerce_embed_image_url(getattr(guild_config, "insta_verification_embed_image_url", "")),
        None,
    )
    return await _send_embed_to_channel(
        guild=guild,
        channel_id=channel_id,
        embed=embed,
        image_path="",
        image_url=image_url,
        view=view,
        upsert_custom_id="insta_verification_open",
        upsert_title="Verificação",
        missing_channel_message="Canal de verificação não definido.",
        invalid_channel_message="Canal de verificação inválido.",
        forbidden_message="Sem permissão para enviar mensagens no canal de verificação.",
        failure_prefix="Falha ao enviar verificação",
    )

def _build_guild_context(guild, config_obj, commands=None):
    channels = sorted(guild.text_channels, key=lambda c: c.position)
    categories = sorted(guild.categories, key=lambda c: c.position)
    roles = sorted([r for r in guild.roles if not r.is_default()], key=lambda r: r.position, reverse=True)
    emoji_catalog = build_emoji_catalog(guild)
    if commands is None:
        commands = list_commands()
    return (
        channels,
        categories,
        roles,
        emoji_catalog,
        commands,
    )


def _get_guild_context_cached(guild, config_obj, commands=None):
    guild_id = int(getattr(guild, "id", 0) or 0)
    if guild_id <= 0:
        return _build_guild_context(guild, config_obj, commands=commands)
    now = time.time()
    cached = _guild_context_cache.get(guild_id)
    if cached and (now - float(cached[0])) <= _GUILD_CONTEXT_CACHE_TTL_SECONDS:
        return cached[1]
    context_tuple = _build_guild_context(guild, config_obj, commands=commands)
    _guild_context_cache[guild_id] = (now, context_tuple)
    return context_tuple


def _json_safe(value):
    if is_dataclass(value):
        return _json_safe(asdict(value))
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _serialize_custom_embed(embed_data: dict) -> dict:
    return {
        **embed_data,
        "id": int(embed_data.get("id") or 0),
        "channel_id": int(embed_data.get("channel_id") or 0),
        "sent_channel_id": int(embed_data.get("sent_channel_id") or 0),
        "sent_message_id": int(embed_data.get("sent_message_id") or 0),
        "name": _fix_mojibake(str(embed_data.get("name") or "")),
        "description": _fix_mojibake(str(embed_data.get("description") or "")),
        "image_url": str(embed_data.get("image_url") or ""),
        "color": _normalize_embed_color(embed_data.get("color")),
    }


def _embed_defaults_payload() -> dict[str, str]:
    return {
        "rules_text": _default_rules_text(),
        "booster_text": _default_booster_text(),
        "influencer_text": _default_influencer_text(),
        "notifications_text": _default_notifications_text(),
        "support_text": _default_support_form_embed_text(None),
        "support_image_url": str(config.DEFAULT_SUPPORT_EMBED_IMAGE_URL or "").strip(),
        "support_color": _normalize_embed_color(config.DEFAULT_SUPPORT_EMBED_COLOR) or "#5865f2",
        "insta_verification_text": _default_insta_verification_embed_text(),
        "insta_verification_image_url": str(
            config.DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL or ""
        ).strip(),
        "insta_verification_color": _normalize_embed_color(
            config.DEFAULT_INSTA_VERIFICATION_EMBED_COLOR
        )
        or "#5865f2",
    }


def _embed_values_payload(config_obj) -> dict[str, str]:
    defaults = _embed_defaults_payload()

    def _text(value: object, fallback: str) -> str:
        current = _fix_mojibake(str(value or "").strip())
        return current or _fix_mojibake(str(fallback or "").strip())

    def _image(value: object, fallback: str = "") -> str:
        current = str(value or "").strip()
        return current or str(fallback or "").strip()

    return {
        "rules_text": _text(getattr(config_obj, "rules_embed_text", ""), defaults["rules_text"]),
        "rules_image_url": _image(
            getattr(config_obj, "rules_embed_image_url", ""),
            str(config.DEFAULT_RULES_EMBED_IMAGE_URL or "").strip(),
        ),
        "booster_text": _text(getattr(config_obj, "booster_embed_text", ""), defaults["booster_text"]),
        "booster_image_url": _image(
            getattr(config_obj, "booster_embed_image_url", ""),
            str(config.DEFAULT_BOOSTER_EMBED_IMAGE_URL or "").strip(),
        ),
        "influencer_text": _text(
            getattr(config_obj, "influencer_embed_text", ""),
            defaults["influencer_text"],
        ),
        "influencer_image_url": _image(
            getattr(config_obj, "influencer_embed_image_url", ""),
            str(config.DEFAULT_INFLUENCER_EMBED_IMAGE_URL or "").strip(),
        ),
        "notifications_text": _text(
            getattr(config_obj, "notifications_embed_text", ""),
            defaults["notifications_text"],
        ),
        "notifications_image_url": _image(
            getattr(config_obj, "notifications_embed_image_url", ""),
            str(config.DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL or "").strip(),
        ),
        "support_text": _text(
            getattr(config_obj, "support_embed_text", ""),
            _default_support_form_embed_text(config_obj),
        ),
        "support_image_url": _image(
            getattr(config_obj, "support_embed_image_url", ""),
            defaults["support_image_url"],
        ),
        "support_color": _normalize_embed_color(
            getattr(config_obj, "support_embed_color", defaults["support_color"])
        )
        or defaults["support_color"],
        "insta_verification_text": _text(
            getattr(config_obj, "insta_verification_embed_text", ""),
            _default_insta_verification_embed_text(),
        ),
        "insta_verification_image_url": _image(
            getattr(config_obj, "insta_verification_embed_image_url", ""),
            defaults["insta_verification_image_url"],
        ),
        "insta_verification_color": _normalize_embed_color(
            getattr(
                config_obj,
                "insta_verification_embed_color",
                defaults["insta_verification_color"],
            )
        )
        or defaults["insta_verification_color"],
    }


def _serialize_guild_bootstrap(
    *,
    request: Request,
    guild,
    config_obj,
    channels: list,
    categories: list,
    roles: list,
    emoji_catalog: list[dict],
    commands: list[dict],
    vip_members_data: dict,
    vip_payment_settings: dict,
    publish_sync_status: dict[str, dict[str, object]] | None = None,
) -> dict:
    config_data = _json_safe(config_obj)
    tenant_owner_id = int(get_tenant_owner_sync(int(guild.id)) or 0) if guild else 0
    tenant_staff_ids = list_tenant_staff_ids_sync(int(guild.id)) if guild else []
    return {
        "ok": True,
        "csrf_token": str(request.session.get("csrf_token") or ""),
        "guild": {
            "id": int(guild.id),
            "name": str(guild.name or ""),
            "member_count": int(getattr(guild, "member_count", 0) or 0),
            "icon_url": _guild_asset_url(getattr(guild, "icon", None)),
            "banner_url": _guild_asset_url(getattr(guild, "banner", None)),
            "splash_url": _guild_asset_url(getattr(guild, "splash", None)),
            "discovery_splash_url": _guild_asset_url(getattr(guild, "discovery_splash", None)),
        },
        "current": config_data,
        "config": config_data,
        "channels": [{"id": int(ch.id), "name": str(ch.name or ""), "position": int(ch.position)} for ch in channels],
        "categories": [
            {"id": int(cat.id), "name": str(cat.name or ""), "position": int(cat.position)}
            for cat in categories
        ],
        "roles": [
            {"id": int(role.id), "name": str(role.name or ""), "position": int(role.position)}
            for role in roles
        ],
        "emoji_catalog": _json_safe(emoji_catalog),
        "commands": _json_safe(commands),
        "modules": _json_safe(MODULE_OPTIONS),
        "embed_defaults": _embed_defaults_payload(),
        "embed_values": _embed_values_payload(config_obj),
        "custom_embeds": [
            _serialize_custom_embed(emb) for emb in (list_custom_embeds(guild.id) if guild else [])
        ],
        "vip_members": _json_safe(vip_members_data),
        "vip_payment_settings": _json_safe(vip_payment_settings or {}),
        "publish_sync_status": _json_safe(publish_sync_status or {}),
        "tenancy": {
            "tenant_owner_id": tenant_owner_id,
            "tenant_staff_ids": _json_safe(tenant_staff_ids),
        },
    }

def _render_guild_page(
    request: Request,
    *,
    guild,
    config_obj,
    channels,
    categories,
    roles,
    emoji_catalog,
    errors,
    form_data,
    saved,
    commands,
    active_section,
    vip_members_data=None,
    vip_payment_settings=None,
    publish_sync_status=None,
):
    if vip_members_data is None:
        vip_members_data = {
            "items": [],
            "page": 1,
            "pages": 1,
            "total": 0,
            "q": "",
            "status": "active",
            "page_size": 15,
        }
    if vip_payment_settings is None:
        vip_payment_settings = {
            "mp_enabled": False,
            "vip_purchase_channel_id": 0,
            "vip_purchase_log_channel_id": 0,
            "vip_price_map": {},
            "vip_pix_expire_minutes": 15,
            "mp_access_token": "",
            "mp_webhook_secret": "",
            "mp_webhook_url": "",
            "mp_access_token_configured": False,
            "mp_webhook_secret_configured": False,
        }
    active_giveaways = _build_active_giveaways_payload(guild, channels)

    tenant_owner_id = int(get_tenant_owner_sync(int(guild.id)) or 0) if guild else 0
    tenant_staff_ids = list_tenant_staff_ids_sync(int(guild.id)) if guild else []
    return templates.TemplateResponse(
        "guild.html",
        template_context(
            request,
            guild=guild,
            guild_icon_url=_guild_asset_url(getattr(guild, "icon", None)),
            guild_banner_url=_guild_asset_url(getattr(guild, "banner", None)),
            guild_splash_url=_guild_asset_url(getattr(guild, "splash", None)),
            guild_discovery_splash_url=_guild_asset_url(
                getattr(guild, "discovery_splash", None)
            ),
            current=config_obj,  # For template compatibility
            config=config_obj,
            embed_defaults=_embed_defaults_payload(),
            embed_values=_embed_values_payload(config_obj),
            custom_embeds=[
                {
                    **emb,
                    "name": _fix_mojibake(str(emb.get("name") or "")),
                    "description": _fix_mojibake(str(emb.get("description") or "")),
                    "image_url": str(emb.get("image_url") or ""),
                    "color": _normalize_embed_color(emb.get("color")),
                }
                for emb in (list_custom_embeds(guild.id) if guild else [])
            ],
            channel_map={int(ch.id): str(ch.name) for ch in (channels or [])},
            channels=channels,
            categories=categories,
            roles=roles,
            emoji_catalog=emoji_catalog,
            errors=errors,
            form_data=form_data,
            saved=saved,
            modules=MODULE_OPTIONS,
            commands=commands,
            active_section=active_section,
            active_tab=_section_slug(active_section),
            vip_members=vip_members_data.get("items", []),
            vip_members_page=vip_members_data.get("page", 1),
            vip_members_pages=vip_members_data.get("pages", 1),
            vip_members_total=vip_members_data.get("total", 0),
            vip_members_q=vip_members_data.get("q", ""),
            vip_members_status=vip_members_data.get("status", "active"),
            vip_payment_settings=vip_payment_settings,
            publish_sync_status=publish_sync_status or {},
            active_giveaways=active_giveaways,
            tenant_owner_id=tenant_owner_id,
            tenant_staff_ids=tenant_staff_ids,
            csrf_token=request.session.get("csrf_token"),
        ),
    )


# ============================================================================
# Routes
# ============================================================================

@router.get("/guild/{guild_id}", response_class=HTMLResponse)
async def guild_view(request: Request, guild_id: int):
    if has_spa_build():
        target = react_server_path(guild_id, str(request.query_params.get("tab") or ""))
        return RedirectResponse(target, status_code=HTTP_303_SEE_OTHER)
    started_at = time.perf_counter()
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    t0 = time.perf_counter()
    config_obj = await get_guild_config(guild.id)
    config_fetch_ms = (time.perf_counter() - t0) * 1000.0
    t1 = time.perf_counter()
    (
        channels,
        categories,
        roles,
        emoji_catalog,
        commands,
    ) = _get_guild_context_cached(guild, config_obj)
    build_context_ms = (time.perf_counter() - t1) * 1000.0
    tab = str(request.query_params.get("tab") or "overview").strip().lower()
    active_section = _normalize_section(tab)
    active_tab = _section_slug(active_section)
    include_vip_members = active_tab == "vip"
    include_publish_sync = active_tab in {"embeds", "suporte"}
    t2 = time.perf_counter()
    vip_members_data, vip_payment_settings = await asyncio.gather(
        (
            _load_vip_members_panel_data(request, guild, config_obj)
            if include_vip_members
            else asyncio.sleep(0, result={"items": [], "page": 1, "pages": 1, "total": 0, "q": "", "status": "active", "page_size": 15})
        ),
        get_vip_payment_settings(guild.id),
    )
    publish_sync_status = (
        await _get_publish_sync_status_cached(guild, config_obj)
        if include_publish_sync
        else {}
    )
    parallel_load_ms = (time.perf_counter() - t2) * 1000.0
    
    _ensure_csrf_token(request)
    total_ms = (time.perf_counter() - started_at) * 1000.0
    logger.info(
        json.dumps(
            {
                "event": "panel.guild_view.timing",
                "guild_id": int(guild.id),
                "config_fetch_ms": round(config_fetch_ms, 2),
                "build_context_ms": round(build_context_ms, 2),
                "parallel_load_ms": round(parallel_load_ms, 2),
                "include_vip_members": bool(include_vip_members),
                "include_publish_sync": bool(include_publish_sync),
                "total_ms": round(total_ms, 2),
            },
            ensure_ascii=True,
        )
    )
    
    return _render_guild_page(
        request,
        guild=guild,
        config_obj=config_obj,
        channels=channels,
        categories=categories,
        roles=roles,
        emoji_catalog=emoji_catalog,
        errors=[],
        form_data={},
        saved=False,
        commands=commands,
        active_section=active_section,
        vip_members_data=vip_members_data,
        vip_payment_settings=vip_payment_settings,
        publish_sync_status=publish_sync_status,
    )


@router.get("/api/guild/{guild_id}", response_class=JSONResponse)
async def guild_bootstrap_api(request: Request, guild_id: int):
    started_at = time.perf_counter()
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)

    _ensure_csrf_token(request)
    t0 = time.perf_counter()
    config_obj = await get_guild_config(guild.id)
    config_fetch_ms = (time.perf_counter() - t0) * 1000.0
    t1 = time.perf_counter()
    channels, categories, roles, emoji_catalog, commands = _get_guild_context_cached(guild, config_obj)
    build_context_ms = (time.perf_counter() - t1) * 1000.0
    tab = str(request.query_params.get("tab") or "").strip().lower()
    include_publish = str(request.query_params.get("include_publish") or "").strip() in {"1", "true", "yes"}
    include_vip = str(request.query_params.get("include_vip") or "").strip() in {"1", "true", "yes"}
    include_vip_members = include_vip or tab in {"vip", ""}
    include_publish_sync = include_publish or tab in {"embeds", "suporte", ""}
    t2 = time.perf_counter()
    vip_members_data, vip_payment_settings = await asyncio.gather(
        (
            _load_vip_members_panel_data(request, guild, config_obj)
            if include_vip_members
            else asyncio.sleep(0, result={"items": [], "page": 1, "pages": 1, "total": 0, "q": "", "status": "active", "page_size": 15})
        ),
        get_vip_payment_settings(guild.id),
    )
    publish_sync_status = (
        await _get_publish_sync_status_cached(guild, config_obj)
        if include_publish_sync
        else {}
    )
    parallel_load_ms = (time.perf_counter() - t2) * 1000.0
    total_ms = (time.perf_counter() - started_at) * 1000.0
    logger.info(
        json.dumps(
            {
                "event": "panel.guild_bootstrap.timing",
                "guild_id": int(guild.id),
                "config_fetch_ms": round(config_fetch_ms, 2),
                "build_context_ms": round(build_context_ms, 2),
                "parallel_load_ms": round(parallel_load_ms, 2),
                "include_vip_members": bool(include_vip_members),
                "include_publish_sync": bool(include_publish_sync),
                "total_ms": round(total_ms, 2),
            },
            ensure_ascii=True,
        )
    )
    return JSONResponse(
        _serialize_guild_bootstrap(
            request=request,
            guild=guild,
            config_obj=config_obj,
            channels=channels,
            categories=categories,
            roles=roles,
            emoji_catalog=emoji_catalog,
            commands=commands,
            vip_members_data=vip_members_data,
            vip_payment_settings=vip_payment_settings,
            publish_sync_status=publish_sync_status,
        )
    )


@router.get("/api/guild/{guild_id}/giveaways/active", response_class=JSONResponse)
async def guild_active_giveaways_api(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)

    channels = list(getattr(guild, "channels", []) or [])
    items = _build_active_giveaways_payload(guild, channels)
    return JSONResponse({"ok": True, "items": items, "count": len(items)})


@router.get("/api/guild/{guild_id}/publish-sync-status", response_class=JSONResponse)
async def guild_publish_sync_status_api(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)
    config_obj = await get_guild_config(guild.id)
    publish_sync_status = await _get_publish_sync_status_cached(guild, config_obj)
    return JSONResponse({"ok": True, "publish_sync_status": publish_sync_status})


@router.post("/guild/{guild_id}/publish-sync/fix", response_class=JSONResponse)
async def guild_publish_sync_fix(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)

    payload = {}
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    csrf_token = str(request.session.get("csrf_token") or "")
    form_token = str(payload.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    module = str(payload.get("module") or "").strip().lower()
    config_obj = await get_guild_config(guild.id)
    specs = _publish_sync_specs(config_obj)
    if module == "all":
        removed_by_module: dict[str, int] = {}
        total_removed = 0
        for key, spec in specs.items():
            removed, state = await _cleanup_duplicate_published_messages(
                guild,
                channel_id=int(spec["channel_id"]),
                custom_id=str(spec["custom_id"]),
                title=str(spec["title"]),
                match_mode=str(spec["match_mode"]),
            )
            if state not in {"ok", "missing_channel", "invalid_channel"}:
                return JSONResponse(
                    {"ok": False, "error": f"Falha ao corrigir duplicados ({key}): {state}"},
                    status_code=400,
                )
            removed = int(removed or 0)
            removed_by_module[key] = removed
            total_removed += removed

        _invalidate_publish_sync_cache(guild.id)
        publish_sync_status = await _get_publish_sync_status_cached(guild, config_obj)
        return JSONResponse(
            {
                "ok": True,
                "module": "all",
                "removed": int(total_removed),
                "removed_by_module": removed_by_module,
                "state": "ok",
                "publish_sync_status": publish_sync_status,
            }
        )

    spec = specs.get(module)
    if spec is None:
        return JSONResponse({"ok": False, "error": "Modulo invalido."}, status_code=400)

    removed, state = await _cleanup_duplicate_published_messages(
        guild,
        channel_id=int(spec["channel_id"]),
        custom_id=str(spec["custom_id"]),
        title=str(spec["title"]),
        match_mode=str(spec["match_mode"]),
    )
    if state not in {"ok", "missing_channel", "invalid_channel"}:
        return JSONResponse(
            {"ok": False, "error": f"Falha ao corrigir duplicados: {state}"},
            status_code=400,
        )

    _invalidate_publish_sync_cache(guild.id)
    publish_sync_status = await _get_publish_sync_status_cached(guild, config_obj)
    return JSONResponse(
        {
            "ok": True,
            "module": module,
            "removed": int(removed),
            "state": state,
            "publish_sync_status": publish_sync_status,
        }
    )


@router.get("/guild/{guild_id}/vip-members", response_class=JSONResponse)
async def guild_vip_members(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)
    cfg = await get_guild_config(guild.id)
    data = await _load_vip_members_panel_data(request, guild, cfg)
    return JSONResponse({"ok": True, **data})


@router.get("/api/guild/{guild_id}/vip-members", response_class=JSONResponse)
async def guild_vip_members_api(request: Request, guild_id: int):
    return await guild_vip_members(request, guild_id)


@router.post("/guild/{guild_id}/vip-members/sync", response_class=HTMLResponse)
async def guild_vip_members_sync(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(str(form.get("csrf_token") or ""), csrf_token):
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "Sessao expirada. Recarregue a pagina."}, status_code=400)
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")

    sync_mode = str(form.get("mode") or "lite").strip().lower()
    if sync_mode not in {"lite", "full"}:
        sync_mode = "lite"
    cfg = await get_guild_config(guild.id)
    vip_ids = {int(role_id) for role_id in (getattr(cfg, "vip_role_ids", []) or []) if int(role_id)}
    fetched_members: list[discord.Member] = []
    chunk_err: str | None = None
    fetch_err: str | None = None
    if sync_mode == "full" and vip_ids and hasattr(guild, "chunk"):
        _, chunk_err = await run_in_bot_loop_safe(guild.chunk(cache=True))
        if chunk_err:
            logger.debug(
                json.dumps(
                    {
                        "event": "vip.sync.chunk_warning",
                        "guild_id": int(guild.id),
                        "error": str(chunk_err),
                    },
                    ensure_ascii=True,
                )
            )
    if sync_mode == "full" and vip_ids:
        fetched_members, fetch_err = await _fetch_all_members(guild)
        if fetch_err:
            logger.debug(
                json.dumps(
                    {
                        "event": "vip.sync.fetch_members_warning",
                        "guild_id": int(guild.id),
                        "error": str(fetch_err),
                    },
                    ensure_ascii=True,
                )
            )
        else:
            logger.debug(
                json.dumps(
                    {
                        "event": "vip.sync.fetch_members_ok",
                        "guild_id": int(guild.id),
                        "fetched_members": int(len(fetched_members)),
                    },
                    ensure_ascii=True,
                )
            )
    current, metrics = await _collect_current_vips(guild, vip_ids, fetched_members=fetched_members)
    http_current: dict[int, int] = {}
    http_err: str | None = None
    http_scanned = 0
    if sync_mode == "full" and vip_ids:
        http_current, http_err, http_scanned = await _collect_current_vips_http(guild, vip_ids)
        positions = _role_positions(guild)
        for user_id, role_id in http_current.items():
            current[int(user_id)] = _pick_higher_role(current.get(int(user_id)), int(role_id), positions)
        metrics["http_scan_hits"] = int(len(http_current))
        metrics["http_members_scanned"] = int(http_scanned)
        if http_err:
            metrics["http_error"] = str(http_err)

    existing_rows = await list_vip_members(guild.id, status="all", limit=5000, offset=0)
    existing_sources = {int(row.get("user_id") or 0): str(row.get("source") or "").strip() for row in existing_rows}
    for user_id, role_id in current.items():
        preserved_source = str(existing_sources.get(int(user_id)) or "").strip()
        await upsert_vip_member(
            guild.id,
            int(user_id),
            int(role_id),
            source=preserved_source or "painel_sync",
        )

    active_ids = set(await list_active_vip_member_user_ids(guild.id))
    stale_ids = active_ids.difference(set(current.keys()))
    can_deactivate, skip_reason = _can_deactivate_stale_vips(
        guild=guild,
        fetch_err=fetch_err,
        fetched_members=fetched_members,
        http_err=http_err,
    )
    if sync_mode != "full":
        can_deactivate = False
        skip_reason = "lite_mode_no_deactivate"
    deactivated_total = 0
    if can_deactivate:
        for stale_id in stale_ids:
            await deactivate_vip_member(guild.id, int(stale_id), source="painel_sync")
        deactivated_total = len(stale_ids)
    elif stale_ids:
        logger.warning(
            json.dumps(
                {
                    "event": "vip.sync.skip_stale_deactivation",
                    "guild_id": int(guild.id),
                    "reason": str(skip_reason or "unknown"),
                    "stale_candidates": int(len(stale_ids)),
                },
                ensure_ascii=True,
            )
        )

    logger.debug(
        json.dumps(
            {
                "event": "vip.sync.summary",
                "guild_id": int(guild.id),
                "sync_mode": sync_mode,
                "vip_ids_count": len(vip_ids),
                "vip_ids": sorted(int(role_id) for role_id in vip_ids),
                "chunk_error": str(chunk_err) if chunk_err else "",
                "fetch_error": str(fetch_err) if fetch_err else "",
                "http_error": str(http_err) if http_err else "",
                "fetched_members_total": int(len(fetched_members)),
                "http_synced_total": int(len(http_current)),
                "http_members_scanned": int(http_scanned),
                "synced_total": len(current),
                "deactivated_total": int(deactivated_total),
                "stale_deactivation_skipped": bool(not can_deactivate and bool(stale_ids)),
                "stale_skip_reason": str(skip_reason or ""),
                "discarded_total": int(metrics.get("missing_vip_roles", 0))
                + int(metrics.get("missing_from_current_total", 0)),
                "metrics": metrics,
            },
            ensure_ascii=True,
        )
    )

    if _wants_json_response(request):
        return JSONResponse(
            {
                "ok": True,
                "mode": sync_mode,
                "synced": len(current),
                "deactivated": int(deactivated_total),
                "fetch_error": str(fetch_err or ""),
                "metrics": metrics,
            }
        )
    return RedirectResponse(f"/guild/{guild.id}?saved=1&tab=vip", status_code=HTTP_303_SEE_OTHER)


@router.post("/guild/{guild_id}/vip-purchase/publish", response_class=JSONResponse)
async def guild_vip_purchase_publish(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(str(form.get("csrf_token") or ""), csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada. Recarregue a pagina."}, status_code=400)

    from app.commands.vip_checkout import ensure_static_purchase_panel

    _, err = await run_in_bot_loop_safe(ensure_static_purchase_panel(guild, force_refresh=True))
    if err:
        return JSONResponse({"ok": False, "error": str(err)}, status_code=400)
    return JSONResponse({"ok": True, "message": "Painel publicado/atualizado."})


@router.post("/guild/{guild_id}/vip-members/remove", response_class=HTMLResponse)
async def guild_vip_members_remove(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(str(form.get("csrf_token") or ""), csrf_token):
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "Sessao expirada. Recarregue a pagina."}, status_code=400)
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")
    raw_user_id = str(form.get("user_id") or "").strip()
    if not raw_user_id.isdigit():
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "user_id invalido"}, status_code=400)
        return _render_guild_error(request, "Usuario invalido.")
    user_id = int(raw_user_id)
    cfg = await get_guild_config(guild.id)
    revoke_result, err = await run_in_bot_loop_safe(
        revoke_vip_benefits(guild, user_id, reason="removido via painel", guild_config=cfg)
    )
    if err:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": err}, status_code=400)
        return _render_guild_error(request, err)
    if isinstance(revoke_result, dict) and not bool(revoke_result.get("ok", True)):
        errors = revoke_result.get("errors") or []
        detail = str(errors[0]) if errors else "Falha ao remover VIP."
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": detail}, status_code=400)
        return _render_guild_error(request, detail)
    if _wants_json_response(request):
        return JSONResponse({"ok": True, "removed_user_id": user_id})
    return RedirectResponse(f"/guild/{guild.id}?saved=1&tab=vip", status_code=HTTP_303_SEE_OTHER)


@router.post("/guild/{guild_id}/vip-members/ensure", response_class=JSONResponse)
async def guild_vip_members_ensure(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(str(form.get("csrf_token") or ""), csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada. Recarregue a pagina."}, status_code=400)
    raw_user_id = str(form.get("user_id") or "").strip()
    if not raw_user_id.isdigit():
        return JSONResponse({"ok": False, "error": "user_id invalido"}, status_code=400)
    user_id = int(raw_user_id)
    cfg = await get_guild_config(guild.id)
    ensured, role_id, err = await _ensure_vip_member_by_id(guild, cfg, user_id)
    if not ensured:
        return JSONResponse({"ok": False, "error": err or "Falha ao validar VIP."}, status_code=400)
    return JSONResponse({"ok": True, "user_id": user_id, "vip_role_id": int(role_id or 0)})


@router.post("/guild/{guild_id}/vip-members/extend", response_class=HTMLResponse)
async def guild_vip_members_extend(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(str(form.get("csrf_token") or ""), csrf_token):
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "Sessao expirada. Recarregue a pagina."}, status_code=400)
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")

    raw_user_id = str(form.get("user_id") or "").strip()
    raw_days = form.get("days")
    if not raw_user_id.isdigit():
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "user_id invalido"}, status_code=400)
        return _render_guild_error(request, "Usuario invalido.")
    days = _parse_extend_days(raw_days)
    if days is None:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "dias invalidos"}, status_code=400)
        return _render_guild_error(request, "Quantidade de dias invalida.")

    user_id = int(raw_user_id)
    new_expiry = await extend_vip_member_expiration(guild.id, user_id, days)
    if new_expiry is None:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "VIP nao encontrado"}, status_code=404)
        return _render_guild_error(request, "Registro VIP nao encontrado.")

    logger.info(
        json.dumps(
            {
                "event": "vip.extend",
                "guild_id": int(guild.id),
                "user_id": int(user_id),
                "days": int(days),
                "new_expires_at": float(new_expiry),
            },
            ensure_ascii=True,
        )
    )
    if _wants_json_response(request):
        return JSONResponse({"ok": True, "user_id": user_id, "expires_at": float(new_expiry)})
    return RedirectResponse(f"/guild/{guild.id}?saved=1&tab=vip", status_code=HTTP_303_SEE_OTHER)


@router.post("/guild/{guild_id}/vip-members/reduce", response_class=HTMLResponse)
async def guild_vip_members_reduce(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(str(form.get("csrf_token") or ""), csrf_token):
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "Sessao expirada. Recarregue a pagina."}, status_code=400)
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")

    raw_user_id = str(form.get("user_id") or "").strip()
    raw_days = form.get("days")
    if not raw_user_id.isdigit():
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "user_id invalido"}, status_code=400)
        return _render_guild_error(request, "Usuario invalido.")
    days = _parse_extend_days(raw_days)
    if days is None:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "dias invalidos"}, status_code=400)
        return _render_guild_error(request, "Quantidade de dias invalida.")

    user_id = int(raw_user_id)
    new_expiry = await reduce_vip_member_expiration(guild.id, user_id, days)
    if new_expiry is None:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "VIP nao encontrado"}, status_code=404)
        return _render_guild_error(request, "Registro VIP nao encontrado.")

    # Se reduziu e ja expirou, revoga imediatamente.
    if float(new_expiry) <= float(time.time()):
        cfg = await get_guild_config(guild.id)
        await run_in_bot_loop_safe(
            revoke_vip_benefits(guild, user_id, reason="expirado (reduzido via painel)", guild_config=cfg)
        )

    logger.info(
        json.dumps(
            {
                "event": "vip.reduce",
                "guild_id": int(guild.id),
                "user_id": int(user_id),
                "days": int(days),
                "new_expires_at": float(new_expiry),
            },
            ensure_ascii=True,
        )
    )
    if _wants_json_response(request):
        return JSONResponse({"ok": True, "user_id": user_id, "expires_at": float(new_expiry)})
    return RedirectResponse(f"/guild/{guild.id}?saved=1&tab=vip", status_code=HTTP_303_SEE_OTHER)


@router.post("/guild/{guild_id}/vip-members/switch", response_class=HTMLResponse)
async def guild_vip_members_switch(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(str(form.get("csrf_token") or ""), csrf_token):
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "Sessao expirada. Recarregue a pagina."}, status_code=400)
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")

    raw_user_id = str(form.get("user_id") or "").strip()
    raw_role_id = str(form.get("new_role_id") or "").strip()
    if not raw_user_id.isdigit() or not raw_role_id.isdigit():
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "dados invalidos"}, status_code=400)
        return _render_guild_error(request, "Dados invalidos.")

    user_id = int(raw_user_id)
    new_role_id = int(raw_role_id)
    cfg = await get_guild_config(guild.id)
    vip_ids = {int(role_id) for role_id in (getattr(cfg, "vip_role_ids", []) or []) if int(role_id)}
    if new_role_id not in vip_ids:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "cargo VIP invalido"}, status_code=400)
        return _render_guild_error(request, "Cargo VIP nao permitido.")

    current = await get_vip_member(guild.id, user_id)
    if not current:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": "VIP nao encontrado"}, status_code=404)
        return _render_guild_error(request, "Registro VIP nao encontrado.")
    old_role_id = int(current.get("vip_role_id") or 0)

    reconcile_result, err = await run_in_bot_loop_safe(
        reconcile_vip_benefits(
            guild,
            user_id,
            old_role_id=old_role_id,
            new_role_id=new_role_id,
            guild_config=cfg,
        )
    )
    if err:
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": err}, status_code=400)
        return _render_guild_error(request, err)
    if isinstance(reconcile_result, dict) and not bool(reconcile_result.get("ok", True)):
        errors = reconcile_result.get("errors") or []
        detail = str(errors[0]) if errors else "Falha na troca de VIP."
        if _wants_json_response(request):
            return JSONResponse({"ok": False, "error": detail}, status_code=400)
        return _render_guild_error(request, detail)

    await upsert_vip_member(
        guild.id,
        user_id,
        new_role_id,
        source="painel_switch",
    )
    logger.info(
        json.dumps(
            {
                "event": "vip.switch",
                "guild_id": int(guild.id),
                "user_id": int(user_id),
                "old_role_id": int(old_role_id),
                "new_role_id": int(new_role_id),
            },
            ensure_ascii=True,
        )
    )

    if _wants_json_response(request):
        return JSONResponse({"ok": True, "user_id": user_id, "new_role_id": new_role_id})
    return RedirectResponse(f"/guild/{guild.id}?saved=1&tab=vip", status_code=HTTP_303_SEE_OTHER)

@router.post("/guild/{guild_id}/embed-upload", response_class=JSONResponse)
async def embed_upload(
    request: Request,
    guild_id: int,
    file: UploadFile = File(...),
    embed_key: str = Form(""),
    csrf_token: str = Form(""),
):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    session_token = request.session.get("csrf_token")
    if not session_token or not secrets.compare_digest(str(csrf_token or ""), session_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    embed_key = str(embed_key or "").strip().lower()
    if embed_key not in {
        "rules",
        "booster",
        "influencer",
        "notifications",
        "support",
        "insta_verification",
        "custom",
    }:
        return JSONResponse({"ok": False, "error": "Embed invalida."}, status_code=400)

    content_type = str(file.content_type or "").lower()
    if not content_type.startswith("image/"):
        return JSONResponse({"ok": False, "error": "Envie uma imagem valida."}, status_code=400)

    data = await file.read()
    max_size = 8 * 1024 * 1024
    if len(data) > max_size:
        return JSONResponse({"ok": False, "error": "Imagem muito grande (max 8MB)."}, status_code=400)
    if not _is_supported_image_bytes(data):
        return JSONResponse({"ok": False, "error": "Formato de imagem invalido."}, status_code=400)

    ext = _guess_image_extension(file.filename, file.content_type)
    filename = f"g{int(guild_id)}_{embed_key}_{int(time.time())}_{secrets.token_hex(6)}{ext}"
    path = os.path.join(UPLOADS_DIR, filename)
    try:
        with open(path, "wb") as f:
            f.write(data)
    except OSError:
        return JSONResponse({"ok": False, "error": "Falha ao salvar a imagem."}, status_code=500)

    public_base = _build_public_base(request)
    return JSONResponse({"ok": True, "url": f"{public_base}/uploads/{filename}"})


@router.post("/guild/{guild_id}/custom-embeds/save", response_class=JSONResponse)
async def custom_embed_save(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(
        str(form.get("csrf_token") or ""), csrf_token
    ):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    embed_id_raw = str(form.get("embed_id") or "").strip()
    name = _safe_text(form.get("name"), 80, "")
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)
    channel_id, err = parse_channel_id(guild, form.get("channel_id"), "channel_id")
    if err:
        return JSONResponse({"ok": False, "error": f"Canal: {err}"}, status_code=400)
    description = _safe_text(form.get("description"), 4000, "")
    image_url = _safe_text(form.get("image_url"), 500, "")
    color = _normalize_embed_color(form.get("color"))
    if not name:
        return JSONResponse({"ok": False, "error": "Nome obrigatorio."}, status_code=400)
    if not channel_id:
        return JSONResponse({"ok": False, "error": "Canal obrigatorio."}, status_code=400)

    if embed_id_raw.isdigit():
        update_custom_embed(
            guild_id,
            int(embed_id_raw),
            name,
            int(channel_id),
            description,
            image_url,
            color,
        )
        return JSONResponse({"ok": True, "id": int(embed_id_raw)})

    new_id = create_custom_embed(
        guild_id, name, int(channel_id), description, image_url, color
    )
    return JSONResponse({"ok": True, "id": int(new_id)})


@router.post("/guild/{guild_id}/custom-embeds/{embed_id}/delete", response_class=JSONResponse)
async def custom_embed_delete(request: Request, guild_id: int, embed_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(
        str(form.get("csrf_token") or ""), csrf_token
    ):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)
    delete_custom_embed(guild_id, int(embed_id))
    return JSONResponse({"ok": True})


@router.post("/guild/{guild_id}/custom-embeds/{embed_id}/send", response_class=JSONResponse)
async def custom_embed_send(request: Request, guild_id: int, embed_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    if not csrf_token or not secrets.compare_digest(
        str(form.get("csrf_token") or ""), csrf_token
    ):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return JSONResponse({"ok": False, "error": "Servidor invalido."}, status_code=404)
    embed_data = get_custom_embed(guild_id, embed_id)
    if not embed_data:
        return JSONResponse({"ok": False, "error": "Embed nao encontrada."}, status_code=404)
    channel = guild.get_channel(int(embed_data.get("channel_id") or 0))
    if not isinstance(channel, discord.TextChannel):
        return JSONResponse({"ok": False, "error": "Canal invalido."}, status_code=400)
    embed_color = _normalize_embed_color(embed_data.get("color"))
    embed = discord.Embed(
        title=embed_data.get("name") or "Embed",
        description=embed_data.get("description") or "",
        color=discord.Color(int(embed_color[1:], 16)) if embed_color else discord.Color.blurple(),
    )
    image_url = _normalize_image_url_for_send(
        str(embed_data.get("image_url") or "").strip(),
        _build_public_base(request),
    )
    sent_channel_id = int(embed_data.get("sent_channel_id") or 0)
    sent_message_id = int(embed_data.get("sent_message_id") or 0)
    
    async def _send():
        if image_url:
            embed.set_image(url=image_url)
        action = "sent"
        message = None
        if sent_message_id > 0 and sent_channel_id == int(channel.id):
            try:
                previous = await channel.fetch_message(sent_message_id)
                await previous.delete()
                action = "resent"
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                message = None
        message = await channel.send(embed=embed)
        if action != "resent":
            action = "sent"
        return {"action": action, "message_id": int(message.id), "channel_id": int(channel.id)}

    try:
        send_result, loop_err = await run_in_bot_loop_safe(_send())
        if loop_err:
            return JSONResponse({"ok": False, "error": loop_err}, status_code=400)
        send_result = send_result or {}
        set_custom_embed_sent_message(
            guild_id,
            int(embed_id),
            int(send_result.get("channel_id") or int(channel.id)),
            int(send_result.get("message_id") or 0),
        )
    except discord.Forbidden:
        return JSONResponse({"ok": False, "error": "Sem permissao no canal."}, status_code=403)
    except discord.HTTPException as exc:
        return JSONResponse({"ok": False, "error": f"Falha ao enviar: {exc}"}, status_code=400)
    return JSONResponse({"ok": True, "action": str(send_result.get("action") or "sent")})


@router.post("/guild/{guild_id}", response_class=HTMLResponse)
async def guild_config_update(request: Request, guild_id: int):
    # Rota reescrita para robustez no salvamento
    redirect = require_login(request)
    if redirect:
        return redirect

    from panel.auth import get_client_key
    from panel.dependencies import update_limiter 
    from starlette.responses import RedirectResponse
    from starlette.status import HTTP_303_SEE_OTHER
    
    # 1. Validacao de Limite e Guilda
    key = get_client_key(request, "update")
    if not update_limiter.allow(key):
        return _render_guild_error(request, "Limite de atualizacao atingido.")
    
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response

    # Carregar dependencias
    commands = list_commands()
    config_obj = await get_guild_config(guild.id)

    # 2. Parsing do Formulario
    form = await request.form()
    wants_json = _wants_json_response(request)
    active_section = _normalize_section(
        form.get("active_section") or request.query_params.get("tab")
    )

    # Validacao CSRF
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        if wants_json:
            return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")

    cancel_giveaway_id_raw = str(form.get("cancel_giveaway_id") or "").strip()
    if cancel_giveaway_id_raw:
        if not cancel_giveaway_id_raw.isdigit():
            if wants_json:
                return JSONResponse({"ok": False, "error": "ID de sorteio invalido."}, status_code=400)
            return _render_guild_error(request, "ID de sorteio invalido.")
        giveaway_id = int(cancel_giveaway_id_raw)
        giveaway = get_giveaway(giveaway_id)
        if not giveaway or int(giveaway.get("guild_id") or 0) != int(guild.id):
            if wants_json:
                return JSONResponse({"ok": False, "error": "Sorteio nao encontrado."}, status_code=404)
            return _render_guild_error(request, "Sorteio nao encontrado.")
        if bool(giveaway.get("ended")) or bool(giveaway.get("cancelled")):
            if wants_json:
                return JSONResponse({"ok": False, "error": "Sorteio ja encerrado."}, status_code=400)
            return _render_guild_error(request, "Sorteio ja encerrado.")
        cancel_giveaway(giveaway_id)
        if wants_json:
            return JSONResponse({"ok": True, "cancelled": giveaway_id})
        return RedirectResponse(
            f"/guild/{guild.id}?saved=1&tab=modulos",
            status_code=HTTP_303_SEE_OTHER,
        )

    errors = []
    guild_emoji_ids = {int(emoji.id) for emoji in guild.emojis}

    prefix = _safe_text(form.get("prefix"), 32, config.DEFAULT_PREFIX)
    language = _safe_text(form.get("language"), 16, config.DEFAULT_LANGUAGE)

    core_fields = _parse_and_preserve_core_fields(
        guild=guild,
        form=form,
        config_obj=config_obj,
        errors=errors,
    )
    channel_fields = core_fields["channel_fields"]
    role_fields = core_fields["role_fields"]
    category_fields = core_fields["category_fields"]
    int_fields = core_fields["int_fields"]
    float_fields = core_fields["float_fields"]
    anti_role_delete_log_channel_id = core_fields["anti_role_delete_log_channel_id"]
    anti_kick_log_channel_id = core_fields["anti_kick_log_channel_id"]
    anti_ban_log_channel_id = core_fields["anti_ban_log_channel_id"]
    anti_channel_delete_log_channel_id = core_fields["anti_channel_delete_log_channel_id"]

    member_topic_digit_emoji_ids = _parse_member_topic_digit_emoji_ids(
        form=form,
        guild_emoji_ids=guild_emoji_ids,
        current_map=getattr(config_obj, "member_topic_digit_emoji_ids", {}) or {},
        errors=errors,
    )

    bool_flags = _parse_boolean_fields(
        form,
        [
            "anti_spam_enabled",
            "anti_spam_delete_messages",
            "anti_spam_log",
            "anti_link_enabled",
            "anti_link_delete_messages",
            "anti_link_log",
            "anti_crash_enabled",
            "anti_crash_log",
            "anti_role_delete_enabled",
            "anti_kick_enabled",
            "anti_ban_enabled",
            "anti_channel_delete_enabled",
            "min_account_age_enabled",
            "voice_chat_cleanup_enabled",
            "xp_enabled",
            "voice_audit_strict",
            "voice_audit_allow_multi_disconnect",
            "member_topic_use_emoji",
            "support_mention_staff",
            "support_require_close_reason",
            "support_lock_to_claimer",
            "support_enforce_business_hours",
            "insta_verification_enforce_business_hours",
            "anti_bot_enabled",
        ],
    )
    anti_spam_enabled = bool_flags["anti_spam_enabled"]
    anti_spam_delete_messages = bool_flags["anti_spam_delete_messages"]
    anti_spam_log = bool_flags["anti_spam_log"]
    anti_link_enabled = bool_flags["anti_link_enabled"]
    anti_link_delete_messages = bool_flags["anti_link_delete_messages"]
    anti_link_log = bool_flags["anti_link_log"]
    anti_crash_enabled = bool_flags["anti_crash_enabled"]
    anti_crash_log = bool_flags["anti_crash_log"]
    anti_role_delete_enabled = bool_flags["anti_role_delete_enabled"]
    anti_kick_enabled = bool_flags["anti_kick_enabled"]
    anti_ban_enabled = bool_flags["anti_ban_enabled"]
    anti_channel_delete_enabled = bool_flags["anti_channel_delete_enabled"]
    policy_fields = _parse_policy_fields(form, errors)
    anti_link_allowed_domains = policy_fields["anti_link_allowed_domains"]
    anti_role_delete_action = policy_fields["anti_role_delete_action"]
    anti_kick_action = policy_fields["anti_kick_action"]
    anti_ban_action = policy_fields["anti_ban_action"]
    anti_channel_delete_action = policy_fields["anti_channel_delete_action"]
    min_account_age_enabled = bool_flags["min_account_age_enabled"]
    voice_chat_cleanup_enabled = bool_flags["voice_chat_cleanup_enabled"]
    voice_chat_cleanup_time = policy_fields["voice_chat_cleanup_time"]
    support_business_hours_start = policy_fields["support_business_hours_start"]
    support_business_hours_end = policy_fields["support_business_hours_end"]
    insta_verification_business_hours_start = policy_fields[
        "insta_verification_business_hours_start"
    ]
    insta_verification_business_hours_end = policy_fields[
        "insta_verification_business_hours_end"
    ]
    xp_enabled = bool_flags["xp_enabled"]
    support_mention_staff = bool_flags["support_mention_staff"]
    support_require_close_reason = bool_flags["support_require_close_reason"]
    support_lock_to_claimer = bool_flags["support_lock_to_claimer"]
    support_enforce_business_hours = bool_flags["support_enforce_business_hours"]
    insta_verification_enforce_business_hours = bool_flags[
        "insta_verification_enforce_business_hours"
    ]
    anti_bot_enabled = bool_flags["anti_bot_enabled"]

    raw_warn_limit = form.get("warn_limit")
    if raw_warn_limit in {None, ""}:
        warn_limit = int(getattr(config_obj, "warn_limit", 3) or 3)
    else:
        warn_limit, err = parse_limited_int(raw_warn_limit, 1, 100)
        if err:
            errors.append(f"warn_limit: {err}")
    
    warn_action = str(form.get("warn_action") or "").strip().lower()
    if warn_action not in {"timeout", "kick", "ban"}:
        warn_action = "timeout"

    command_role_ids = _parse_command_role_ids(guild, form, commands)
    slash_enabled_commands = parse_selected_commands(
        form.getlist("slash_enabled_commands"),
        commands,
    )

    selections = _parse_role_and_module_selections(guild, form)
    admin_user_ids = selections["admin_user_ids"]
    admin_role_ids = selections["admin_role_ids"]
    support_staff_role_ids = selections["support_staff_role_ids"]
    insta_verification_staff_role_ids = selections["insta_verification_staff_role_ids"]
    vip_role_ids = selections["vip_role_ids"]
    enabled_modules = selections["enabled_modules"]

    welcome_message_text = _safe_text(form.get("welcome_message_text"), 800, "")
    welcome_message_prefix = _safe_text(form.get("welcome_message_prefix"), 64, "")
    member_topic_template = _safe_text(
        form.get("member_topic_template"),
        200,
        str(getattr(config_obj, "member_topic_template", "") or ""),
    )
    support_types = _parse_support_types(form.get("support_types"))
    embed_fields = _parse_embed_form_fields(form)
    voice_audit_strict = bool_flags["voice_audit_strict"]
    voice_audit_allow_multi_disconnect = bool_flags["voice_audit_allow_multi_disconnect"]
    member_topic_use_emoji = _parse_checkbox_with_default(
        form,
        "member_topic_use_emoji",
        bool(getattr(config_obj, "member_topic_use_emoji", True)),
    )

    vip_settings = _parse_vip_settings(
        guild=guild,
        form=form,
        vip_role_ids=vip_role_ids,
        current_vip_settings=getattr(config_obj, "vip_settings", {}) or {},
        errors=errors,
    )
    vip_notice_daily_mode = bool(form.get("vip_expiry_notice_daily_mode"))
    raw_vip_notice_days = str(form.get("vip_expiry_notice_days") or "").strip()
    if vip_notice_daily_mode or not raw_vip_notice_days:
        vip_expiry_notice_days = []
    else:
        parsed_days: list[int] = []
        for token in raw_vip_notice_days.replace(" ", "").split(","):
            if not token:
                continue
            if not token.isdigit():
                errors.append("vip_expiry_notice_days: use apenas numeros separados por virgula.")
                parsed_days = []
                break
            day_value = int(token)
            if day_value < 1 or day_value > 365:
                errors.append("vip_expiry_notice_days: cada dia deve estar entre 1 e 365.")
                parsed_days = []
                break
            parsed_days.append(day_value)
        vip_expiry_notice_days = sorted({int(day) for day in parsed_days}, reverse=True)[:10]
    mp_enabled = bool(form.get("mp_enabled"))
    vip_purchase_channel_id = _parse_channel_field(guild, form, "vip_purchase_channel_id", errors)
    vip_purchase_log_channel_id = _parse_category_fields(
        guild,
        form,
        ["vip_purchase_log_channel_id"],
        errors,
    )["vip_purchase_log_channel_id"]
    raw_pix_expire = form.get("vip_pix_expire_minutes")
    if raw_pix_expire in {None, ""}:
        vip_pix_expire_minutes = 15
    else:
        vip_pix_expire_minutes, pix_err = parse_limited_int(raw_pix_expire, 5, 120)
        if pix_err:
            errors.append(f"vip_pix_expire_minutes: {pix_err}")
            vip_pix_expire_minutes = 15
    mp_access_token = str(form.get("mp_access_token") or "").strip()
    mp_webhook_secret = str(form.get("mp_webhook_secret") or "").strip()
    mp_webhook_url = str(form.get("mp_webhook_url") or "").strip()
    current_vip_payment_settings = await get_vip_payment_settings(guild.id)
    vip_price_map: dict[str, str] = dict(
        (current_vip_payment_settings or {}).get("vip_price_map") or {}
    )
    for key in list(form.keys()):
        name = str(key or "").strip()
        match = re.match(r"^vip_price_(\d+)$", name)
        if not match:
            continue
        role_key = str(int(match.group(1)))
        raw_amount = form.get(name)
        amount = _parse_brl_amount(raw_amount)
        if amount is None:
            # Campo em branco ou inválido não apaga valor já salvo automaticamente.
            continue
        vip_price_map[role_key] = amount

    security_payload = _build_security_payload(
        anti_role_delete_log_channel_id=anti_role_delete_log_channel_id,
        anti_kick_log_channel_id=anti_kick_log_channel_id,
        anti_ban_log_channel_id=anti_ban_log_channel_id,
        anti_channel_delete_log_channel_id=anti_channel_delete_log_channel_id,
        anti_spam_enabled=anti_spam_enabled,
        anti_spam_delete_messages=anti_spam_delete_messages,
        anti_spam_log=anti_spam_log,
        anti_link_enabled=anti_link_enabled,
        anti_link_delete_messages=anti_link_delete_messages,
        anti_link_log=anti_link_log,
        anti_link_allowed_domains=anti_link_allowed_domains,
        anti_crash_enabled=anti_crash_enabled,
        anti_crash_log=anti_crash_log,
        anti_role_delete_enabled=anti_role_delete_enabled,
        anti_kick_enabled=anti_kick_enabled,
        anti_ban_enabled=anti_ban_enabled,
        anti_channel_delete_enabled=anti_channel_delete_enabled,
        anti_role_delete_action=anti_role_delete_action,
        anti_kick_action=anti_kick_action,
        anti_ban_action=anti_ban_action,
        anti_channel_delete_action=anti_channel_delete_action,
        min_account_age_enabled=min_account_age_enabled,
        voice_chat_cleanup_enabled=voice_chat_cleanup_enabled,
        voice_chat_cleanup_time=voice_chat_cleanup_time,
        xp_enabled=xp_enabled,
        slash_enabled_commands=slash_enabled_commands,
        command_role_ids=command_role_ids,
        anti_bot_enabled=anti_bot_enabled,
        warn_limit=warn_limit,
        warn_action=warn_action,
    )

    basic_payload = _build_basic_payload(
        prefix=prefix,
        language=language,
        welcome_message_text=welcome_message_text,
        welcome_message_prefix=welcome_message_prefix,
        member_topic_template=member_topic_template,
    )

    form_data = _build_guild_form_data(
        config_obj=config_obj,
        basic_payload=basic_payload,
        channel_fields=channel_fields,
        role_fields=role_fields,
        category_fields=category_fields,
        int_fields=int_fields,
        float_fields=float_fields,
        admin_user_ids=admin_user_ids,
        admin_role_ids=admin_role_ids,
        enabled_modules=enabled_modules,
        embed_fields=embed_fields,
        voice_audit_strict=voice_audit_strict,
        voice_audit_allow_multi_disconnect=voice_audit_allow_multi_disconnect,
        member_topic_use_emoji=member_topic_use_emoji,
        member_topic_digit_emoji_ids=member_topic_digit_emoji_ids,
        support_mention_staff=support_mention_staff,
        support_require_close_reason=support_require_close_reason,
        support_lock_to_claimer=support_lock_to_claimer,
        support_business_hours_start=support_business_hours_start,
        support_business_hours_end=support_business_hours_end,
        support_enforce_business_hours=support_enforce_business_hours,
        insta_verification_business_hours_start=insta_verification_business_hours_start,
        insta_verification_business_hours_end=insta_verification_business_hours_end,
        insta_verification_enforce_business_hours=insta_verification_enforce_business_hours,
        support_staff_role_ids=support_staff_role_ids,
        insta_verification_staff_role_ids=insta_verification_staff_role_ids,
        support_types=support_types,
        vip_role_ids=vip_role_ids,
        vip_settings=vip_settings,
        vip_expiry_notice_days=vip_expiry_notice_days,
        security_payload=security_payload,
        anti_bot_enabled=anti_bot_enabled,
        warn_limit=warn_limit,
        warn_action=warn_action,
    )
    vip_payment_updates = {
        "mp_enabled": bool(mp_enabled),
        "vip_purchase_channel_id": int(vip_purchase_channel_id or 0),
        "vip_purchase_log_channel_id": int(vip_purchase_log_channel_id or 0),
        "vip_pix_expire_minutes": int(vip_pix_expire_minutes or 15),
        "vip_price_map": dict(vip_price_map),
        "mp_access_token": mp_access_token,
        "mp_webhook_secret": mp_webhook_secret,
        "mp_webhook_url": mp_webhook_url,
    }

    _log_guild_save_payload(
        request=request,
        guild=guild,
        active_section=active_section,
        prefix=prefix,
        language=language,
        role_fields=role_fields,
        channel_fields=channel_fields,
        form=form,
    )

    # Validacao de erros antes de salvar
    if errors:
        return await _render_guild_validation_errors(
            request=request,
            wants_json=wants_json,
            errors=errors,
            guild=guild,
            config_obj=config_obj,
            commands=commands,
            form_data=form_data,
            active_section=active_section,
        )

    updates = dict(form_data)
    _log_guild_save_updates(request=request, guild=guild, updates=updates)

    previous_config = config_obj
    config_obj = await update_guild_config(guild.id, updates)
    _invalidate_publish_sync_cache(guild.id)
    await upsert_vip_payment_settings(guild.id, vip_payment_updates)
    form_data = updates
    readback = await get_guild_config(guild.id)
    _log_guild_save_readback(request=request, guild=guild, readback=readback)

    post_save_error = await _run_post_save_actions(
        form=form,
        guild=guild,
        form_data=form_data,
        previous_config=previous_config,
        config_obj=config_obj,
    )
    if post_save_error:
        if wants_json:
            return JSONResponse({"ok": False, "error": post_save_error}, status_code=400)
        return _render_guild_error(request, post_save_error)

    if wants_json:
        return JSONResponse({"ok": True, "saved": True})
    
    final_tab = _infer_redirect_tab(active_section, form, updates)

    target = (
        react_server_path(guild.id, final_tab)
        if has_spa_build()
        else f"/guild/{guild.id}?saved=1&tab={final_tab}"
    )
    return RedirectResponse(target, status_code=HTTP_303_SEE_OTHER)


