import os
import threading

import discord
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles
from starlette.status import HTTP_303_SEE_OTHER

import config
from app.bot_instance import bot
from db.repositories import get_guild_config, update_guild_config
from panel.auth import RateLimiter, get_client_key, require_login

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI()

app.add_middleware(
    SessionMiddleware,
    secret_key=config.PANEL_SECRET or "panel-disabled",
    session_cookie="panel_session",
    https_only=config.PANEL_COOKIE_SECURE,
    same_site="lax",
    max_age=config.PANEL_SESSION_SECONDS,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

login_limiter = RateLimiter(limit=5, window_seconds=300)
update_limiter = RateLimiter(limit=30, window_seconds=60)

MODULE_OPTIONS = [
    {"id": "moderation", "label": "Moderacao"},
    {"id": "welcome", "label": "Boas-vindas"},
    {"id": "logs", "label": "Logs"},
    {"id": "utilities", "label": "Utilitarios"},
]
ALLOWED_MODULES = [option["id"] for option in MODULE_OPTIONS]


def _list_commands() -> list[dict]:
    commands = []
    for cmd in bot.tree.walk_commands():
        commands.append(
            {
                "name": cmd.name,
                "description": getattr(cmd, "description", "") or "",
            }
        )
    commands.sort(key=lambda c: c["name"])
    return commands


def _parse_optional_int(raw):
    if raw is None:
        return 0, None
    raw = str(raw).strip()
    if raw in {"", "0"}:
        return 0, None
    if not raw.isdigit():
        return None, "valor invalido"
    return int(raw), None


def _parse_limited_int(raw, minimum: int, maximum: int):
    if raw is None:
        return None, "valor invalido"
    raw = str(raw).strip()
    if not raw.isdigit():
        return None, "valor invalido"
    value = int(raw)
    if value < minimum or value > maximum:
        return None, f"valor fora do limite {minimum}-{maximum}"
    return value, None


def _parse_limited_float(raw, minimum: float, maximum: float):
    if raw is None:
        return None, "valor invalido"
    raw = str(raw).strip().replace(",", ".")
    if raw in {"", "0"}:
        value = 0.0
    else:
        try:
            value = float(raw)
        except ValueError:
            return None, "valor invalido"
    if value < minimum or value > maximum:
        return None, f"valor fora do limite {minimum}-{maximum}"
    return value, None


def _parse_channel_id(guild: discord.Guild, raw, label: str):
    value, err = _parse_optional_int(raw)
    if err:
        return None, f"{label}: {err}"
    if value == 0:
        return 0, None
    channel = guild.get_channel(value)
    if not isinstance(channel, discord.TextChannel):
        return None, f"{label}: canal invalido"
    return value, None


def _parse_category_id(guild: discord.Guild, raw, label: str):
    value, err = _parse_optional_int(raw)
    if err:
        return None, f"{label}: {err}"
    if value == 0:
        return 0, None
    category = guild.get_channel(value)
    if not isinstance(category, discord.CategoryChannel):
        return None, f"{label}: categoria invalida"
    return value, None


def _parse_role_id(guild: discord.Guild, raw, label: str):
    value, err = _parse_optional_int(raw)
    if err:
        return None, f"{label}: {err}"
    if value == 0:
        return 0, None
    role = guild.get_role(value)
    if role is None:
        return None, f"{label}: cargo invalido"
    return value, None


def _parse_csv_ids(raw) -> list[int]:
    if raw is None:
        return []
    parts = str(raw).replace("\n", ",").split(",")
    ids = []
    for part in parts:
        value = part.strip()
        if value.isdigit():
            ids.append(int(value))
    return sorted(set(ids))


def _parse_digit_emoji_map(raw):
    if raw is None:
        return {}, None
    text = str(raw).replace("\r", "")
    invalid = []
    mapping = {}
    for part in text.replace("\n", ",").split(","):
        token = part.strip()
        if not token:
            continue
        if "=" in token:
            key, value = token.split("=", 1)
        elif ":" in token:
            key, value = token.split(":", 1)
        else:
            invalid.append(token)
            continue
        digit = key.strip()
        emoji_id = value.strip()
        if digit.isdigit() and len(digit) == 1 and emoji_id.isdigit():
            mapping[digit] = emoji_id
        else:
            invalid.append(token)
    if invalid:
        return mapping, "formato invalido (use 0=emoji_id)"
    return mapping, None


def _build_emoji_catalog(guild: discord.Guild) -> list[dict]:
    emojis = sorted(guild.emojis, key=lambda e: e.name.lower())
    return [
        {
            "id": int(emoji.id),
            "name": emoji.name,
            "url": str(emoji.url),
            "animated": bool(emoji.animated),
        }
        for emoji in emojis
    ]


def _build_emoji_previews(guild: discord.Guild, emoji_ids) -> list[dict]:
    previews = []
    seen = set()
    emojis_by_id = {int(emoji.id): emoji for emoji in guild.emojis}
    for raw_id in emoji_ids or []:
        try:
            emoji_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if emoji_id in seen:
            continue
        seen.add(emoji_id)
        emoji = emojis_by_id.get(emoji_id)
        if emoji:
            previews.append(
                {
                    "id": emoji_id,
                    "name": emoji.name,
                    "url": str(emoji.url),
                    "exists": True,
                }
            )
            continue
        url = f"https://cdn.discordapp.com/emojis/{emoji_id}.png?size=64&quality=lossless"
        previews.append(
            {
                "id": emoji_id,
                "name": str(emoji_id),
                "url": url,
                "exists": False,
            }
        )
    return previews


def _prioritize_selected_emojis(catalog: list[dict], selected_ids) -> list[dict]:
    selected = {int(value) for value in (selected_ids or []) if str(value).isdigit()}
    if not selected:
        return catalog
    chosen = [emoji for emoji in catalog if int(emoji["id"]) in selected]
    others = [emoji for emoji in catalog if int(emoji["id"]) not in selected]
    return chosen + others


def _template_context(request: Request, **extra):
    context = {"request": request}
    context.update(extra)
    return context


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


@app.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return templates.TemplateResponse(
        "login.html",
        _template_context(request, error=None),
    )


@app.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request):
    if not config.PANEL_SECRET:
        return templates.TemplateResponse(
            "login.html",
            _template_context(request, error="PANEL_SECRET nao configurado."),
        )
    key = get_client_key(request, "login")
    if not login_limiter.allow(key):
        return templates.TemplateResponse(
            "login.html",
            _template_context(request, error="Limite de tentativas atingido."),
        )
    form = await request.form()
    password = str(form.get("password") or "")
    if password != config.PANEL_SECRET:
        return templates.TemplateResponse(
            "login.html",
            _template_context(request, error="Senha invalida."),
        )
    request.session["auth"] = True
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


