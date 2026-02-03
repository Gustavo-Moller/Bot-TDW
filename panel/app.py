import os
import threading
import asyncio
import json
import secrets
import urllib.parse
import urllib.request
import urllib.error
import base64
import hashlib
import hmac
import time
from datetime import datetime, timezone

import discord
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles
from starlette.status import HTTP_303_SEE_OTHER

import config
from app.bot_instance import bot
from db.repositories import get_guild_config, update_guild_config
from db import billing
from panel.auth import RateLimiter, get_client_key, require_login
from panel.helpers import (
    ALLOWED_MODULES,
    MODULE_OPTIONS,
    build_emoji_catalog,
    list_commands,
    parse_category_id,
    parse_channel_id,
    parse_csv_ids,
    parse_digit_emoji_map,
    parse_enabled_modules,
    parse_limited_float,
    parse_limited_int,
    parse_role_id,
    parse_selected_commands,
    parse_valid_role_ids,
    parse_time_hhmm,
    template_context,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")
DATA_DIR = os.path.join(os.path.dirname(BASE_DIR), "data")
ACCESS_STORE_PATH = os.path.join(DATA_DIR, "panel_access.json")
STRIPE_API_BASE = "https://api.stripe.com"

app = FastAPI()

_cookie_https_only = config.PANEL_COOKIE_SECURE or (
    bool(config.PANEL_PUBLIC_URL) and config.PANEL_PUBLIC_URL.startswith("https://")
)
_csp_parts = [
    "default-src 'self'",
    "img-src 'self' data: https:",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "script-src 'self' 'unsafe-inline' https://js.stripe.com",
    "connect-src 'self' https://*.stripe.com https://*.stripe.network",
    "frame-src https://js.stripe.com https://*.stripe.com https://*.stripe.network",
]
_security_headers = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Content-Security-Policy": "; ".join(_csp_parts),
}


@app.middleware("http")
async def _security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    for key, value in _security_headers.items():
        response.headers.setdefault(key, value)
    if _cookie_https_only:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=15552000; includeSubDomains"
        )
    return response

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
oauth_limiter = RateLimiter(limit=20, window_seconds=300)
update_limiter = RateLimiter(limit=30, window_seconds=60)


def _rate_limit_login(request: Request, limiter: RateLimiter, reason: str):
    key = get_client_key(request, "login")
    if not limiter.allow(key):
        return _render_login(request, reason)
    return None


def _render_login(request: Request, error: str | None):
    access_required = _access_code_required()
    access_code = str(request.session.get("access_code") or "").strip()
    access_hash = str(request.session.get("access_code_hash") or "").strip()
    _ensure_csrf_token(request)
    return templates.TemplateResponse(
        "login.html",
        template_context(
            request,
            error=error,
            access_required=access_required,
            access_code_set=bool(access_code or access_hash),
            csrf_token=request.session.get("csrf_token"),
        ),
    )


def _build_public_base(request: Request) -> str:
    if config.PANEL_PUBLIC_URL:
        return config.PANEL_PUBLIC_URL
    return str(request.base_url).rstrip("/")


def _stripe_enabled() -> bool:
    if not config.STRIPE_SECRET_KEY:
        return False
    return bool(
        config.STRIPE_PRICE_MONTHLY
        or config.STRIPE_PRICE_QUARTERLY
        or config.STRIPE_PRICE_YEARLY
    )


def _access_code_required() -> bool:
    if _stripe_enabled():
        return False
    return bool(config.PANEL_ACCESS_CODES)


def _make_user_key(provider: str, user: dict) -> str:
    provider = (provider or "").strip().lower()
    if provider == "google":
        email = str(user.get("email") or "").strip().lower()
        return f"google:{email}" if email else ""
    if provider == "discord":
        user_id = str(user.get("id") or "").strip()
        return f"discord:{user_id}" if user_id else ""
    return ""


def _oauth_user_key(request: Request) -> str:
    provider = str(request.session.get("oauth_provider") or "")
    user = request.session.get("oauth_user") or {}
    return _make_user_key(provider, user)


def _oauth_user_label(request: Request) -> str:
    provider = str(request.session.get("oauth_provider") or "")
    user = request.session.get("oauth_user") or {}
    if provider == "google":
        return str(user.get("email") or "")
    if provider == "discord":
        return str(user.get("id") or "")
    return ""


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


def _normalize_list_text(value: str) -> list[str]:
    raw = [item.strip() for item in value.replace(",", "\n").splitlines()]
    return [item for item in raw if item]


def _get_portal_lists() -> dict:
    data = _load_access_store()
    lifetime = data.get("lifetime") or {}
    admins = data.get("admins") or {}
    return {
        "lifetime_emails": [str(x).lower() for x in lifetime.get("emails", []) if str(x).strip()],
        "lifetime_discord_ids": [str(x) for x in lifetime.get("discord_ids", []) if str(x).strip()],
        "admin_emails": [str(x).lower() for x in admins.get("emails", []) if str(x).strip()],
        "admin_discord_ids": [str(x) for x in admins.get("discord_ids", []) if str(x).strip()],
    }


def _is_lifetime_email(email: str) -> bool:
    if not email:
        return False
    lists = _get_portal_lists()
    return email.lower() in set(lists["lifetime_emails"])


def _is_lifetime_discord(user_id: str) -> bool:
    if not user_id:
        return False
    lists = _get_portal_lists()
    return user_id in set(lists["lifetime_discord_ids"])


