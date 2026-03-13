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
from panel.auth import require_login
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
from panel.spa import has_spa_build, spa_index_response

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
    target = "/servers" if has_spa_build() else "/dashboard"
    return RedirectResponse(target, status_code=HTTP_303_SEE_OTHER)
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
    if has_spa_build():
        return spa_index_response()
    return _render_login(request, None)


@router.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request):
    return _render_login(request, "Login por senha desativado. Use Google ou Discord.")


def _build_bot_invite_url(request: Request, guild_id: int | None = None) -> str:
    params = {
        "client_id": config.DISCORD_CLIENT_ID,
        "permissions": "8",
        "scope": "bot applications.commands",
    }
    if guild_id and int(guild_id) > 0:
        params["guild_id"] = str(int(guild_id))
        params["disable_guild_select"] = "true"
    return "https://discord.com/api/oauth2/authorize?" + urllib.parse.urlencode(params)


def _resolve_invite_guild_id(request: Request) -> int:
    raw = str(request.query_params.get("guild_id") or "").strip()
    if raw.isdigit():
        return int(raw)

    allowed = request.session.get("discord_admin_guilds")
    if isinstance(allowed, list):
        allowed_ids: list[int] = []
        for value in allowed:
            try:
                allowed_ids.append(int(value))
            except (TypeError, ValueError):
                continue
        unique_ids = sorted(set(x for x in allowed_ids if x > 0))
        if len(unique_ids) == 1:
            return int(unique_ids[0])

    referer = str(request.headers.get("referer") or "").strip()
    if not referer:
        return 0
    try:
        parsed = urllib.parse.urlparse(referer)
        path = str(parsed.path or "").strip("/")
        parts = path.split("/")
        if len(parts) >= 2 and parts[0] in {"guild", "onboarding"} and parts[1].isdigit():
            return int(parts[1])
    except Exception:
        return 0
    return 0