@app.get("/logout", response_class=HTMLResponse)
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
    return templates.TemplateResponse(
        "dashboard.html",
        _template_context(request, guilds=guilds),
    )


@app.get("/guild/{guild_id}", response_class=HTMLResponse)
async def guild_config_view(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild = bot.get_guild(int(guild_id))
    if guild is None:
        return templates.TemplateResponse(
            "guild.html",
            _template_context(request, error="Servidor nao encontrado."),
        )
    saved = request.query_params.get("saved") == "1"
    config_obj = await get_guild_config(guild.id)
    channels = sorted(guild.text_channels, key=lambda c: c.position)
    categories = sorted(guild.categories, key=lambda c: c.position)
    roles = sorted([r for r in guild.roles if not r.is_default()], key=lambda r: r.position, reverse=True)
    emoji_catalog = _build_emoji_catalog(guild)
    emoji_reaction_catalog = _prioritize_selected_emojis(
        emoji_catalog, config_obj.insta_reaction_emoji_ids
    )
    insta_emoji_previews = _build_emoji_previews(guild, config_obj.insta_reaction_emoji_ids)
    commands = _list_commands()
    return templates.TemplateResponse(
        "guild.html",
        _template_context(
            request,
            guild=guild,
            config=config_obj,
            channels=channels,
            categories=categories,
            roles=roles,
            emoji_catalog=emoji_catalog,
            emoji_reaction_catalog=emoji_reaction_catalog,
            insta_emoji_previews=insta_emoji_previews,
            errors=[],
            form_data=None,
            saved=saved,
            modules=MODULE_OPTIONS,
            commands=commands,
        ),
    )


@app.post("/guild/{guild_id}", response_class=HTMLResponse)
async def guild_config_update(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    key = get_client_key(request, "update")
    if not update_limiter.allow(key):
        return templates.TemplateResponse(
            "guild.html",
            _template_context(request, error="Limite de atualizacao atingido."),
        )
    guild = bot.get_guild(int(guild_id))
    if guild is None:
        return templates.TemplateResponse(
            "guild.html",
            _template_context(request, error="Servidor nao encontrado."),
        )
    commands = _list_commands()
    guild_emoji_ids = {int(emoji.id) for emoji in guild.emojis}
    form = await request.form()
    errors = []

    prefix = str(form.get("prefix") or "").strip() or config.DEFAULT_PREFIX
    language = str(form.get("language") or "").strip() or config.DEFAULT_LANGUAGE

    log_channel_id, err = _parse_channel_id(guild, form.get("log_channel_id"), "log_channel_id")
    if err:
        errors.append(err)
    command_channel_id, err = _parse_channel_id(
        guild, form.get("command_channel_id"), "command_channel_id"
    )
    if err:
        errors.append(err)
    welcome_channel_id, err = _parse_channel_id(
        guild, form.get("welcome_channel_id"), "welcome_channel_id"
    )
    if err:
        errors.append(err)
    castigo_role_id, err = _parse_role_id(guild, form.get("castigo_role_id"), "castigo_role_id")
    if err:
        errors.append(err)
    muted_role_id, err = _parse_role_id(guild, form.get("muted_role_id"), "muted_role_id")
    if err:
        errors.append(err)
    log_category_id, err = _parse_category_id(guild, form.get("log_category_id"), "log_category_id")
    if err:
        errors.append(err)

    welcome_delete_seconds, err = _parse_limited_int(
        form.get("welcome_delete_seconds"), 0, 86400
    )
    if err:
        errors.append(f"welcome_delete_seconds: {err}")
    command_delete_seconds, err = _parse_limited_int(
        form.get("command_delete_seconds"), 0, 86400
    )
    if err:
        errors.append(f"command_delete_seconds: {err}")
    default_timeout_minutes, err = _parse_limited_int(
        form.get("default_timeout_minutes"), 0, 10080
    )
    if err:
        errors.append(f"default_timeout_minutes: {err}")

    invites_fetch_cooldown_seconds, err = _parse_limited_int(
        form.get("invites_fetch_cooldown_seconds"), 0, 3600
    )
    if err:
        errors.append(f"invites_fetch_cooldown_seconds: {err}")
    audit_log_cache_seconds, err = _parse_limited_int(form.get("audit_log_cache_seconds"), 0, 3600)
    if err:
        errors.append(f"audit_log_cache_seconds: {err}")
    channel_audit_cache_seconds, err = _parse_limited_int(
        form.get("channel_audit_cache_seconds"), 0, 3600
    )
    if err:
        errors.append(f"channel_audit_cache_seconds: {err}")
    voice_audit_delay_seconds, err = _parse_limited_int(
        form.get("voice_audit_delay_seconds"), 0, 60
    )
    if err:
        errors.append(f"voice_audit_delay_seconds: {err}")
    voice_audit_max_age_seconds, err = _parse_limited_int(
        form.get("voice_audit_max_age_seconds"), 0, 120
    )
    if err:
        errors.append(f"voice_audit_max_age_seconds: {err}")
    voice_call_min_seconds, err = _parse_limited_int(form.get("voice_call_min_seconds"), 0, 86400)
    if err:
        errors.append(f"voice_call_min_seconds: {err}")
    clear_purge_limit, err = _parse_limited_int(form.get("clear_purge_limit"), 0, 10000)
    if err:
        errors.append(f"clear_purge_limit: {err}")
    clear_purge_batch_size, err = _parse_limited_int(form.get("clear_purge_batch_size"), 1, 100)
    if err:
        errors.append(f"clear_purge_batch_size: {err}")
    clear_purge_batch_delay_seconds, err = _parse_limited_int(
        form.get("clear_purge_batch_delay_seconds"), 0, 30
    )
    if err:
        errors.append(f"clear_purge_batch_delay_seconds: {err}")
    call_time_delete_seconds, err = _parse_limited_int(
        form.get("call_time_delete_seconds"), 0, 86400
    )
    if err:
        errors.append(f"call_time_delete_seconds: {err}")
    top_call_delete_seconds, err = _parse_limited_int(
        form.get("top_call_delete_seconds"), 0, 86400
    )
    if err:
        errors.append(f"top_call_delete_seconds: {err}")

    insta_boys_channel_id, err = _parse_channel_id(
        guild, form.get("insta_boys_channel_id"), "insta_boys_channel_id"
    )
    if err:
        errors.append(err)
    insta_girls_channel_id, err = _parse_channel_id(
        guild, form.get("insta_girls_channel_id"), "insta_girls_channel_id"
    )
    if err:
        errors.append(err)
    insta_reaction_delay_seconds, err = _parse_limited_float(
        form.get("insta_reaction_delay_seconds"), 0.0, 10.0
    )
    if err:
        errors.append(f"insta_reaction_delay_seconds: {err}")
    insta_reaction_min_interval_seconds, err = _parse_limited_int(
        form.get("insta_reaction_min_interval_seconds"), 0, 3600
    )
    if err:
        errors.append(f"insta_reaction_min_interval_seconds: {err}")
    insta_reaction_cache_max, err = _parse_limited_int(
        form.get("insta_reaction_cache_max"), 100, 10000
    )
    if err:
        errors.append(f"insta_reaction_cache_max: {err}")

    member_topic_channel_id, err = _parse_channel_id(
        guild, form.get("member_topic_channel_id"), "member_topic_channel_id"
    )
    if err:
        errors.append(err)
    member_topic_cooldown_seconds, err = _parse_limited_int(
        form.get("member_topic_cooldown_seconds"), 0, 3600
    )
    if err:
        errors.append(f"member_topic_cooldown_seconds: {err}")
    member_topic_digit_emoji_ids, err = _parse_digit_emoji_map(
        form.get("member_topic_digit_emoji_ids")
    )
    if err:
        errors.append(f"member_topic_digit_emoji_ids: {err}")

    anti_spam_message_limit, err = _parse_limited_int(
        form.get("anti_spam_message_limit"), 2, 50
    )
    if err:
        errors.append(f"anti_spam_message_limit: {err}")
    anti_spam_window_seconds, err = _parse_limited_int(
        form.get("anti_spam_window_seconds"), 2, 120
    )
    if err:
        errors.append(f"anti_spam_window_seconds: {err}")
    anti_spam_timeout_minutes, err = _parse_limited_int(
        form.get("anti_spam_timeout_minutes"), 0, 1440
    )
    if err:
        errors.append(f"anti_spam_timeout_minutes: {err}")

    anti_spam_enabled = bool(form.get("anti_spam_enabled"))
    anti_spam_delete_messages = bool(form.get("anti_spam_delete_messages"))
    anti_spam_log = bool(form.get("anti_spam_log"))
    anti_crash_enabled = bool(form.get("anti_crash_enabled"))
    anti_crash_log = bool(form.get("anti_crash_log"))
    min_account_age_enabled = bool(form.get("min_account_age_enabled"))
    min_account_age_days, err = _parse_limited_int(
        form.get("min_account_age_days"), 0, 3650
    )
    if err:
        errors.append(f"min_account_age_days: {err}")
    command_role_ids = {}
    for cmd in commands:
        key = f"command_roles_{cmd['name']}"
        selected = []
        for rid in form.getlist(key):
            raw = str(rid).strip()
            if not raw.isdigit():
                continue
            role = guild.get_role(int(raw))
            if role:
                selected.append(int(role.id))
        if selected:
            command_role_ids[cmd["name"]] = sorted(set(selected))

    admin_user_ids = _parse_csv_ids(form.get("admin_user_ids"))
    admin_role_ids = [rid for rid in form.getlist("admin_role_ids") if str(rid).isdigit()]
    admin_role_ids = sorted({int(rid) for rid in admin_role_ids if guild.get_role(int(rid))})

    raw_emoji_ids = []
    for rid in form.getlist("insta_reaction_emoji_ids"):
        rid = str(rid).strip()
        if rid.isdigit():
            raw_emoji_ids.append(int(rid))
    insta_reaction_emoji_ids = sorted({rid for rid in raw_emoji_ids if rid in guild_emoji_ids})

    enabled_modules = [mod for mod in form.getlist("enabled_modules") if mod in ALLOWED_MODULES]

    welcome_message_text = str(form.get("welcome_message_text") or "").strip()
    welcome_message_prefix = str(form.get("welcome_message_prefix") or "").strip()
    castigo_role_name = str(form.get("castigo_role_name") or "").strip()
    muted_role_name = str(form.get("muted_role_name") or "").strip()
    member_topic_template = str(form.get("member_topic_template") or "").strip()
    voice_audit_strict = bool(form.get("voice_audit_strict"))
    voice_audit_allow_multi_disconnect = bool(form.get("voice_audit_allow_multi_disconnect"))
    member_topic_use_emoji = bool(form.get("member_topic_use_emoji"))

    channels = sorted(guild.text_channels, key=lambda c: c.position)
    categories = sorted(guild.categories, key=lambda c: c.position)
    roles = sorted([r for r in guild.roles if not r.is_default()], key=lambda r: r.position, reverse=True)
    emoji_catalog = _build_emoji_catalog(guild)
    emoji_reaction_catalog = _prioritize_selected_emojis(emoji_catalog, insta_reaction_emoji_ids)
    insta_emoji_previews = _build_emoji_previews(guild, insta_reaction_emoji_ids)

    form_data = {
        "prefix": prefix,
        "language": language,
        "log_channel_id": log_channel_id,
        "command_channel_id": command_channel_id,
        "welcome_channel_id": welcome_channel_id,
        "castigo_role_id": castigo_role_id,
        "muted_role_id": muted_role_id,
        "log_category_id": log_category_id,
        "welcome_delete_seconds": welcome_delete_seconds,
        "command_delete_seconds": command_delete_seconds,
        "default_timeout_minutes": default_timeout_minutes,
        "admin_user_ids": admin_user_ids,
        "admin_role_ids": admin_role_ids,
        "enabled_modules": enabled_modules,
        "welcome_message_text": welcome_message_text,
        "welcome_message_prefix": welcome_message_prefix,
        "castigo_role_name": castigo_role_name,
        "muted_role_name": muted_role_name,
        "invites_fetch_cooldown_seconds": invites_fetch_cooldown_seconds,
        "audit_log_cache_seconds": audit_log_cache_seconds,
        "channel_audit_cache_seconds": channel_audit_cache_seconds,
        "voice_audit_delay_seconds": voice_audit_delay_seconds,
        "voice_audit_max_age_seconds": voice_audit_max_age_seconds,
        "voice_audit_strict": voice_audit_strict,
        "voice_audit_allow_multi_disconnect": voice_audit_allow_multi_disconnect,
        "voice_call_min_seconds": voice_call_min_seconds,
        "clear_purge_limit": clear_purge_limit,
        "clear_purge_batch_size": clear_purge_batch_size,
        "clear_purge_batch_delay_seconds": clear_purge_batch_delay_seconds,
        "call_time_delete_seconds": call_time_delete_seconds,
        "top_call_delete_seconds": top_call_delete_seconds,
        "insta_boys_channel_id": insta_boys_channel_id,
        "insta_girls_channel_id": insta_girls_channel_id,
        "insta_reaction_emoji_ids": insta_reaction_emoji_ids,
        "insta_reaction_delay_seconds": insta_reaction_delay_seconds,
        "insta_reaction_min_interval_seconds": insta_reaction_min_interval_seconds,
        "insta_reaction_cache_max": insta_reaction_cache_max,
        "member_topic_channel_id": member_topic_channel_id,
        "member_topic_template": member_topic_template,
        "member_topic_cooldown_seconds": member_topic_cooldown_seconds,
        "member_topic_use_emoji": member_topic_use_emoji,
        "member_topic_digit_emoji_ids": member_topic_digit_emoji_ids,
        "anti_spam_enabled": anti_spam_enabled,
        "anti_spam_message_limit": anti_spam_message_limit,
        "anti_spam_window_seconds": anti_spam_window_seconds,
        "anti_spam_timeout_minutes": anti_spam_timeout_minutes,
        "anti_spam_delete_messages": anti_spam_delete_messages,
        "anti_spam_log": anti_spam_log,
        "anti_crash_enabled": anti_crash_enabled,
        "anti_crash_log": anti_crash_log,
        "min_account_age_enabled": min_account_age_enabled,
        "min_account_age_days": min_account_age_days,
        "command_role_ids": command_role_ids,
    }

    if errors:
        config_obj = await get_guild_config(guild.id)
        return templates.TemplateResponse(
            "guild.html",
            _template_context(
                request,
                guild=guild,
                config=config_obj,
                channels=channels,
                categories=categories,
                roles=roles,
                emoji_catalog=emoji_catalog,
                emoji_reaction_catalog=emoji_reaction_catalog,
                insta_emoji_previews=insta_emoji_previews,
                errors=errors,
                form_data=form_data,
                saved=False,
                modules=MODULE_OPTIONS,
                commands=commands,
            ),
        )

    updates = {
        "prefix": prefix,
        "language": language,
        "log_channel_id": log_channel_id,
        "command_channel_id": command_channel_id,
        "welcome_channel_id": welcome_channel_id,
        "castigo_role_id": castigo_role_id,
        "muted_role_id": muted_role_id,
        "log_category_id": log_category_id,
        "welcome_delete_seconds": welcome_delete_seconds,
        "command_delete_seconds": command_delete_seconds,
        "default_timeout_minutes": default_timeout_minutes,
        "admin_user_ids": admin_user_ids,
        "admin_role_ids": admin_role_ids,
        "enabled_modules": enabled_modules,
        "welcome_message_text": welcome_message_text,
        "welcome_message_prefix": welcome_message_prefix,
        "castigo_role_name": castigo_role_name,
        "muted_role_name": muted_role_name,
        "invites_fetch_cooldown_seconds": invites_fetch_cooldown_seconds,
        "audit_log_cache_seconds": audit_log_cache_seconds,
        "channel_audit_cache_seconds": channel_audit_cache_seconds,
        "voice_audit_delay_seconds": voice_audit_delay_seconds,
        "voice_audit_max_age_seconds": voice_audit_max_age_seconds,
        "voice_audit_strict": voice_audit_strict,
        "voice_audit_allow_multi_disconnect": voice_audit_allow_multi_disconnect,
        "voice_call_min_seconds": voice_call_min_seconds,
        "clear_purge_limit": clear_purge_limit,
        "clear_purge_batch_size": clear_purge_batch_size,
        "clear_purge_batch_delay_seconds": clear_purge_batch_delay_seconds,
        "call_time_delete_seconds": call_time_delete_seconds,
        "top_call_delete_seconds": top_call_delete_seconds,
        "insta_boys_channel_id": insta_boys_channel_id,
        "insta_girls_channel_id": insta_girls_channel_id,
        "insta_reaction_emoji_ids": insta_reaction_emoji_ids,
        "insta_reaction_delay_seconds": insta_reaction_delay_seconds,
        "insta_reaction_min_interval_seconds": insta_reaction_min_interval_seconds,
        "insta_reaction_cache_max": insta_reaction_cache_max,
        "member_topic_channel_id": member_topic_channel_id,
        "member_topic_template": member_topic_template,
        "member_topic_cooldown_seconds": member_topic_cooldown_seconds,
        "member_topic_use_emoji": member_topic_use_emoji,
        "member_topic_digit_emoji_ids": member_topic_digit_emoji_ids,
        "anti_spam_enabled": anti_spam_enabled,
        "anti_spam_message_limit": anti_spam_message_limit,
        "anti_spam_window_seconds": anti_spam_window_seconds,
        "anti_spam_timeout_minutes": anti_spam_timeout_minutes,
        "anti_spam_delete_messages": anti_spam_delete_messages,
        "anti_spam_log": anti_spam_log,
        "anti_crash_enabled": anti_crash_enabled,
        "anti_crash_log": anti_crash_log,
        "min_account_age_enabled": min_account_age_enabled,
        "min_account_age_days": min_account_age_days,
        "command_role_ids": command_role_ids,
    }
    config_obj = await update_guild_config(guild.id, updates)
    insta_emoji_previews = _build_emoji_previews(guild, config_obj.insta_reaction_emoji_ids)

    return RedirectResponse(
        f"/guild/{guild.id}?saved=1",
        status_code=HTTP_303_SEE_OTHER,
    )


def start_panel():
    if not config.PANEL_SECRET:
        print("PANEL_SECRET nao definido; painel desativado.")
        return None

    import uvicorn

    def _run():
        uvicorn.run(
            app,
            host=config.PANEL_HOST,
            port=config.PANEL_PORT,
            log_level="info",
        )

    thread = threading.Thread(target=_run, name="panel", daemon=True)
    thread.start()
    return thread