def _is_portal_admin(request: Request) -> bool:
    user = request.session.get("oauth_user") or {}
    provider = str(request.session.get("oauth_provider") or "")
    lists = _get_portal_lists()
    if not lists["admin_emails"] and not lists["admin_discord_ids"]:
        return True
    if provider == "google":
        email = str(user.get("email") or "").lower()
        return bool(email and email in set(lists["admin_emails"]))
    if provider == "discord":
        user_id = str(user.get("id") or "")
        return bool(user_id and user_id in set(lists["admin_discord_ids"]))
    return False


def _is_lifetime_user(request: Request) -> bool:
    provider = str(request.session.get("oauth_provider") or "")
    user = request.session.get("oauth_user") or {}
    if provider == "google":
        return _is_lifetime_email(str(user.get("email") or ""))
    if provider == "discord":
        return _is_lifetime_discord(str(user.get("id") or ""))
    return False


def _is_access_code_valid(request: Request) -> bool:
    if not _access_code_required():
        return True
    if not config.PANEL_ACCESS_CODES and not _load_access_store()["codes"]:
        return True
    raw_code = str(request.session.get("access_code") or "").strip()
    stored_hash = str(request.session.get("access_code_hash") or "").strip()
    if not raw_code and not stored_hash:
        return False
    if raw_code and raw_code in set(config.PANEL_ACCESS_CODES):
        return True
    if raw_code and _is_code_in_store(raw_code):
        return True
    if stored_hash:
        config_hashes = {_hash_code(code) for code in config.PANEL_ACCESS_CODES}
        if stored_hash in config_hashes:
            return True
        data = _load_access_store()
        return any(
            entry.get("hash") == stored_hash and entry.get("active", True)
            for entry in data["codes"]
        )
    return False


def _ensure_access_code(request: Request):
    if _is_access_code_valid(request):
        return None
    return _render_login(request, "Codigo de acesso invalido.")


def _save_oauth_session(request: Request, provider: str, user: dict) -> None:
    request.session["auth"] = True
    request.session["oauth_provider"] = provider
    request.session["oauth_user"] = user
    request.session["billing_user_key"] = _make_user_key(provider, user)
    request.session.pop("oauth_state", None)
    if provider != "discord":
        request.session.pop("discord_admin_guilds", None)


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
            errors=errors,
            form_data=form_data,
            saved=saved,
            modules=MODULE_OPTIONS,
            commands=commands,
            csrf_token=request.session.get("csrf_token"),
        ),
    )


def _ensure_subscription(request: Request):
    if not _stripe_enabled():
        return None
    if _is_portal_admin(request):
        return None
    provider = str(request.session.get("oauth_provider") or "")
    user = request.session.get("oauth_user") or {}
    if provider == "google" and _is_lifetime_email(str(user.get("email") or "")):
        return None
    if provider == "discord" and _is_lifetime_discord(str(user.get("id") or "")):
        return None
    user_key = _oauth_user_key(request)
    if not user_key:
        return _render_login(request, "Sessao expirada. Faca login novamente.")
    if billing.has_active_subscription(user_key):
        return None
    return RedirectResponse("/billing", status_code=HTTP_303_SEE_OTHER)


def _ensure_billing_user(request: Request):
    if not _stripe_enabled():
        return
    provider = str(request.session.get("oauth_provider") or "")
    user = request.session.get("oauth_user") or {}
    user_key = _make_user_key(provider, user)
    if not user_key:
        return
    user_id = user.get("id") if provider == "discord" else user.get("email")
    billing.upsert_subscription(
        user_key=user_key,
        provider=provider or "unknown",
        user_id=str(user_id or user_key),
        email=user.get("email"),
        customer_id=None,
        subscription_id=None,
        status=None,
        current_period_end=None,
    )


def _post_login_redirect(request: Request):
    _ensure_billing_user(request)
    if _stripe_enabled():
        user_key = _oauth_user_key(request)
        if not billing.has_active_subscription(user_key):
            return RedirectResponse("/billing", status_code=HTTP_303_SEE_OTHER)
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


def _stripe_headers():
    return {
        "Authorization": f"Bearer {config.STRIPE_SECRET_KEY}",
        "Content-Type": "application/x-www-form-urlencoded",
    }


def _stripe_request_sync(method: str, path: str, data: dict | None = None):
    payload = None
    if data is not None:
        payload = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(
        f"{STRIPE_API_BASE}{path}",
        data=payload,
        method=method.upper(),
        headers=_stripe_headers(),
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode()), None
    except urllib.error.HTTPError as exc:
        body = exc.read().decode() if exc.fp else ""
        return None, f"{exc.code} {body}"
    except Exception as exc:
        return None, str(exc)


async def _stripe_request(method: str, path: str, data: dict | None = None):
    return await asyncio.to_thread(_stripe_request_sync, method, path, data)


def _stripe_verify_signature(payload: bytes, sig_header: str, secret: str, tolerance: int = 300) -> bool:
    if not sig_header or not secret:
        return False
    items = {}
    for part in sig_header.split(","):
        if "=" in part:
            key, value = part.split("=", 1)
            items.setdefault(key.strip(), []).append(value.strip())
    try:
        timestamp = int(items.get("t", [0])[0])
    except ValueError:
        return False
    if abs(int(time.time()) - timestamp) > tolerance:
        return False
    signed_payload = f"{timestamp}.".encode() + payload
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    for signature in items.get("v1", []):
        if hmac.compare_digest(signature, expected):
            return True
    return False


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _safe_text(raw, max_len: int, default: str = "") -> str:
    if raw is None:
        return default
    text = str(raw).strip()
    if not text:
        return default
    if len(text) > max_len:
        return text[:max_len].rstrip()
    return text


