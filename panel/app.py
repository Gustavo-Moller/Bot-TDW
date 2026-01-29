import os
import threading
import json
import secrets
import urllib.parse
import urllib.request
import urllib.error
import base64
import hashlib
from datetime import datetime, timezone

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
from panel.helpers import (
    ALLOWED_MODULES,
    MODULE_OPTIONS,
    build_emoji_catalog,
    build_emoji_previews,
    list_commands,
    parse_category_id,
    parse_channel_id,
    parse_csv_ids,
    parse_digit_emoji_map,
    parse_emoji_ids,
    parse_enabled_modules,
    parse_limited_float,
    parse_limited_int,
    parse_role_id,
    parse_valid_role_ids,
    parse_time_hhmm,
    prioritize_selected_emojis,
    template_context,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")
DATA_DIR = os.path.join(os.path.dirname(BASE_DIR), "data")
ACCESS_STORE_PATH = os.path.join(DATA_DIR, "panel_access.json")

app = FastAPI()

_cookie_https_only = config.PANEL_COOKIE_SECURE or (
    bool(config.PANEL_PUBLIC_URL) and config.PANEL_PUBLIC_URL.startswith("https://")
)
app.add_middleware(
    SessionMiddleware,
    secret_key=config.PANEL_SECRET or "panel-disabled",
    session_cookie="panel_session",
    https_only=_cookie_https_only,
    same_site="lax",
    max_age=config.PANEL_SESSION_SECONDS,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

login_limiter = RateLimiter(limit=5, window_seconds=300)
update_limiter = RateLimiter(limit=30, window_seconds=60)


def _render_login(request: Request, error: str | None):
    access_required = bool(config.PANEL_ACCESS_CODES)
    access_code = str(request.session.get("access_code") or "").strip()
    return templates.TemplateResponse(
        "login.html",
        template_context(
            request,
            error=error,
            access_required=access_required,
            access_code_set=bool(access_code),
        ),
    )


def _build_public_base(request: Request) -> str:
    if config.PANEL_PUBLIC_URL:
        return config.PANEL_PUBLIC_URL
    return str(request.base_url).rstrip("/")


def _oauth_redirect_uri(request: Request, provider: str) -> str:
    return f"{_build_public_base(request)}/oauth/{provider}/callback"


def _is_allowed_email(email: str) -> bool:
    if not config.PANEL_ALLOWED_EMAILS:
        return True
    return email.lower() in {e.lower() for e in config.PANEL_ALLOWED_EMAILS}


def _is_allowed_discord(user_id: str) -> bool:
    if not config.PANEL_ALLOWED_DISCORD_IDS:
        return True
    return user_id in set(config.PANEL_ALLOWED_DISCORD_IDS)


def _is_access_code_valid(request: Request) -> bool:
    if not config.PANEL_ACCESS_CODES and not _load_access_store()["codes"]:
        return True
    code = str(request.session.get("access_code") or "").strip()
    if not code:
        return False
    if code in set(config.PANEL_ACCESS_CODES):
        return True
    return _is_code_in_store(code)


def _ensure_access_code(request: Request):
    if _is_access_code_valid(request):
        return None
    return _render_login(request, "Codigo de acesso invalido.")


def _save_oauth_session(request: Request, provider: str, user: dict) -> None:
    request.session["auth"] = True
    request.session["oauth_provider"] = provider
    request.session["oauth_user"] = user


def _render_guild_error(request: Request, message: str):
    return templates.TemplateResponse(
        "guild.html",
        template_context(request, error=message),
    )


def _render_guild_page(
    request: Request,
    *,
    guild,
    config_obj,
    channels,
    categories,
    roles,
    emoji_catalog,
    emoji_reaction_catalog,
    insta_emoji_previews,
    errors,
    form_data,
    saved,
    commands,
):
    return templates.TemplateResponse(
        "guild.html",
        template_context(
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
            saved=saved,
            modules=MODULE_OPTIONS,
            commands=commands,
            csrf_token=request.session.get("csrf_token"),
        ),
    )


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _load_access_store():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except OSError:
        pass
    if not os.path.exists(ACCESS_STORE_PATH):
        return {"codes": [], "logs": []}
    try:
        with open(ACCESS_STORE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"codes": [], "logs": []}
    if not isinstance(data, dict):
        return {"codes": [], "logs": []}
    data.setdefault("codes", [])
    data.setdefault("logs", [])
    return data


def _save_access_store(data):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(ACCESS_STORE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=True, indent=2)
    except OSError:
        pass


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _is_code_in_store(code: str) -> bool:
    data = _load_access_store()
    target = _hash_code(code)
    for entry in data["codes"]:
        if entry.get("hash") == target and entry.get("active", True):
            return True
    return False


def _mask_code_entry(entry: dict) -> str:
    prefix = entry.get("prefix") or ""
    suffix = entry.get("suffix") or ""
    if prefix or suffix:
        return f"{prefix}...{suffix}"
    return "******"


def _export_access_logs_csv(logs: list[dict]) -> str:
    header = "ts,ip,provider,user,success,reason"
    lines = [header]
    for entry in logs:
        values = [
            str(entry.get("ts", "")),
            str(entry.get("ip", "")),
            str(entry.get("provider", "")),
            str(entry.get("user", "")),
            "1" if entry.get("success") else "0",
            str(entry.get("reason", "")),
        ]
        escaped = []
        for value in values:
            text = value.replace('"', '""')
            if any(ch in text for ch in [",", "\n", '"']):
                text = f'"{text}"'
            escaped.append(text)
        lines.append(",".join(escaped))
    return "\n".join(lines)


def _log_access_event(request: Request, provider: str, user_label: str, success: bool, reason: str = ""):
    data = _load_access_store()
    ip = request.client.host if request.client else "unknown"
    data["logs"].append(
        {
            "ts": _utc_now(),
            "ip": ip,
            "provider": provider,
            "user": user_label,
            "success": bool(success),
            "reason": reason,
        }
    )
    data["logs"] = data["logs"][-200:]
    _save_access_store(data)


def _build_guild_context(guild, config_obj, emoji_ids=None, commands=None):
    channels = sorted(guild.text_channels, key=lambda c: c.position)
    categories = sorted(guild.categories, key=lambda c: c.position)
    roles = sorted([r for r in guild.roles if not r.is_default()], key=lambda r: r.position, reverse=True)
    emoji_catalog = build_emoji_catalog(guild)
    selected_ids = config_obj.insta_reaction_emoji_ids if emoji_ids is None else emoji_ids
    emoji_reaction_catalog = prioritize_selected_emojis(emoji_catalog, selected_ids)
    insta_emoji_previews = build_emoji_previews(guild, selected_ids)
    if commands is None:
        commands = list_commands()
    return (
        channels,
        categories,
        roles,
        emoji_catalog,
        emoji_reaction_catalog,
        insta_emoji_previews,
        commands,
    )


def _discord_oauth_config_error() -> str | None:
    if not config.DISCORD_CLIENT_ID or not config.DISCORD_CLIENT_SECRET:
        return "Discord OAuth nao configurado."
    client_id = config.DISCORD_CLIENT_ID.strip()
    client_secret = config.DISCORD_CLIENT_SECRET.strip()
    # Discord client_id e sempre numerico; se vier com letras, provavelmente foi trocado com o secret.
    if not client_id.isdigit():
        return (
            "Discord OAuth invalido: DISCORD_CLIENT_ID deve ser numerico. "
            "Confira se o ID e o SECRET nao estao trocados."
        )
    # Secret normalmente tem letras; se for apenas numeros, provavelmente trocaram.
    if client_secret.isdigit():
        return (
            "Discord OAuth invalido: DISCORD_CLIENT_SECRET nao deve ser apenas numeros. "
            "Confira se o ID e o SECRET nao estao trocados."
        )
    return None


def _get_guild_or_error(request: Request, guild_id: int):
    guild = bot.get_guild(int(guild_id))
    if guild is None:
        return None, _render_guild_error(request, "Servidor nao encontrado.")
    return guild, None


def _ensure_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def _parse_channel_field(guild, form, name: str, errors: list[str]):
    value, err = parse_channel_id(guild, form.get(name), name)
    if err:
        errors.append(err)
    return value


def _parse_category_field(guild, form, name: str, errors: list[str]):
    value, err = parse_category_id(guild, form.get(name), name)
    if err:
        errors.append(err)
    return value


def _parse_role_field(guild, form, name: str, errors: list[str]):
    value, err = parse_role_id(guild, form.get(name), name)
    if err:
        errors.append(err)
    return value


def _parse_int_field(form, name: str, minimum: int, maximum: int, errors: list[str]):
    value, err = parse_limited_int(form.get(name), minimum, maximum)
    if err:
        errors.append(f"{name}: {err}")
    return value


def _parse_float_field(form, name: str, minimum: float, maximum: float, errors: list[str]):
    value, err = parse_limited_float(form.get(name), minimum, maximum)
    if err:
        errors.append(f"{name}: {err}")
    return value


def _parse_channel_fields(guild, form, names: list[str], errors: list[str]) -> dict:
    return {name: _parse_channel_field(guild, form, name, errors) for name in names}


def _parse_category_fields(guild, form, names: list[str], errors: list[str]) -> dict:
    return {name: _parse_category_field(guild, form, name, errors) for name in names}


def _parse_role_fields(guild, form, names: list[str], errors: list[str]) -> dict:
    return {name: _parse_role_field(guild, form, name, errors) for name in names}


def _parse_int_fields(
    form, fields: list[tuple[str, int, int]], errors: list[str]
) -> dict:
    return {
        name: _parse_int_field(form, name, minimum, maximum, errors)
        for name, minimum, maximum in fields
    }


def _parse_float_fields(
    form, fields: list[tuple[str, float, float]], errors: list[str]
) -> dict:
    return {
        name: _parse_float_field(form, name, minimum, maximum, errors)
        for name, minimum, maximum in fields
    }



@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


@app.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return _render_login(request, None)

@app.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request):
    return _render_login(request, "Login por senha desativado. Use Google ou Discord.")


@app.post("/login/access", response_class=HTMLResponse)
async def login_access_code(request: Request):
    form = await request.form()
    access_code = str(form.get("access_code") or "").strip()
    if not access_code:
        return _render_login(request, "Informe o codigo de acesso.")
    request.session["access_code"] = access_code
    if not _is_access_code_valid(request):
        _log_access_event(request, "access_code", "n/a", False, "invalid_code")
        return _render_login(request, "Codigo de acesso invalido.")
    _log_access_event(request, "access_code", "n/a", True, "code_ok")
    return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)


