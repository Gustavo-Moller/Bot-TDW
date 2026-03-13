from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from panel.spa import get_spa_root_file, has_spa_build, spa_index_response

router = APIRouter()


@router.get("/servers")
async def react_servers():
    if not has_spa_build():
        raise HTTPException(status_code=404)
    return spa_index_response()


@router.get("/server/{path:path}")
async def react_server_config(path: str):
    _ = path
    if not has_spa_build():
        raise HTTPException(status_code=404)
    return spa_index_response()


@router.get("/favicon.ico")
async def react_favicon():
    file_path = get_spa_root_file("favicon.ico")
    if file_path is None:
        raise HTTPException(status_code=404)
    return FileResponse(file_path)


@router.get("/robots.txt")
async def react_robots():
    file_path = get_spa_root_file("robots.txt")
    if file_path is None:
        raise HTTPException(status_code=404)
    return FileResponse(file_path)


@router.get("/placeholder.svg")
async def react_placeholder():
    file_path = get_spa_root_file("placeholder.svg")
    if file_path is None:
        raise HTTPException(status_code=404)
    return FileResponse(file_path)


@router.get("/nectar-logo.png")
async def react_logo():
    file_path = get_spa_root_file("nectar-logo.png")
    if file_path is None:
        raise HTTPException(status_code=404)
    return FileResponse(file_path)