def _load_access_store():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except OSError:
        pass
    if not os.path.exists(ACCESS_STORE_PATH):
        return {"codes": [], "logs": [], "lifetime": {"emails": [], "discord_ids": []}, "admins": {"emails": [], "discord_ids": []}}
    try:
        with open(ACCESS_STORE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"codes": [], "logs": [], "lifetime": {"emails": [], "discord_ids": []}, "admins": {"emails": [], "discord_ids": []}}
    if not isinstance(data, dict):
        return {"codes": [], "logs": [], "lifetime": {"emails": [], "discord_ids": []}, "admins": {"emails": [], "discord_ids": []}}
    data.setdefault("codes", [])
    data.setdefault("logs", [])
    data.setdefault("lifetime", {"emails": [], "discord_ids": []})
    data.setdefault("admins", {"emails": [], "discord_ids": []})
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
    provider = str(request.session.get("oauth_provider") or "")
    if provider == "discord":
        allowed = request.session.get("discord_admin_guilds")
        if isinstance(allowed, list) and allowed:
            try:
                allowed_ids = {int(x) for x in allowed}
            except (TypeError, ValueError):
                allowed_ids = set()
            if allowed_ids and int(guild_id) not in allowed_ids:
                return None, _render_guild_error(request, "Sem permissao neste servidor.")
    return guild, None


def _ensure_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def _build_rules_embed() -> discord.Embed:
    description = (
        "Seja bem vindo à NECTAR.\n"
        "Somos a maior comunidade independente brasileira.\n"
        "Para manter uma relação saudável, siga as regras.\n\n"
        "Regras de comportamento:\n"
        "`01` Respeite os Termos de Serviço do Discord;\n"
        "`02` Respeite as Diretrizes da Comunidade;\n"
        "`03` Respeite todos os membros do servidor;\n"
        "`04` Não pratique nenhum tipo de divulgação;\n"
        "`05` Não compartilhe qualquer conteúdo adulto;\n"
        "`06` Use o bom senso ao interpretar as regras;\n"
        "`07` Não organize, promova ou participe de qualquer tipo de comportamento ilegal.\n\n"
        "Regras para canais de texto:\n"
        "`08` Não envie nenhum tipo de spam;\n"
        "`09` Evite marcar os admins e moderadores;\n"
        "`10` Qualquer discriminação resultará em ban;\n"
        "`11` Não pratique nenhum tipo de comércio.\n\n"
        "Regras para canais de voz:\n"
        "`12` Utilize-os para conversar e fazer amizades;\n"
        "`13` Não compartilhe conteúdo adulto em live;\n"
        "`14` Evite qualquer poluição sonora;\n"
        "`15` Não utilize modificadores de voz;\n"
        "`16` Não incentive ou participe de brigas;\n"
        "`17` Proibido qualquer tipo de uso de drogas ou bebidas alcoólicas."
    )
    embed = discord.Embed(
        title="Regras",
        description=description,
        color=discord.Color.yellow(),
    )
    return embed


def _build_booster_embed() -> discord.Embed:
    description = (
        "Seja Booster\n"
        "Vantagens:\n"
        "`01` Cargo destacado no servidor: <@&1413153520869314662>;\n"
        "`02` Enviar imagens no #chat-geral;\n"
        "`03` Permissao de entrar nas call's da categoria: Family;\n"
        "`04` Cargo adicional de <@&1467562591764353127> e com o banner tambem!"
    )
    embed = discord.Embed(
        title="Seja Booster",
        description=description,
        color=discord.Color.gold(),
    )
    return embed

async def _send_rules_embed(guild: discord.Guild, channel_id: int) -> str | None:
    if not channel_id:
        return "Canal de regras não definido."
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return "Canal de regras inválido."
    embed = _build_rules_embed()
    image_path = getattr(config, "RULES_IMAGE_PATH", "")

    async def _send():
        if image_path and os.path.exists(image_path):
            filename = os.path.basename(image_path)
            embed.set_image(url=f"attachment://{filename}")
            await channel.send(embed=embed, file=discord.File(image_path, filename=filename))
        else:
            await channel.send(embed=embed)

    try:
        _, loop_err = await _run_in_bot_loop(_send())
        if loop_err:
            return loop_err
    except discord.Forbidden:
        return "Sem permissão para enviar mensagens no canal de regras."
    except discord.HTTPException as exc:
        return f"Falha ao enviar regras: {exc}"
    except Exception as exc:
        return f"Falha ao enviar regras: {exc}"
    return None

