import secrets
import base64
import json
import asyncio
import logging
import urllib.parse
import urllib.request
import urllib.error

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER

import config
from panel.dependencies import (
    templates,
    oauth_limiter,
    _rate_limit_login,
    _render_login,
    _log_access_event,
    _is_allowed_discord,
    _is_lifetime_discord,
    _build_public_base,
)

router = APIRouter()
logger = logging.getLogger("panel.auth")


async def _urlopen_json(req: urllib.request.Request, *, timeout: float = 15.0) -> dict:
    def _run() -> dict:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode() or "{}")

    return await asyncio.to_thread(_run)


def _oauth_redirect_uri(request: Request, provider: str) -> str:
    return f"{_build_public_base(request)}/oauth/{provider}/callback"


def _save_oauth_session(request: Request, provider: str, user: dict) -> None:
    request.session["auth"] = True
    request.session["oauth_provider"] = provider
    request.session["oauth_user"] = user
    request.session.pop("oauth_state", None)
    if provider != "discord":
        request.session.pop("discord_admin_guilds", None)


def _post_login_redirect(request: Request):
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    # Se quiser redirecionar para o painel Novo, descomente a linha abaixo e comente a linha acima.
    # return RedirectResponse("https://painel.vertraweb.app/servers", status_code=HTTP_303_SEE_OTHER)


def _discord_oauth_config_error() -> str | None:
    if not config.DISCORD_CLIENT_ID or not config.DISCORD_CLIENT_SECRET:
        return "Discord OAuth nao configurado."
    client_id = config.DISCORD_CLIENT_ID.strip()
    client_secret = config.DISCORD_CLIENT_SECRET.strip()
    if not client_id.isdigit():
        return (
            "Discord OAuth invalido: DISCORD_CLIENT_ID deve ser numerico. "
            "Confira se o ID e o SECRET nao estao trocados."
        )
    if client_secret.isdigit():
        return (
            "Discord OAuth invalido: DISCORD_CLIENT_SECRET nao deve ser apenas numeros. "
            "Confira se o ID e o SECRET nao estao trocados."
        )
    return None


@router.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return _render_login(request, None)


@router.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request):
    return _render_login(request, "Login por senha desativado. Use Google ou Discord.")

@router.get("/login/discord", response_class=HTMLResponse)
async def login_discord(request: Request):
    limited = _rate_limit_login(request, oauth_limiter, "Muitas tentativas. Aguarde alguns minutos.")
    if limited:
        return limited
    config_error = _discord_oauth_config_error()
    if config_error:
        return _render_login(request, config_error)
    redirect_uri = _oauth_redirect_uri(request, "discord")
    logger.info("oauth.discord.login_start")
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
    web_url = "https://discord.com/oauth2/authorize?" + urllib.parse.urlencode(params)
    if str(request.query_params.get("app") or "") == "1":
        app_url = "discord://oauth2/authorize?" + urllib.parse.urlencode(params)
        html = f"""<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Redirecionando...</title>
  </head>
  <body>
    <p>Redirecionando para o Discord...</p>
    <script>
      (function () {{
        var web = {json.dumps(web_url)};
        var app = {json.dumps(app_url)};
        var fallback = function () {{ window.location = web; }};
        var timer = window.setTimeout(fallback, 600);
        window.location = app;
      }})();
    </script>
  </body>
</html>"""
        return HTMLResponse(html)
    return RedirectResponse(web_url, status_code=HTTP_303_SEE_OTHER)


@router.get("/oauth/discord/callback", response_class=HTMLResponse)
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
    logger.info("oauth.discord.callback_start")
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
        token_data = await _urlopen_json(token_req, timeout=15)
    except urllib.error.HTTPError as exc:
        logger.warning("oauth.discord.token_http_error code=%s", exc.code)
        return _render_login(
            request, f"Falha ao obter token Discord (HTTP {exc.code})."
        )
    except Exception:
        logger.warning("oauth.discord.token_error", exc_info=True)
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
        guilds_data = await _urlopen_json(guilds_req, timeout=15)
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
        logger.warning("oauth.discord.guild_permissions_error", exc_info=True)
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
        user_data = await _urlopen_json(user_req, timeout=15)
    except urllib.error.HTTPError as exc:
        logger.warning("oauth.discord.profile_http_error code=%s", exc.code)
        return _render_login(request, "Falha ao obter perfil Discord.")
    except Exception:
        logger.warning("oauth.discord.profile_error", exc_info=True)
        return _render_login(request, "Falha ao obter perfil Discord.")
    user_id = str(user_data.get("id") or "")
    if not user_id or not _is_allowed_discord(user_id):
        _log_access_event(request, "discord", user_id or "unknown", False, "user_not_allowed")
        return _render_login(request, "Usuario Discord nao autorizado.")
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


@router.get("/logout", response_class=HTMLResponse)
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)
