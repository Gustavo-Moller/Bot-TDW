from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER

from app.bot_instance import bot
from panel.auth import require_login
from panel.dependencies import (
    templates,
    template_context,
    _ensure_csrf_token,
    _is_lifetime_user,
    _is_portal_admin,
    _parse_discord_admin_guild_ids,
)

router = APIRouter()


def _asset_url(asset) -> str:
    try:
        if asset and getattr(asset, "url", None):
            return str(asset.url)
    except Exception:
        return ""
    return ""


def _guild_card(guild) -> dict:
    return {
        "id": str(int(getattr(guild, "id", 0) or 0)),
        "name": str(getattr(guild, "name", "") or ""),
        "member_count": int(getattr(guild, "member_count", 0) or 0),
        "icon_url": _asset_url(getattr(guild, "icon", None)),
        "banner_url": _asset_url(getattr(guild, "banner", None)),
        "splash_url": _asset_url(getattr(guild, "splash", None)),
        "discovery_splash_url": _asset_url(getattr(guild, "discovery_splash", None)),
    }


def _list_visible_guilds(request: Request):
    guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
    provider = str(request.session.get("oauth_provider") or "")
    if provider == "discord" and not _is_portal_admin(request):
        allowed_ids = _parse_discord_admin_guild_ids(request)
        if not allowed_ids:
            return []
        guilds = [g for g in guilds if g.id in allowed_ids]
    return guilds


@router.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    guilds = _list_visible_guilds(request)
    guild_cards = [_guild_card(guild) for guild in guilds]

    return templates.TemplateResponse(
        "dashboard.html",
        template_context(
            request,
            guilds=guild_cards,
            lifetime=_is_lifetime_user(request),
            is_portal_admin=_is_portal_admin(request),
        ),
    )


@router.get("/api/session", response_class=JSONResponse)
async def session_info(request: Request):
    user = request.session.get("oauth_user") or {}
    provider = str(request.session.get("oauth_provider") or "")
    is_authenticated = bool(request.session.get("auth") and provider and user.get("id"))
    if not is_authenticated:
        return JSONResponse(
            {
                "ok": False,
                "authenticated": False,
                "login_url": "/login",
            },
            status_code=401,
        )

    _ensure_csrf_token(request)
    return JSONResponse(
        {
            "ok": True,
            "authenticated": True,
            "provider": provider,
            "user": {
                "id": str(user.get("id") or ""),
                "name": str(user.get("name") or ""),
                "avatar": str(user.get("avatar") or ""),
                "email": str(user.get("email") or ""),
            },
            "is_portal_admin": _is_portal_admin(request),
            "is_lifetime": _is_lifetime_user(request),
            "csrf_token": str(request.session.get("csrf_token") or ""),
            "logout_url": "/logout",
        }
    )


@router.get("/api/servers", response_class=JSONResponse)
async def list_servers(request: Request):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guilds = _list_visible_guilds(request)
    return JSONResponse({"ok": True, "items": [_guild_card(guild) for guild in guilds]})