def _build_influencer_embed() -> discord.Embed:
    description = (
        "Seja Influencer\n"
        "Requisitos:\n"
        "`01` Possuir mais de 1000 seguidores;\n"
        "`02` Divulgar o servidor (bio, stories, conteudos);\n"
        "`03` Comparecer no servidor frequentemente;\n"
        "`04` Postagens semanais na categoria social do servidor;\n"
        "`05` Link do servidor na bio por tempo indeterminado;\n"
        "`06` Tres stories divulgando o servidor por mes.\n"

        "Beneficios:\n"
        "`01` Tag <@&1466908375274098719> destacada na lateral;\n"
        "`02` Influenciador destaque ganha vip <@&1419799440700604517>;\n"
        "`03` Divulgacao fixa no #influencers;\n"
        "`04` Permissao de imagens no chat geral;\n"
        "`05` Permissao para divulgar suas redes sociais.\n"
        "`06` Permissao de entrar nas call's de categoria: Family.\n"
        "`07` Cargos de <@&1419379665474162719> e <@&1467571915634774016> fixos."
    )
    embed = discord.Embed(
        title="Seja Influencer",
        description=description,
        color=discord.Color.orange(),
    )
    return embed

def _build_notifications_embed() -> discord.Embed:
    description = (
        "NCT - Notificacoes\n"
        "Quer ficar por dentro das nossas novidades?\n"
        "Evite mencoes excessivas e fique ligado!\n\n"
        "Como ser notificado?\n"
        "Clique no botao abaixo e fique esperto para novas marcacoes."
    )
    embed = discord.Embed(
        title="NCT - Notificacoes",
        description=description,
        color=discord.Color.yellow(),
    )
    return embed


def _get_bot_loop() -> asyncio.AbstractEventLoop | None:
    try:
        loop = bot.loop
    except AttributeError:
        return None
    if loop is None:
        return None
    try:
        closed = loop.is_closed()
    except AttributeError:
        return None
    if closed:
        return None
    return loop


async def _run_in_bot_loop(coro):
    loop = _get_bot_loop()
    if loop is None or not bot.is_ready():
        coro.close()
        return None, "Bot ainda nao esta pronto para enviar mensagens."
    try:
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return await asyncio.wrap_future(future), None
    except RuntimeError:
        coro.close()
        return None, "Bot ainda nao esta pronto para enviar mensagens."

async def _send_booster_embed(guild: discord.Guild, channel_id: int) -> str | None:
    if not channel_id:
        return "Canal de booster nao definido."
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return "Canal de booster invalido."
    embed = _build_booster_embed()
    image_path = getattr(config, "BOOSTER_IMAGE_PATH", "")

    async def _send():
        if image_path and os.path.exists(image_path):
            filename = os.path.basename(image_path)
            embed.set_image(url=f"attachment://{filename}")
            await channel.send(embed=embed, file=discord.File(image_path, filename=filename))
        else:
            await channel.send(embed=embed)

    try:
        _, loop_err = await _run_in_bot_loop(_send())
        if loop_err:
            return loop_err
    except discord.Forbidden:
        return "Sem permissao para enviar mensagens no canal de booster."
    except discord.HTTPException as exc:
        return f"Falha ao enviar booster: {exc}"
    except Exception as exc:
        return f"Falha ao enviar booster: {exc}"
    return None

async def _send_influencer_embed(guild: discord.Guild, channel_id: int) -> str | None:
    if not channel_id:
        return "Canal de influencer nao definido."
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return "Canal de influencer invalido."
    embed = _build_influencer_embed()
    image_path = getattr(config, "INFLUENCER_IMAGE_PATH", "")

    async def _send():
        if image_path and os.path.exists(image_path):
            filename = os.path.basename(image_path)
            embed.set_image(url=f"attachment://{filename}")
            await channel.send(embed=embed, file=discord.File(image_path, filename=filename))
        else:
            await channel.send(embed=embed)

    try:
        _, loop_err = await _run_in_bot_loop(_send())
        if loop_err:
            return loop_err
    except discord.Forbidden:
        return "Sem permissao para enviar mensagens no canal de influencer."
    except discord.HTTPException as exc:
        return f"Falha ao enviar influencer: {exc}"
    except Exception as exc:
        return f"Falha ao enviar influencer: {exc}"
    return None

async def _send_notifications_embed(guild: discord.Guild, channel_id: int) -> str | None:
    if not channel_id:
        return "Canal de notificacoes nao definido."
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return "Canal de notificacoes invalido."
    from app.events.messages import NotificationsRoleView

    embed = _build_notifications_embed()
    image_path = getattr(config, "NOTIFICATIONS_IMAGE_PATH", "")
    view = NotificationsRoleView()

    async def _send():
        if image_path and os.path.exists(image_path):
            filename = os.path.basename(image_path)
            embed.set_image(url=f"attachment://{filename}")
            await channel.send(
                embed=embed,
                file=discord.File(image_path, filename=filename),
                view=view,
            )
        else:
            await channel.send(embed=embed, view=view)

    try:
        _, loop_err = await _run_in_bot_loop(_send())
        if loop_err:
            return loop_err
    except discord.Forbidden:
        return "Sem permissao para enviar mensagens no canal de notificacoes."
    except discord.HTTPException as exc:
        return f"Falha ao enviar notificacoes: {exc}"
    except Exception as exc:
        return f"Falha ao enviar notificacoes: {exc}"
    return None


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
    limited = _rate_limit_login(request, login_limiter, "Muitas tentativas. Aguarde alguns minutos.")
    if limited:
        return limited
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    access_code = _safe_text(form.get("access_code"), 64, "")
    if not access_code:
        return _render_login(request, "Informe o codigo de acesso.")
    request.session["access_code"] = access_code
    if not _is_access_code_valid(request):
        request.session.pop("access_code", None)
        request.session.pop("access_code_hash", None)
        _log_access_event(request, "access_code", "n/a", False, "invalid_code")
        return _render_login(request, "Codigo de acesso invalido.")
    request.session["access_code_hash"] = _hash_code(access_code)
    request.session.pop("access_code", None)
    _log_access_event(request, "access_code", "n/a", True, "code_ok")
    return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)


