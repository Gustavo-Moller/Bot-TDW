import os
import secrets
import json
import asyncio
from datetime import datetime, timezone

from fastapi import Request
from fastapi.templating import Jinja2Templates
from starlette.responses import RedirectResponse, JSONResponse, HTMLResponse
from starlette.status import HTTP_303_SEE_OTHER

import config
from panel.auth import RateLimiter, get_client_key
from panel.helpers import template_context
from db.repositories.tenancy import get_tenant_owner_sync, is_tenant_staff_sync

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
DATA_DIR = os.path.join(os.path.dirname(BASE_DIR), "data")
ACCESS_STORE_PATH = os.path.join(DATA_DIR, "panel_access.json")

templates = Jinja2Templates(directory=TEMPLATES_DIR)

login_limiter = RateLimiter(limit=5, window_seconds=300)
oauth_limiter = RateLimiter(limit=20, window_seconds=300)
update_limiter = RateLimiter(limit=30, window_seconds=60)


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _ensure_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def _render_login(request: Request, error: str | None):
    _ensure_csrf_token(request)
    return templates.TemplateResponse(
        "login.html",
        template_context(
            request,
            error=error,
            csrf_token=request.session.get("csrf_token"),
        ),
    )


def _rate_limit_login(request: Request, limiter: RateLimiter, reason: str):
    key = get_client_key(request, "login")
    if not limiter.allow(key):
        return _render_login(request, reason)
    return None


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


def _get_portal_lists() -> dict:
    data = _load_access_store()
    lifetime = data.get("lifetime") or {}
    admins = data.get("admins") or {}
    return {
        "lifetime_emails": [],
        "lifetime_discord_ids": [str(x) for x in lifetime.get("discord_ids", []) if str(x).strip()],
        "admin_emails": [],
        "admin_discord_ids": [str(x) for x in admins.get("discord_ids", []) if str(x).strip()],
    }


def _is_lifetime_discord(user_id: str) -> bool:
    if not user_id:
        return False
    lists = _get_portal_lists()
    return user_id in set(lists["lifetime_discord_ids"])


def _is_portal_admin(request: Request) -> bool:
    if _is_root_super_admin(request):
        return True
    user = request.session.get("oauth_user") or {}
    provider = str(request.session.get("oauth_provider") or "")
    lists = _get_portal_lists()
    if not lists["admin_discord_ids"]:
        return bool(getattr(config, "PANEL_OPEN_ADMIN_BOOTSTRAP", False))
    if provider == "discord":
        user_id = str(user.get("id") or "")
        return bool(user_id and user_id in set(lists["admin_discord_ids"]))
    return False


def _parse_discord_admin_guild_ids(request: Request) -> set[int]:
    allowed = request.session.get("discord_admin_guilds")
    if not isinstance(allowed, list):
        return set()
    allowed_ids: set[int] = set()
    for value in allowed:
        try:
            allowed_ids.add(int(value))
        except (TypeError, ValueError):
            continue
    return allowed_ids


def _get_logged_discord_user_id(request: Request) -> int:
    provider = str(request.session.get("oauth_provider") or "")
    if provider != "discord":
        return 0
    user = request.session.get("oauth_user") or {}
    user_id = str(user.get("id") or "").strip()
    return int(user_id) if user_id.isdigit() else 0


def _is_root_super_admin(request: Request) -> bool:
    user_id = _get_logged_discord_user_id(request)
    if user_id <= 0:
        return False
    root_ids = {
        str(value).strip()
        for value in getattr(config, "PANEL_ALLOWED_DISCORD_IDS", [])
        if str(value).strip()
    }
    if not root_ids:
        return False
    return str(user_id) in root_ids


def _has_tenant_license_access(request: Request, guild_id: int) -> bool:
    if _is_portal_admin(request) or _is_root_super_admin(request):
        return True

    user_id = _get_logged_discord_user_id(request)
    if user_id <= 0:
        return False

    allowed_admin_guilds = _parse_discord_admin_guild_ids(request)
    has_discord_admin = int(guild_id) in allowed_admin_guilds
    owner_id = int(get_tenant_owner_sync(guild_id) or 0)

    # Bootstrap de tenancy: sem owner definido, admin da guild pode acessar.
    if owner_id <= 0:
        return has_discord_admin

    # Buyer sempre pode.
    if user_id == owner_id:
        return True

    # Staff delegada exige permissao admin no Discord.
    if not has_discord_admin:
        return False
    return bool(is_tenant_staff_sync(guild_id, user_id))


def is_guild_visible_for_request(request: Request, guild_id: int) -> bool:
    provider = str(request.session.get("oauth_provider") or "")
    if provider != "discord":
        return True
    if _is_portal_admin(request) or _is_root_super_admin(request):
        return True
    if bool(getattr(config, "LICENSE_ENFORCE_TENANCY", False)):
        return _has_tenant_license_access(request, guild_id)
    return int(guild_id) in _parse_discord_admin_guild_ids(request)


