from __future__ import annotations

from pathlib import Path

from fastapi.responses import FileResponse

_LEGACY_TAB_TO_REACT_SECTION = {
    "overview": "basic",
    "sec-overview": "basic",
    "basico": "basic",
    "sec-basico": "basic",
    "canais": "channels",
    "sec-canais": "channels",
    "boas": "welcome",
    "sec-boas": "welcome",
    "tempos": "timers",
    "sec-tempos": "timers",
    "admins": "admins",
    "sec-admins": "admins",
    "suporte": "support",
    "sec-suporte": "support",
    "modulos": "modules",
    "sec-modulos": "modules",
    "slash": "slash",
    "sec-slash": "slash",
    "perms": "permissions",
    "sec-perms": "permissions",
    "vip": "vip",
    "sec-vip": "vip",
    "seguranca": "security",
    "sec-seguranca": "security",
    "embeds": "embeds",
    "sec-embeds": "embeds",
    "avancado": "advanced",
    "sec-avancado": "advanced",
}


def _candidate_dirs() -> list[Path]:
    panel_dir = Path(__file__).resolve().parent
    bot_root = panel_dir.parent
    workspace_root = bot_root.parent
    return [
        panel_dir / "static" / "react_app",
        workspace_root / "painel-discord" / "dist",
    ]


def get_spa_dist_dir() -> Path | None:
    for candidate in _candidate_dirs():
        if (candidate / "index.html").exists():
            return candidate
    return None


def has_spa_build() -> bool:
    return get_spa_dist_dir() is not None


def get_spa_assets_dir() -> Path | None:
    dist_dir = get_spa_dist_dir()
    if dist_dir is None:
        return None
    assets_dir = dist_dir / "assets"
    return assets_dir if assets_dir.exists() else None


def get_spa_root_file(name: str) -> Path | None:
    dist_dir = get_spa_dist_dir()
    if dist_dir is None:
        return None
    file_path = dist_dir / name
    if file_path.exists() and file_path.is_file():
        return file_path
    return None


def spa_index_response() -> FileResponse:
    dist_dir = get_spa_dist_dir()
    if dist_dir is None:
        raise FileNotFoundError("SPA build nao encontrado.")
    return FileResponse(dist_dir / "index.html")


def react_server_path(guild_id: int, legacy_tab: str | None = None) -> str:
    tab = str(legacy_tab or "").strip().lower()
    section = _LEGACY_TAB_TO_REACT_SECTION.get(tab, "basic")
    return f"/server/{int(guild_id)}/{section}"