@app.get("/login/google", response_class=HTMLResponse)
async def login_google(request: Request):
    limited = _rate_limit_login(request, oauth_limiter, "Muitas tentativas. Aguarde alguns minutos.")
    if limited:
        return limited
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
    limited = _rate_limit_login(request, oauth_limiter, "Muitas tentativas. Aguarde alguns minutos.")
    if limited:
        return limited
    config_error = _discord_oauth_config_error()
    if config_error:
        return _render_login(request, config_error)
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    redirect_uri = _oauth_redirect_uri(request, "discord")
    print("[OAuth Discord] Login start")
    state = secrets.token_urlsafe(16)
    request.session["oauth_state"] = state
    params = {
        "client_id": config.DISCORD_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "identify email guilds",
        "state": state,
        "prompt": "consent",
    }
    url = "https://discord.com/oauth2/authorize?" + urllib.parse.urlencode(params)
    return RedirectResponse(url, status_code=HTTP_303_SEE_OTHER)


@app.get("/oauth/google/callback", response_class=HTMLResponse)
async def oauth_google_callback(request: Request):
    limited = _rate_limit_login(request, oauth_limiter, "Muitas tentativas. Aguarde alguns minutos.")
    if limited:
        return limited
    params = request.query_params
    if params.get("error"):
        return _render_login(request, "Login Google cancelado.")
    if params.get("state") != request.session.get("oauth_state"):
        request.session.pop("oauth_state", None)
        return _render_login(request, "Estado OAuth invalido.")
    code = params.get("code")
    if not code:
        return _render_login(request, "Codigo OAuth ausente.")
    request.session.pop("oauth_state", None)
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
    reason = "lifetime_access" if _is_lifetime_email(email) else "login_ok"
    _log_access_event(request, "google", email, True, reason)
    return _post_login_redirect(request)


@app.get("/oauth/discord/callback", response_class=HTMLResponse)
async def oauth_discord_callback(request: Request):
    limited = _rate_limit_login(request, oauth_limiter, "Muitas tentativas. Aguarde alguns minutos.")
    if limited:
        return limited
    config_error = _discord_oauth_config_error()
    if config_error:
        return _render_login(request, config_error)
    params = request.query_params
    if params.get("error"):
        return _render_login(request, "Login Discord cancelado.")
    if params.get("state") != request.session.get("oauth_state"):
        request.session.pop("oauth_state", None)
        return _render_login(request, "Estado OAuth invalido.")
    code = params.get("code")
    if not code:
        return _render_login(request, "Codigo OAuth ausente.")
    request.session.pop("oauth_state", None)
    redirect_uri = _oauth_redirect_uri(request, "discord")
    print("[OAuth Discord] Callback start")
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
        print(f"[OAuth Discord] Token HTTP {exc.code}")
        return _render_login(
            request, f"Falha ao obter token Discord (HTTP {exc.code})."
        )
    except Exception as exc:
        print("[OAuth Discord] Token error")
        return _render_login(request, "Falha ao obter token Discord.")
    access_token = token_data.get("access_token")
    if not access_token:
        return _render_login(request, "Token Discord invalido.")
    guilds_req = urllib.request.Request(
        "https://discord.com/api/v10/users/@me/guilds",
        headers={
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "TDW-Panel/1.0",
            "Accept": "application/json",
        },
    )
    guild_admin_ids: list[int] = []
    try:
        with urllib.request.urlopen(guilds_req, timeout=15) as resp:
            guilds_data = json.loads(resp.read().decode())
            for entry in guilds_data or []:
                try:
                    gid = int(entry.get("id"))
                except (TypeError, ValueError):
                    continue
                if entry.get("owner"):
                    guild_admin_ids.append(gid)
                    continue
                try:
                    perms = int(entry.get("permissions", 0))
                except (TypeError, ValueError):
                    perms = 0
                if perms & (0x8 | 0x20):
                    guild_admin_ids.append(gid)
    except Exception:
        return _render_login(request, "Falha ao validar permissoes do Discord.")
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
    request.session["discord_admin_guilds"] = guild_admin_ids
    reason = "lifetime_access" if _is_lifetime_discord(user_id) else "login_ok"
    _log_access_event(request, "discord", user_id, True, reason)
    return _post_login_redirect(request)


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
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
    provider = str(request.session.get("oauth_provider") or "")
    if provider == "discord":
        allowed = request.session.get("discord_admin_guilds")
        if isinstance(allowed, list) and allowed:
            try:
                allowed_ids = {int(x) for x in allowed}
            except (TypeError, ValueError):
                allowed_ids = set()
            if allowed_ids:
                guilds = [g for g in guilds if g.id in allowed_ids]
    return templates.TemplateResponse(
        "dashboard.html",
        template_context(
            request,
            guilds=guilds,
            lifetime=_is_lifetime_user(request),
            can_manage_billing=_is_portal_admin(request),
        ),
    )