def _invite_redirect_html(*, invite_url: str, return_url: str, csp_nonce: str = "") -> str:
    html = """<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Adicionar Bot</title>
    <style>
      :root {
        --bg-0: #020617;
        --bg-1: #0b1633;
        --panel: #0f172a;
        --panel-soft: #111c34;
        --text: #e2e8f0;
        --muted: #94a3b8;
        --line: #334155;
        --primary: #7c3aed;
        --primary-2: #8b5cf6;
      }
      body {
        background:
          radial-gradient(circle at 10% 10%, rgba(124, 58, 237, 0.15), transparent 40%),
          radial-gradient(circle at 90% 20%, rgba(56, 189, 248, 0.1), transparent 35%),
          linear-gradient(160deg, var(--bg-1), var(--bg-0));
        color: var(--text);
        font-family: "Segoe UI", Arial, sans-serif;
        display: grid;
        place-items: center;
        min-height: 100vh;
        margin: 0;
        padding: 16px;
      }
      .card {
        width: min(640px, 100%);
        border: 1px solid var(--line);
        border-radius: 16px;
        padding: 24px;
        background: linear-gradient(180deg, rgba(17, 28, 52, 0.96), rgba(15, 23, 42, 0.96));
        box-shadow: 0 18px 40px rgba(2, 6, 23, 0.55);
      }
      .header {
        display: flex;
        align-items: center;
        gap: 12px;
        margin-bottom: 8px;
      }
      .badge {
        width: 34px;
        height: 34px;
        border-radius: 10px;
        display: grid;
        place-items: center;
        background: rgba(124, 58, 237, 0.25);
        border: 1px solid rgba(139, 92, 246, 0.55);
        font-size: 16px;
      }
      h2 {
        margin: 0;
        font-size: 26px;
        line-height: 1.2;
      }
      .subtitle {
        margin: 0 0 16px 0;
        color: var(--muted);
        line-height: 1.45;
      }
      .steps {
        margin: 0 0 16px 0;
        padding: 0;
        list-style: none;
        display: grid;
        gap: 8px;
      }
      .step {
        display: flex;
        gap: 10px;
        align-items: flex-start;
        color: var(--muted);
      }
      .step b {
        color: var(--text);
      }
      .step .dot {
        width: 8px;
        height: 8px;
        border-radius: 999px;
        margin-top: 7px;
        background: var(--primary-2);
      }
      .btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 8px;
        padding: 12px 14px;
        border-radius: 8px;
        border: 1px solid #4b5b72;
        background: #1b2a43;
        color: var(--text);
        text-decoration: none;
        cursor: pointer;
        font-weight: 600;
        min-height: 44px;
      }
      .btn.primary {
        background: linear-gradient(180deg, var(--primary-2), var(--primary));
        border-color: rgba(139, 92, 246, 0.9);
      }
      .btn:hover {
        filter: brightness(1.06);
      }
      .actions {
        display: flex;
        gap: 10px;
        flex-wrap: wrap;
        margin-bottom: 14px;
      }
      .manual-link {
        display: inline-block;
        color: #93c5fd;
        margin-bottom: 12px;
      }
      .status {
        border: 1px solid #3a4a63;
        background: rgba(15, 23, 42, 0.85);
        border-radius: 10px;
        padding: 10px 12px;
        color: var(--muted);
        font-size: 13px;
      }
      @media (max-width: 640px) {
        h2 {
          font-size: 22px;
        }
        .card {
          padding: 18px;
        }
      }
    </style>
  </head>
  <body>
    <div class="card">
      <div class="header">
        <div class="badge">+</div>
        <h2>Conectar bot ao servidor</h2>
      </div>
      <p class="subtitle">
        A autorizacao abre em outra janela para manter o painel no lugar certo.
      </p>

      <ul class="steps">
        <li class="step"><span class="dot"></span><span><b>Passo 1:</b> clique em <b>Abrir autorizacao</b>.</span></li>
        <li class="step"><span class="dot"></span><span><b>Passo 2:</b> conclua no Discord.</span></li>
        <li class="step"><span class="dot"></span><span><b>Passo 3:</b> feche a janela do Discord para voltar automaticamente.</span></li>
      </ul>

      <div class="actions">
        <button id="openInvite" class="btn primary" type="button">Abrir autorizacao</button>
        <a id="backNow" class="btn" href="__RETURN_URL__">Voltar para o painel</a>
      </div>

      <a class="manual-link" href="__INVITE_URL__" target="_blank" rel="noopener">Abrir link manual no Discord</a>
      <div id="inviteStatus" class="status">Tentando abrir a janela de autorizacao...</div>
    </div>
    <script nonce="__NONCE__">
      (function () {
        var invite = __INVITE_JSON__;
        var returnUrl = __RETURN_JSON__;
        var openBtn = document.getElementById("openInvite");
        var statusNode = document.getElementById("inviteStatus");
        var done = false;
        function goBack() {
          if (done) return;
          done = true;
          window.location.replace(returnUrl);
        }
        function setStatus(message) {
          if (statusNode) statusNode.textContent = message;
        }
        function openInvitePopup() {
          var popup = window.open(invite, "discord_invite", "width=980,height=820");
          if (!popup) {
            setStatus("Popup bloqueado. Use 'Abrir link manual no Discord' e depois clique em 'Voltar para o painel'.");
            return;
          }
          setStatus("Janela de autorizacao aberta. Aguardando conclusao...");
          var timer = window.setInterval(function () {
            if (popup.closed) {
              window.clearInterval(timer);
              setStatus("Autorizacao concluida. Voltando para o painel...");
              goBack();
            }
          }, 700);
        }
        if (openBtn) {
          openBtn.addEventListener("click", function () {
            openInvitePopup();
          });
        }
        openInvitePopup();
      })();
    </script>
  </body>
</html>"""
    return (
        html.replace("__INVITE_URL__", invite_url)
        .replace("__RETURN_URL__", return_url)
        .replace("__INVITE_JSON__", json.dumps(invite_url))
        .replace("__RETURN_JSON__", json.dumps(return_url))
        .replace("__NONCE__", csp_nonce)
    )

@router.get("/invite/bot", response_class=HTMLResponse)
async def invite_bot_generic(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild_id = _resolve_invite_guild_id(request)
    if guild_id > 0:
        invite_url = _build_bot_invite_url(request, guild_id)
        return HTMLResponse(
            _invite_redirect_html(
                invite_url=invite_url,
                return_url=f"/onboarding/{guild_id}?step=1",
                csp_nonce=str(getattr(request.state, "csp_nonce", "") or ""),
            )
        )
    invite_url = _build_bot_invite_url(request, None)
    return HTMLResponse(
        _invite_redirect_html(
            invite_url=invite_url,
            return_url="/dashboard",
            csp_nonce=str(getattr(request.state, "csp_nonce", "") or ""),
        )
    )


@router.get("/invite/bot/{guild_id}", response_class=HTMLResponse)
async def invite_bot_for_guild(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    invite_url = _build_bot_invite_url(request, int(guild_id))
    return HTMLResponse(
        _invite_redirect_html(
            invite_url=invite_url,
            return_url=f"/onboarding/{int(guild_id)}?step=1",
            csp_nonce=str(getattr(request.state, "csp_nonce", "") or ""),
        )
    )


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
    }
    web_url = "https://discord.com/oauth2/authorize?" + urllib.parse.urlencode(params)
    if str(request.query_params.get("app") or "") == "1":
        app_url = "discord://oauth2/authorize?" + urllib.parse.urlencode(params)
        csp_nonce = str(getattr(request.state, "csp_nonce", "") or "")
        html = f"""<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Redirecionando...</title>
  </head>
  <body>
    <p>Redirecionando para o Discord...</p>
    <script nonce="{csp_nonce}">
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