@app.get("/login/google", response_class=HTMLResponse)
async def login_google(request: Request):
    if not config.GOOGLE_CLIENT_ID or not config.GOOGLE_CLIENT_SECRET:
        return _render_login(request, "Google OAuth nao configurado.")
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    state = secrets.token_urlsafe(16)
    request.session["oauth_state"] = state
    params = {
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": _oauth_redirect_uri(request, "google"),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "consent",
    }
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    return RedirectResponse(url, status_code=HTTP_303_SEE_OTHER)


@app.get("/login/discord", response_class=HTMLResponse)
async def login_discord(request: Request):
    config_error = _discord_oauth_config_error()
    if config_error:
        return _render_login(request, config_error)
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    redirect_uri = _oauth_redirect_uri(request, "discord")
    print(
        f"[OAuth Discord] Login start client_id={config.DISCORD_CLIENT_ID} "
        f"redirect_uri={redirect_uri}"
    )
    state = secrets.token_urlsafe(16)
    request.session["oauth_state"] = state
    params = {
        "client_id": config.DISCORD_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "identify email",
        "state": state,
        "prompt": "consent",
    }
    url = "https://discord.com/oauth2/authorize?" + urllib.parse.urlencode(params)
    return RedirectResponse(url, status_code=HTTP_303_SEE_OTHER)