@app.get("/billing", response_class=HTMLResponse)
async def billing_view(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    if _is_lifetime_user(request) and not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    if not _stripe_enabled():
        return _render_login(request, "Assinaturas Stripe nao configuradas.")
    _ensure_billing_user(request)
    user_key = _oauth_user_key(request)
    subscription = billing.get_subscription(user_key) if user_key else None
    active = billing.has_active_subscription(user_key) if user_key else False
    lifetime = _is_lifetime_user(request)
    subscription_end = None
    if subscription and subscription.get("current_period_end"):
        try:
            dt = datetime.fromtimestamp(int(subscription["current_period_end"]), tz=timezone.utc)
            subscription_end = dt.strftime("%d/%m/%Y")
        except (ValueError, TypeError):
            subscription_end = None
    _ensure_csrf_token(request)
    return templates.TemplateResponse(
        "billing.html",
        template_context(
            request,
            subscription=subscription,
            active=active,
            lifetime=lifetime,
            subscription_end=subscription_end,
            csrf_token=request.session.get("csrf_token"),
            price_monthly=config.STRIPE_PRICE_MONTHLY,
            price_quarterly=config.STRIPE_PRICE_QUARTERLY,
            price_yearly=config.STRIPE_PRICE_YEARLY,
            stripe_publishable_key=config.STRIPE_PUBLISHABLE_KEY,
        ),
    )


@app.post("/billing/checkout", response_class=HTMLResponse)
async def billing_checkout(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    if _is_lifetime_user(request) and not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    if not _stripe_enabled():
        return _render_login(request, "Assinaturas Stripe nao configuradas.")
    user_key = _oauth_user_key(request)
    if not user_key:
        return _render_login(request, "Sessao expirada. Faca login novamente.")
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    plan = str(form.get("plan") or "").strip().lower()
    price_map = {
        "monthly": config.STRIPE_PRICE_MONTHLY,
        "quarterly": config.STRIPE_PRICE_QUARTERLY,
        "yearly": config.STRIPE_PRICE_YEARLY,
    }
    price_id = price_map.get(plan)
    if not price_id:
        return _render_login(request, "Plano invalido.")
    if billing.has_active_subscription(user_key):
        return RedirectResponse("/billing", status_code=HTTP_303_SEE_OTHER)
    user = request.session.get("oauth_user") or {}
    email = str(user.get("email") or "").strip()
    public_base = _build_public_base(request)
    data = {
        "mode": "subscription",
        "ui_mode": "embedded",
        "line_items[0][price]": price_id,
        "line_items[0][quantity]": 1,
        "return_url": f"{public_base}/billing/success?session_id={{CHECKOUT_SESSION_ID}}",
        "client_reference_id": user_key,
        "metadata[user_key]": user_key,
        "metadata[provider]": request.session.get("oauth_provider") or "",
    }
    if email:
        data["customer_email"] = email
    subscription = billing.get_subscription(user_key)
    if subscription and subscription.get("customer_id"):
        data["customer"] = subscription["customer_id"]
    session_data, err = await _stripe_request("POST", "/v1/checkout/sessions", data)
    if err or not session_data:
        return JSONResponse(
            {"ok": False, "error": f"Falha ao criar checkout Stripe: {err or 'erro desconhecido'}."},
            status_code=400,
        )
    client_secret = session_data.get("client_secret")
    if not client_secret:
        return JSONResponse({"ok": False, "error": "Stripe nao retornou client_secret."}, status_code=400)
    return JSONResponse({"ok": True, "client_secret": client_secret})


@app.get("/billing/success", response_class=HTMLResponse)
async def billing_success(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    if not _stripe_enabled():
        return _render_login(request, "Assinaturas Stripe nao configuradas.")
    session_id = str(request.query_params.get("session_id") or "").strip()
    if session_id:
        session_data, err = await _stripe_request("GET", f"/v1/checkout/sessions/{session_id}")
        if session_data and not err:
            subscription_id = session_data.get("subscription")
            customer_id = session_data.get("customer")
            user_key = session_data.get("client_reference_id") or _oauth_user_key(request)
            if customer_id and user_key:
                billing.update_customer_for_user(user_key, customer_id)
            if subscription_id and user_key:
                sub_data, sub_err = await _stripe_request("GET", f"/v1/subscriptions/{subscription_id}")
                status = sub_data.get("status") if sub_data and not sub_err else None
                period_end = (
                    int(sub_data.get("current_period_end"))
                    if sub_data and sub_data.get("current_period_end")
                    else None
                )
                existing = billing.get_subscription(user_key)
                billing.upsert_subscription(
                    user_key=user_key,
                    provider=existing["provider"] if existing else (request.session.get("oauth_provider") or "unknown"),
                    user_id=existing["user_id"] if existing else (user_key or "unknown"),
                    email=existing["email"] if existing else None,
                    customer_id=customer_id,
                    subscription_id=subscription_id,
                    status=status,
                    current_period_end=period_end,
                )
    return templates.TemplateResponse(
        "billing_success.html",
        template_context(request),
    )


@app.get("/billing/cancel", response_class=HTMLResponse)
async def billing_cancel(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    return templates.TemplateResponse(
        "billing_cancel.html",
        template_context(request),
    )


@app.get("/billing/portal", response_class=HTMLResponse)
async def billing_portal(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    if not _stripe_enabled():
        return _render_login(request, "Assinaturas Stripe nao configuradas.")
    user_key = _oauth_user_key(request)
    subscription = billing.get_subscription(user_key)
    customer_id = subscription.get("customer_id") if subscription else None
    if not customer_id:
        return RedirectResponse("/billing", status_code=HTTP_303_SEE_OTHER)
    portal_data, err = await _stripe_request(
        "POST",
        "/v1/billing_portal/sessions",
        {
            "customer": customer_id,
            "return_url": f"{_build_public_base(request)}/billing",
        },
    )
    if err or not portal_data:
        return _render_login(request, "Falha ao abrir portal Stripe.")
    return RedirectResponse(portal_data.get("url"), status_code=HTTP_303_SEE_OTHER)


@app.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    if not _stripe_verify_signature(payload, sig_header, config.STRIPE_WEBHOOK_SECRET):
        return PlainTextResponse("invalid signature", status_code=400)
    try:
        event = json.loads(payload.decode())
    except json.JSONDecodeError:
        return PlainTextResponse("invalid payload", status_code=400)
    event_type = event.get("type")
    data_obj = (event.get("data") or {}).get("object") or {}
    if event_type == "checkout.session.completed":
        user_key = data_obj.get("client_reference_id") or (data_obj.get("metadata") or {}).get("user_key")
        subscription_id = data_obj.get("subscription")
        customer_id = data_obj.get("customer")
        email = (data_obj.get("customer_details") or {}).get("email")
        if user_key and customer_id:
            billing.update_customer_for_user(user_key, customer_id)
        if user_key and subscription_id:
            sub_data, sub_err = await _stripe_request("GET", f"/v1/subscriptions/{subscription_id}")
            status = sub_data.get("status") if sub_data and not sub_err else None
            period_end = (
                int(sub_data.get("current_period_end"))
                if sub_data and sub_data.get("current_period_end")
                else None
            )
            existing = billing.get_subscription(user_key)
            billing.upsert_subscription(
                user_key=user_key,
                provider=existing["provider"] if existing else (data_obj.get("metadata") or {}).get("provider") or "unknown",
                user_id=existing["user_id"] if existing else user_key,
                email=existing["email"] if existing else email,
                customer_id=customer_id,
                subscription_id=subscription_id,
                status=status,
                current_period_end=period_end,
            )
    elif event_type in {"customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"}:
        subscription_id = data_obj.get("id")
        status = data_obj.get("status")
        period_end = data_obj.get("current_period_end")
        if subscription_id:
            billing.update_subscription_by_id(subscription_id, status, int(period_end) if period_end else None)
    return PlainTextResponse("ok", status_code=200)


@app.get("/access", response_class=HTMLResponse)
async def access_codes_view(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    _ensure_csrf_token(request)
    data = _load_access_store()
    codes = data["codes"]
    logs = list(reversed(data["logs"]))[:50]
    lists = _get_portal_lists()
    return templates.TemplateResponse(
        "access_codes.html",
        template_context(
            request,
            codes=codes,
            logs=logs,
            lifetime_emails=lists["lifetime_emails"],
            lifetime_discord_ids=lists["lifetime_discord_ids"],
            admin_emails=lists["admin_emails"],
            admin_discord_ids=lists["admin_discord_ids"],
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
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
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
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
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
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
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
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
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
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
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


@app.post("/access/lifetime/save", response_class=HTMLResponse)
async def access_lifetime_save(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    emails = _normalize_list_text(str(form.get("lifetime_emails") or "")).copy()
    discord_ids = _normalize_list_text(str(form.get("lifetime_discord_ids") or "")).copy()
    data = _load_access_store()
    data["lifetime"] = {
        "emails": [e.lower() for e in emails],
        "discord_ids": discord_ids,
    }
    _save_access_store(data)
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@app.post("/access/admins/save", response_class=HTMLResponse)
async def access_admins_save(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    emails = _normalize_list_text(str(form.get("admin_emails") or "")).copy()
    discord_ids = _normalize_list_text(str(form.get("admin_discord_ids") or "")).copy()
    data = _load_access_store()
    data["admins"] = {
        "emails": [e.lower() for e in emails],
        "discord_ids": discord_ids,
    }
    _save_access_store(data)
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@app.get("/guild/{guild_id}", response_class=HTMLResponse)
async def guild_config_view(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    access_check = _ensure_access_code(request)
    if access_check:
        return access_check
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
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
    subscription_check = _ensure_subscription(request)
    if subscription_check:
        return subscription_check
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
    wants_json = str(request.headers.get("x-requested-with") or "").lower() == "fetch"
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        if wants_json:
            return JSONResponse(
                {"ok": False, "error": "Sessao expirada. Recarregue a pagina."},
                status_code=400,
            )
        return _render_guild_error(request, "Sessao expirada. Recarregue a pagina.")
    errors = []

    prefix = _safe_text(form.get("prefix"), 32, config.DEFAULT_PREFIX)
    language = _safe_text(form.get("language"), 16, config.DEFAULT_LANGUAGE)

    channel_fields = _parse_channel_fields(
        guild,
        form,
        [
            "log_channel_id",
            "command_channel_id",
            "welcome_channel_id",
            "rules_channel_id",
            "booster_channel_id",
            "influencer_channel_id",
            "notifications_channel_id",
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
    anti_role_delete_log_channel_id = _parse_channel_field(
        guild,
        form,
        "anti_role_delete_log_channel_id",
        errors,
    )
    anti_kick_log_channel_id = _parse_channel_field(
        guild,
        form,
        "anti_kick_log_channel_id",
        errors,
    )
    anti_ban_log_channel_id = _parse_channel_field(
        guild,
        form,
        "anti_ban_log_channel_id",
        errors,
    )
    anti_channel_delete_log_channel_id = _parse_channel_field(
        guild,
        form,
        "anti_channel_delete_log_channel_id",
        errors,
    )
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
            ("member_topic_cooldown_seconds", 0, 3600),
            ("anti_spam_message_limit", 2, 50),
            ("anti_spam_window_seconds", 2, 120),
            ("anti_spam_timeout_minutes", 0, 1440),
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
        ],
        errors,
    )
    float_fields = _parse_float_fields(form, [], errors)
    member_topic_digit_emoji_ids = {}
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

    if not has_digit_select_fields:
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
    anti_role_delete_enabled = bool(form.get("anti_role_delete_enabled"))
    anti_kick_enabled = bool(form.get("anti_kick_enabled"))
    anti_ban_enabled = bool(form.get("anti_ban_enabled"))
    anti_channel_delete_enabled = bool(form.get("anti_channel_delete_enabled"))
    anti_role_delete_action = str(form.get("anti_role_delete_action") or "").strip().lower()
    if anti_role_delete_action not in {"none", "remove_roles", "kick", "ban", "timeout"}:
        anti_role_delete_action = "remove_roles"
    anti_kick_action = str(form.get("anti_kick_action") or "").strip().lower()
    if anti_kick_action not in {"none", "remove_roles", "kick", "ban", "timeout"}:
        anti_kick_action = "remove_roles"
    anti_ban_action = str(form.get("anti_ban_action") or "").strip().lower()
    if anti_ban_action not in {"none", "remove_roles", "kick", "ban", "timeout"}:
        anti_ban_action = "remove_roles"
    anti_channel_delete_action = str(form.get("anti_channel_delete_action") or "").strip().lower()
    if anti_channel_delete_action not in {"none", "remove_roles", "kick", "ban", "timeout"}:
        anti_channel_delete_action = "remove_roles"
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
    slash_enabled_commands = parse_selected_commands(
        form.getlist("slash_enabled_commands"),
        commands,
    )

    admin_user_ids = parse_csv_ids(form.get("admin_user_ids"))
    admin_role_ids = parse_valid_role_ids(guild, form.getlist("admin_role_ids"))

    enabled_modules = parse_enabled_modules(form.getlist("enabled_modules"), ALLOWED_MODULES)

    welcome_message_text = _safe_text(form.get("welcome_message_text"), 800, "")
    welcome_message_prefix = _safe_text(form.get("welcome_message_prefix"), 64, "")
    member_topic_template = _safe_text(form.get("member_topic_template"), 200, "")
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
        "anti_role_delete_log_channel_id": anti_role_delete_log_channel_id,
        "anti_kick_log_channel_id": anti_kick_log_channel_id,
        "anti_ban_log_channel_id": anti_ban_log_channel_id,
        "anti_channel_delete_log_channel_id": anti_channel_delete_log_channel_id,
        "admin_user_ids": admin_user_ids,
        "admin_role_ids": admin_role_ids,
        "enabled_modules": enabled_modules,
        "welcome_message_text": welcome_message_text,
        "welcome_message_prefix": welcome_message_prefix,
        "voice_audit_strict": voice_audit_strict,
        "voice_audit_allow_multi_disconnect": voice_audit_allow_multi_disconnect,
        "member_topic_template": member_topic_template,
        "member_topic_use_emoji": member_topic_use_emoji,
        "member_topic_digit_emoji_ids": member_topic_digit_emoji_ids,
        "anti_spam_enabled": anti_spam_enabled,
        "anti_spam_delete_messages": anti_spam_delete_messages,
        "anti_spam_log": anti_spam_log,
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
    }

    if errors:
        if wants_json:
            return JSONResponse({"ok": False, "errors": errors}, status_code=400)
        (
            channels,
            categories,
            roles,
            emoji_catalog,
            _,
        ) = _build_guild_context(
            guild,
            config_obj,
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
            errors=errors,
            form_data=form_data,
            saved=False,
            commands=commands,
        )

    updates = dict(form_data)
    await update_guild_config(guild.id, updates)

    if form.get("send_rules"):
        rules_channel_id = int(form_data.get("rules_channel_id") or 0)
        err = await _send_rules_embed(guild, rules_channel_id)
        if err:
            if wants_json:
                return JSONResponse({"ok": False, "error": err}, status_code=400)
            return _render_guild_error(request, err)

    if form.get("send_booster"):
        booster_channel_id = int(form_data.get("booster_channel_id") or 0)
        err = await _send_booster_embed(guild, booster_channel_id)
        if err:
            if wants_json:
                return JSONResponse({"ok": False, "error": err}, status_code=400)
            return _render_guild_error(request, err)

    if form.get("send_influencer"):
        influencer_channel_id = int(form_data.get("influencer_channel_id") or 0)
        err = await _send_influencer_embed(guild, influencer_channel_id)
        if err:
            if wants_json:
                return JSONResponse({"ok": False, "error": err}, status_code=400)
            return _render_guild_error(request, err)

    if form.get("send_notifications"):
        notifications_channel_id = int(form_data.get("notifications_channel_id") or 0)
        err = await _send_notifications_embed(guild, notifications_channel_id)
        if err:
            if wants_json:
                return JSONResponse({"ok": False, "error": err}, status_code=400)
            return _render_guild_error(request, err)

    if wants_json:
        return JSONResponse({"ok": True, "saved": True})
    return RedirectResponse(f"/guild/{guild.id}?saved=1", status_code=HTTP_303_SEE_OTHER)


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
