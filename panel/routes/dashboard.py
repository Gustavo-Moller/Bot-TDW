from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER

from app.bot_instance import bot
from panel.auth import require_login
from panel.dependencies import (
    templates,
    template_context,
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
        "id": int(getattr(guild, "id", 0) or 0),
        "name": str(getattr(guild, "name", "") or ""),
        "member_count": int(getattr(guild, "member_count", 0) or 0),
        "icon_url": _asset_url(getattr(guild, "icon", None)),
        "banner_url": _asset_url(getattr(guild, "banner", None)),
        "splash_url": _asset_url(getattr(guild, "splash", None)),
        "discovery_splash_url": _asset_url(getattr(guild, "discovery_splash", None)),
    }


@router.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    
    # We need to sort guilds by name, but bot.guilds is a list.
    # Note: bot.guilds might be empty if bot is not ready.
    guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
    
    provider = str(request.session.get("oauth_provider") or "")
    if provider == "discord" and not _is_portal_admin(request):
        allowed_ids = _parse_discord_admin_guild_ids(request)
        if not allowed_ids:
            guilds = []
        else:
            guilds = [g for g in guilds if g.id in allowed_ids]
                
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