@app.get("/oauth/google/callback", response_class=HTMLResponse)
async def oauth_google_callback(request: Request):
    params = request.query_params
    if params.get("error"):
        return _render_login(request, "Login Google cancelado.")
    if params.get("state") != request.session.get("oauth_state"):
        return _render_login(request, "Estado OAuth invalido.")
    code = params.get("code")
    if not code:
        return _render_login(request, "Codigo OAuth ausente.")
    data = {
        "code": code,
        "client_id": config.GOOGLE_CLIENT_ID,
        "client_secret": config.GOOGLE_CLIENT_SECRET,
        "redirect_uri": _oauth_redirect_uri(request, "google"),
        "grant_type": "authorization_code",
    }
    token_req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=urllib.parse.urlencode(data).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(token_req, timeout=15) as resp:
            token_data = json.loads(resp.read().decode())
    except Exception:
        return _render_login(request, "Falha ao obter token Google.")
    access_token = token_data.get("access_token")
    if not access_token:
        return _render_login(request, "Token Google invalido.")
    user_req = urllib.request.Request(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    try:
        with urllib.request.urlopen(user_req, timeout=15) as resp:
            user_data = json.loads(resp.read().decode())
    except Exception:
        return _render_login(request, "Falha ao obter perfil Google.")
    email = str(user_data.get("email") or "").strip()
    if not email or not _is_allowed_email(email):
        _log_access_event(request, "google", email or "unknown", False, "email_not_allowed")
        return _render_login(request, "Email nao autorizado.")
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    _save_oauth_session(
        request,
        "google",
        {
            "email": email,
            "name": user_data.get("name"),
            "picture": user_data.get("picture"),
        },
    )
    _log_access_event(request, "google", email, True, "login_ok")
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


@app.get("/oauth/discord/callback", response_class=HTMLResponse)
async def oauth_discord_callback(request: Request):
    config_error = _discord_oauth_config_error()
    if config_error:
        return _render_login(request, config_error)
    params = request.query_params
    if params.get("error"):
        return _render_login(request, "Login Discord cancelado.")
    if params.get("state") != request.session.get("oauth_state"):
        return _render_login(request, "Estado OAuth invalido.")
    code = params.get("code")
    if not code:
        return _render_login(request, "Codigo OAuth ausente.")
    redirect_uri = _oauth_redirect_uri(request, "discord")
    print(
        f"[OAuth Discord] Callback client_id={config.DISCORD_CLIENT_ID} "
        f"redirect_uri={redirect_uri} code_len={len(code)}"
    )
    data = {
        "client_id": config.DISCORD_CLIENT_ID,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
    }
    basic_auth = base64.b64encode(
        f"{config.DISCORD_CLIENT_ID}:{config.DISCORD_CLIENT_SECRET}".encode()
    ).decode()
    token_req = urllib.request.Request(
        "https://discord.com/api/oauth2/token",
        data=urllib.parse.urlencode(data).encode(),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {basic_auth}",
            "User-Agent": "TDW-Panel/1.0",
        },
    )
    try:
        with urllib.request.urlopen(token_req, timeout=15) as resp:
            token_data = json.loads(resp.read().decode())
            token_type = str(token_data.get("token_type") or "").lower()
            token_scope = token_data.get("scope")
            print(
                f"[OAuth Discord] Token ok type={token_type} scope={token_scope} "
                f"expires_in={token_data.get('expires_in')}"
            )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode() if exc.fp else ""
        print(f"[OAuth Discord] Token HTTP {exc.code}: {body}")
        return _render_login(
            request, f"Falha ao obter token Discord (HTTP {exc.code}). {body}"
        )
    except Exception as exc:
        print(f"[OAuth Discord] Token error: {exc}")
        return _render_login(request, "Falha ao obter token Discord.")
    access_token = token_data.get("access_token")
    if not access_token:
        print(f"[OAuth Discord] Token payload: {token_data}")
        return _render_login(request, "Token Discord invalido.")
    user_req = urllib.request.Request(
        "https://discord.com/api/v10/users/@me",
        headers={
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "TDW-Panel/1.0",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(user_req, timeout=15) as resp:
            user_data = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode() if exc.fp else ""
        print(f"[OAuth Discord] Profile HTTP {exc.code}: {body}")
        return _render_login(request, "Falha ao obter perfil Discord.")
    except Exception as exc:
        print(f"[OAuth Discord] Profile error: {exc}")
        return _render_login(request, "Falha ao obter perfil Discord.")
    user_id = str(user_data.get("id") or "")
    if not user_id or not _is_allowed_discord(user_id):
        _log_access_event(request, "discord", user_id or "unknown", False, "user_not_allowed")
        return _render_login(request, "Usuario Discord nao autorizado.")
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    _save_oauth_session(
        request,
        "discord",
        {
            "id": user_id,
            "name": user_data.get("username"),
            "email": user_data.get("email"),
            "avatar": user_data.get("avatar"),
        },
    )
    _log_access_event(request, "discord", user_id, True, "login_ok")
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
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
    return templates.TemplateResponse(
        "dashboard.html",
        template_context(request, guilds=guilds),
    )


@app.get("/access", response_class=HTMLResponse)
async def access_codes_view(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    _ensure_csrf_token(request)
    data = _load_access_store()
    codes = data["codes"]
    logs = list(reversed(data["logs"]))[:50]
    return templates.TemplateResponse(
        "access_codes.html",
        template_context(
            request,
            codes=codes,
            logs=logs,
            csrf_token=request.session.get("csrf_token"),
        ),
    )


@app.post("/access/add", response_class=HTMLResponse)
async def access_codes_add(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    label = str(form.get("label") or "").strip()
    code = str(form.get("code") or "").strip()
    if not code:
        code = secrets.token_urlsafe(12).replace("-", "").replace("_", "")
    data = _load_access_store()
    entry = {
        "hash": _hash_code(code),
        "label": label or "Acesso",
        "prefix": code[:2],
        "suffix": code[-2:],
        "active": True,
        "created_at": _utc_now(),
    }
    data["codes"].append(entry)
    _save_access_store(data)
    return templates.TemplateResponse(
        "access_codes.html",
        template_context(
            request,
            codes=data["codes"],
            logs=list(reversed(data["logs"]))[:50],
            csrf_token=request.session.get("csrf_token"),
            new_code=code,
        ),
    )


@app.post("/access/delete", response_class=HTMLResponse)
async def access_codes_delete(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    code_hash = str(form.get("code_hash") or "")
    data = _load_access_store()
    data["codes"] = [c for c in data["codes"] if c.get("hash") != code_hash]
    _save_access_store(data)
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@app.post("/access/toggle", response_class=HTMLResponse)
async def access_codes_toggle(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    code_hash = str(form.get("code_hash") or "")
    data = _load_access_store()
    for entry in data["codes"]:
        if entry.get("hash") == code_hash:
            entry["active"] = not bool(entry.get("active", True))
            break
    _save_access_store(data)
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@app.post("/access/logs/clear", response_class=HTMLResponse)
async def access_logs_clear(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    data = _load_access_store()
    data["logs"] = []
    _save_access_store(data)
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@app.get("/access/logs/export", response_class=HTMLResponse)
async def access_logs_export(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    data = _load_access_store()
    logs = data["logs"]
    csv_content = _export_access_logs_csv(logs)
    filename = "access_logs.csv"
    return HTMLResponse(
        csv_content,
        headers={
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@app.get("/guild/{guild_id}", response_class=HTMLResponse)
async def guild_config_view(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    _ensure_csrf_token(request)
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    saved = request.query_params.get("saved") == "1"
    config_obj = await get_guild_config(guild.id)
    (
        channels,
        categories,
        roles,
        emoji_catalog,
        emoji_reaction_catalog,
        insta_emoji_previews,
        commands,
    ) = _build_guild_context(guild, config_obj)
    return _render_guild_page(
        request,
        guild=guild,
        config_obj=config_obj,
        channels=channels,
        categories=categories,
        roles=roles,
        emoji_catalog=emoji_catalog,
        emoji_reaction_catalog=emoji_reaction_catalog,
        insta_emoji_previews=insta_emoji_previews,
        errors=[],
        form_data=None,
        saved=saved,
        commands=commands,
    )


@app.post("/guild/{guild_id}", response_class=HTMLResponse)
async def guild_config_update(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    key = get_client_key(request, "update")
    if not update_limiter.allow(key):
        return _render_guild_error(request, "Limite de atualizacao atingido.")
    guild, error_response = _get_guild_or_error(request, guild_id)
    if error_response:
        return error_response
    config_obj = await get_guild_config(guild.id)
    commands = list_commands()
    guild_emoji_ids = {int(emoji.id) for emoji in guild.emojis}
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")
    errors = []

    prefix = str(form.get("prefix") or "").strip() or config.DEFAULT_PREFIX
    language = str(form.get("language") or "").strip() or config.DEFAULT_LANGUAGE

    channel_fields = _parse_channel_fields(
        guild,
        form,
        [
            "log_channel_id",
            "command_channel_id",
            "welcome_channel_id",
            "insta_boys_channel_id",
            "insta_girls_channel_id",
            "member_topic_channel_id",
        ],
        errors,
    )
    role_fields = _parse_role_fields(
        guild,
        form,
        [
            "castigo_role_id",
            "muted_role_id",
        ],
        errors,
    )
    category_fields = _parse_category_fields(guild, form, ["log_category_id"], errors)
    int_fields = _parse_int_fields(
        form,
        [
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
            ("insta_reaction_min_interval_seconds", 0, 3600),
            ("insta_reaction_cache_max", 100, 10000),
            ("member_topic_cooldown_seconds", 0, 3600),
            ("anti_spam_message_limit", 2, 50),
            ("anti_spam_window_seconds", 2, 120),
            ("anti_spam_timeout_minutes", 0, 1440),
            ("min_account_age_days", 0, 3650),
            ("xp_message_points", 0, 1000),
            ("xp_message_batch_size", 1, 1000),
            ("xp_message_batch_points", 0, 1000),
            ("xp_message_cooldown_seconds", 0, 3600),
            ("xp_voice_points_per_hour", 0, 10000),
        ],
        errors,
    )
    float_fields = _parse_float_fields(
        form,
        [
            ("insta_reaction_delay_seconds", 0.0, 10.0),
        ],
        errors,
    )
    member_topic_digit_emoji_ids, err = parse_digit_emoji_map(
        form.get("member_topic_digit_emoji_ids")
    )
    if err:
        errors.append(f"member_topic_digit_emoji_ids: {err}")

    anti_spam_enabled = bool(form.get("anti_spam_enabled"))
    anti_spam_delete_messages = bool(form.get("anti_spam_delete_messages"))
    anti_spam_log = bool(form.get("anti_spam_log"))
    anti_crash_enabled = bool(form.get("anti_crash_enabled"))
    anti_crash_log = bool(form.get("anti_crash_log"))
    min_account_age_enabled = bool(form.get("min_account_age_enabled"))
    voice_chat_cleanup_enabled = bool(form.get("voice_chat_cleanup_enabled"))
    voice_chat_cleanup_time, err = parse_time_hhmm(
        form.get("voice_chat_cleanup_time"),
        config.DEFAULT_VOICE_CHAT_CLEANUP_TIME,
    )
    if err:
        errors.append(f"voice_chat_cleanup_time: {err}")
    xp_enabled = bool(form.get("xp_enabled"))
    command_role_ids = {}
    for cmd in commands:
        key = f"command_roles_{cmd['name']}"
        selected = parse_valid_role_ids(guild, form.getlist(key))
        if selected:
            command_role_ids[cmd["name"]] = selected

    admin_user_ids = parse_csv_ids(form.get("admin_user_ids"))
    admin_role_ids = parse_valid_role_ids(guild, form.getlist("admin_role_ids"))

    insta_reaction_emoji_ids = parse_emoji_ids(
        form.getlist("insta_reaction_emoji_ids"),
        guild_emoji_ids,
    )

    enabled_modules = parse_enabled_modules(form.getlist("enabled_modules"), ALLOWED_MODULES)

    welcome_message_text = str(form.get("welcome_message_text") or "").strip()
    welcome_message_prefix = str(form.get("welcome_message_prefix") or "").strip()
    member_topic_template = str(form.get("member_topic_template") or "").strip()
    voice_audit_strict = bool(form.get("voice_audit_strict"))
    voice_audit_allow_multi_disconnect = bool(form.get("voice_audit_allow_multi_disconnect"))
    member_topic_use_emoji = bool(form.get("member_topic_use_emoji"))

    form_data = {
        "prefix": prefix,
        "language": language,
        **channel_fields,
        **role_fields,
        **category_fields,
        **int_fields,
        **float_fields,
        "admin_user_ids": admin_user_ids,
        "admin_role_ids": admin_role_ids,
        "enabled_modules": enabled_modules,
        "welcome_message_text": welcome_message_text,
        "welcome_message_prefix": welcome_message_prefix,
        "voice_audit_strict": voice_audit_strict,
        "voice_audit_allow_multi_disconnect": voice_audit_allow_multi_disconnect,
        "insta_reaction_emoji_ids": insta_reaction_emoji_ids,
        "member_topic_template": member_topic_template,
        "member_topic_use_emoji": member_topic_use_emoji,
        "member_topic_digit_emoji_ids": member_topic_digit_emoji_ids,
        "anti_spam_enabled": anti_spam_enabled,
        "anti_spam_delete_messages": anti_spam_delete_messages,
        "anti_spam_log": anti_spam_log,
        "anti_crash_enabled": anti_crash_enabled,
        "anti_crash_log": anti_crash_log,
        "min_account_age_enabled": min_account_age_enabled,
        "voice_chat_cleanup_enabled": voice_chat_cleanup_enabled,
        "voice_chat_cleanup_time": voice_chat_cleanup_time,
        "xp_enabled": xp_enabled,
        "command_role_ids": command_role_ids,
    }

    if errors:
        (
            channels,
            categories,
            roles,
            emoji_catalog,
            emoji_reaction_catalog,
            insta_emoji_previews,
            _,
        ) = _build_guild_context(
            guild,
            config_obj,
            emoji_ids=insta_reaction_emoji_ids,
            commands=commands,
        )
        return _render_guild_page(
            request,
            guild=guild,
            config_obj=config_obj,
            channels=channels,
            categories=categories,
            roles=roles,
            emoji_catalog=emoji_catalog,
            emoji_reaction_catalog=emoji_reaction_catalog,
            insta_emoji_previews=insta_emoji_previews,
            errors=errors,
            form_data=form_data,
            saved=False,
            commands=commands,
        )

    updates = dict(form_data)
    await update_guild_config(guild.id, updates)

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
