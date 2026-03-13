import os
import threading
import logging
import secrets

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import config
from panel.dependencies import DATA_DIR
from panel.http import install_http_layer
from panel.routes import access, auth, dashboard, guild, onboarding, payments, public, spa
from panel.spa import get_spa_assets_dir

# Logging setup
logging.getLogger("multipart").setLevel(logging.ERROR)

app = FastAPI(docs_url=None, redoc_url=None)
install_http_layer(app)

_session_secret = str(config.PANEL_SECRET or "").strip() or secrets.token_urlsafe(32)
if not str(config.PANEL_SECRET or "").strip():
    if bool(getattr(config, "PANEL_REQUIRE_SECRET", True)):
        raise RuntimeError("PANEL_SECRET nao definido. Defina no ambiente para iniciar o painel.")
    logging.getLogger("panel.app").warning("PANEL_SECRET nao definido; usando chave efemera para sessao.")

_cookie_samesite = str(getattr(config, "PANEL_COOKIE_SAMESITE", "lax") or "lax").lower()
if _cookie_samesite not in {"lax", "strict", "none"}:
    _cookie_samesite = "lax"

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(getattr(config, "PANEL_CORS_ORIGINS", []) or []),
    allow_origin_regex=(str(getattr(config, "PANEL_CORS_ORIGIN_REGEX", "") or "").strip() or None),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if str(getattr(config, "PANEL_PUBLIC_URL", "") or "").startswith("https://") and not bool(
    getattr(config, "PANEL_COOKIE_SECURE", True)
):
    logging.getLogger("panel.app").warning(
        "PANEL_PUBLIC_URL usa HTTPS, mas PANEL_COOKIE_SECURE=false. Isso reduz seguranca da sessao."
    )

app.add_middleware(
    SessionMiddleware,
    secret_key=_session_secret,
    max_age=config.PANEL_SESSION_SECONDS,
    https_only=bool(config.PANEL_COOKIE_SECURE),
    same_site=_cookie_samesite,
)
app.add_middleware(
    GZipMiddleware,
    minimum_size=1024,
)

# Static Files
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOADS_DIR = os.path.join(DATA_DIR, "panel_uploads")

os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")
_spa_assets_dir = get_spa_assets_dir()
if _spa_assets_dir is not None:
    app.mount("/assets", StaticFiles(directory=str(_spa_assets_dir)), name="spa-assets")

# Routers
app.include_router(spa.router)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(guild.router)
app.include_router(onboarding.router)
app.include_router(access.router)
app.include_router(payments.router)
app.include_router(public.router)


def start_panel():
    if not config.PANEL_SECRET:
        logging.getLogger("panel.app").warning("PANEL_SECRET nao definido; painel desativado.")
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
