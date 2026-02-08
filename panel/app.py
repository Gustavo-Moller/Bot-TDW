import os
import threading
import logging

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import config
from panel.dependencies import DATA_DIR
from panel.http import install_http_layer
from panel.routes import auth, dashboard, guild, access, payments

# Logging setup
logging.getLogger("multipart").setLevel(logging.ERROR)

app = FastAPI(docs_url=None, redoc_url=None)
install_http_layer(app)

app.add_middleware(
    SessionMiddleware,
    secret_key=config.PANEL_SECRET or "default_insecure_secret",
    max_age=config.PANEL_SESSION_SECONDS,
    https_only=False,  # Set to True if running behind HTTPS proxy
    same_site="lax",
)

# Static Files
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOADS_DIR = os.path.join(DATA_DIR, "panel_uploads")

os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")

# Routers
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(guild.router)
app.include_router(access.router)
app.include_router(payments.router)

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
