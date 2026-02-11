import logging
from datetime import datetime
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from panel.dependencies import templates, template_context
from app.bot_instance import bot

router = APIRouter()
logger = logging.getLogger("panel.public")

@router.get("/status", response_class=HTMLResponse)
async def status_page(request: Request):
    # Metrics
    latency_ms = round(bot.latency * 1000) if bot.latency else 0
    guild_count = len(bot.guilds)
    member_count = sum(g.member_count for g in bot.guilds)
    
    uptime_str = "-"
    if hasattr(bot, "start_time"):
        uptime = datetime.now() - bot.start_time
        days = uptime.days
        hours, remainder = divmod(uptime.seconds, 3600)
        minutes, _ = divmod(remainder, 60)
        if days > 0:
            uptime_str = f"{days}d {hours}h {minutes}m"
        else:
            uptime_str = f"{hours}h {minutes}m"

# ... imports
from db.repositories import xp as xp_repo
from app.utils import user_tag

@router.get("/leaderboard/{guild_id}", response_class=HTMLResponse)
async def leaderboard_page(request: Request, guild_id: int):
    # Tenta pegar guild do bot cache
    guild = bot.get_guild(guild_id)
    if not guild:
        # Se nao ta no cache, tenta fetch se bot estiver nela
        try:
            guild = await bot.fetch_guild(guild_id)
        except Exception:
            return templates.TemplateResponse("error.html", {"request": request, "error": "Servidor nao encontrado ou bot nao esta nele."})
    
    # Busca Top XP
    top_data = await xp_repo.get_top_xp(guild_id, limit=50)
    
    leaderboard = []
    for index, (user_id, total_xp) in enumerate(top_data, start=1):
        # Resolve User
        user = guild.get_member(user_id)
        if not user:
            user = bot.get_user(user_id)
        
        # Se nao achou user (saiu do server e nao ta no cache global), cria dummy
        if not user:
             try:
                user = await bot.fetch_user(user_id)
             except Exception:
                user = None

        name = user.display_name if user else f"Usuario {user_id}"
        avatar = user.display_avatar.url if user else "https://cdn.discordapp.com/embed/avatars/0.png"
        username = user_tag(user) if user else "Desconhecido"
        
        # Calculo Nivel Estimado (Baseado em raiz simples para visualizacao)
        # Level = int(sqrt(xp) / 5) - Ajuste conforme gosto, ou apenas XP
        level = int((total_xp ** 0.5) / 5) if total_xp > 0 else 0
        
        leaderboard.append({
            "rank": index,
            "name": name,
            "username": username,
            "avatar": avatar,
            "xp": total_xp,
            "level": level
        })

    return templates.TemplateResponse(
        "leaderboard.html",
        template_context(
            request,
            guild=guild,
            leaderboard=leaderboard
        )
    )