def _is_lifetime_user(request: Request) -> bool:
    provider = str(request.session.get("oauth_provider") or "")
    user = request.session.get("oauth_user") or {}
    if provider == "discord":
        return _is_lifetime_discord(str(user.get("id") or ""))
    return False


def _render_guild_error(request: Request, message: str):
    accept = str(request.headers.get("accept") or "").lower()
    requested_with = str(request.headers.get("x-requested-with") or "").lower()
    wants_json = (
        "application/json" in accept
        or requested_with in {"fetch", "xmlhttprequest"}
        or request.url.path.startswith("/api/")
    )
    if wants_json:
        return JSONResponse({"ok": False, "error": message}, status_code=400)
    path = str(getattr(request.url, "path", "") or "")
    invite_link = ""
    if path.startswith("/guild/"):
        try:
            guild_id = int(path.split("/guild/", 1)[1].split("/", 1)[0])
            invite_link = f"/invite/bot/{guild_id}"
        except (TypeError, ValueError, IndexError):
            invite_link = ""
    if not invite_link:
        return HTMLResponse(content=message, status_code=400)
    html = f"""<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Erro de acesso</title>
    <style>
      body {{
        margin: 0;
        min-height: 100vh;
        display: grid;
        place-items: center;
        background: #020617;
        color: #e2e8f0;
        font-family: Arial, sans-serif;
      }}
      .card {{
        width: min(560px, 92vw);
        border: 1px solid #334155;
        background: #0f172a;
        border-radius: 12px;
        padding: 20px;
      }}
      .btn {{
        display: inline-block;
        margin-top: 12px;
        padding: 10px 14px;
        border-radius: 8px;
        text-decoration: none;
        background: #7c3aed;
        color: #fff;
      }}
    </style>
  </head>
  <body>
    <div class="card">
      <h2>Nao foi possivel abrir este servidor</h2>
      <p>{message}</p>
      <a class="btn" href="{invite_link}">Adicionar bot e voltar para configurar</a>
    </div>
  </body>
</html>"""
    return HTMLResponse(content=html, status_code=400)


def _get_guild_or_error(request: Request, guild_id: int):
    from app.bot_instance import bot
    guild = bot.get_guild(int(guild_id))
    if guild is None:
        return None, _render_guild_error(request, "Servidor nao encontrado.")
    if not is_guild_visible_for_request(request, int(guild_id)):
        if bool(getattr(config, "LICENSE_ENFORCE_TENANCY", False)):
            return None, _render_guild_error(
                request, "Sem permissao de licenca para este servidor."
            )
        return None, _render_guild_error(request, "Sem permissao neste servidor.")
    return guild, None


def _safe_text(raw, max_len: int, default: str = "") -> str:
    if raw is None:
        return default
    text = str(raw).strip()
    if not text:
        return default
    if len(text) > max_len:
        return text[:max_len].rstrip()
    return text


def _build_public_base(request: Request) -> str:
    if config.PANEL_PUBLIC_URL:
        return config.PANEL_PUBLIC_URL
    return str(request.base_url).rstrip("/")


def _normalize_image_url_for_send(url: str, public_base: str | None = None) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if raw.startswith("/"):
        base = (public_base or str(config.PANEL_PUBLIC_URL or "")).rstrip("/")
        if not base:
            return raw
        return f"{base}{raw}"
    return raw


def _normalize_embed_color(value: str | None) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if raw.startswith("#"):
        raw = raw[1:]
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        return ""
    try:
        int(raw, 16)
    except ValueError:
        return ""
    return f"#{raw.lower()}"


def _run_in_bot_loop(coro):
    try:
        from app.bot_instance import bot
        loop = bot.loop
    except (AttributeError, ImportError):
        loop = None

    try:
        loop_closed = loop is None or loop.is_closed()
        bot_ready = bool(bot and bot.is_ready())  # type: ignore[name-defined]
    except Exception:
        loop_closed = True
        bot_ready = False

    if loop_closed or not bot_ready:
        coro.close()
        return None, "Bot ainda nao esta pronto para enviar mensagens."

    try:
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return asyncio.wrap_future(future), None  # Returning (awaitable, error) logic needs waiting
    except RuntimeError:
        coro.close()
        return None, "Bot ainda nao esta pronto para enviar mensagens."

# Wrapper for easy await in routes
async def run_in_bot_loop_safe(coro):
    fut, err = _run_in_bot_loop(coro)
    if err:
        return None, err
    return await fut, None


def _is_allowed_discord(user_id: str) -> bool:
    allowed_ids = {
        str(value).strip()
        for value in getattr(config, "PANEL_ALLOWED_DISCORD_IDS", [])
        if str(value).strip()
    }
    if not allowed_ids:
        return True
    return str(user_id or "").strip() in allowed_ids

