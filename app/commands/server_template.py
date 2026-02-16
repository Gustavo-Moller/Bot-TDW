"""
Server Template System

Allows creating a JSON template of the server structure (roles, channels, categories)
and applying it to another server (cloning).
"""

import discord
from discord import app_commands
import json
import io
import asyncio
import logging
from typing import Dict, List, Any, Optional

from app.bot_instance import bot
from app.utils import command_logger, safe_defer

logger = logging.getLogger("bot.commands.server_template")

# --- Serialization Logic ---

def serialize_permissions(perms: discord.Permissions) -> int:
    return perms.value

def serialize_overwrite(overwrite: discord.PermissionOverwrite) -> Dict[str, Any]:
    allow, deny = overwrite.pair()
    return {"allow": allow.value, "deny": deny.value}

def serialize_role(role: discord.Role) -> Dict[str, Any]:
    return {
        "id": role.id, # Keep ID for internal mapping
        "name": role.name,
        "permissions": serialize_permissions(role.permissions),
        "color": role.color.value,
        "hoist": role.hoist,
        "mentionable": role.mentionable,
        "position": role.position
    }

def serialize_channel(channel: discord.abc.GuildChannel) -> Dict[str, Any]:
    data = {
        "id": channel.id,
        "name": channel.name,
        "type": str(channel.type),
        "position": channel.position,
        "overwrites": []
    }
    
    # Serialize Overwrites
    for target, overwrite in channel.overwrites.items():
        target_type = "role" if isinstance(target, discord.Role) else "member"
        target_id = target.id
        data["overwrites"].append({
            "type": target_type,
            "id": target_id,
            "values": serialize_overwrite(overwrite)
        })

    if isinstance(channel, discord.TextChannel):
        data["topic"] = channel.topic
        data["nsfw"] = channel.nsfw
        data["category_id"] = channel.category_id
    elif isinstance(channel, discord.VoiceChannel):
        data["bitrate"] = channel.bitrate
        data["user_limit"] = channel.user_limit
        data["category_id"] = channel.category_id
    elif isinstance(channel, discord.CategoryChannel):
        pass # No extra fields needed
        
    return data

async def create_guild_template(guild: discord.Guild) -> Dict[str, Any]:
    """Serialize the entire guild structure."""
    roles = []
    for role in sorted(guild.roles, key=lambda r: r.position, reverse=True):
        if role.is_default(): continue # Skip @everyone for now (handled separately)
        if role.managed: continue # Skip bot roles
        roles.append(serialize_role(role))

    categories = []
    channels = []
    
    # Get categories first
    for cat in guild.categories:
        categories.append(serialize_channel(cat))
    
    # Get other channels (text/voice that might act as orphans or in category)
    # Actually, we can iterate all channels
    for channel in guild.channels:
        if isinstance(channel, discord.CategoryChannel):
            continue
        channels.append(serialize_channel(channel))

    return {
        "name": guild.name,
        "roles": roles,
        "categories": categories,
        "channels": channels,
        "icon_url": str(guild.icon.url) if guild.icon else None
    }


# --- Application Logic ---

class TemplateConfirmView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
        self.value = None

    @discord.ui.button(label="Sim, APAGAR TUDO e aplicar", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.value = True
        button.disabled = True
        await interaction.response.edit_message(view=None)
        self.stop()

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.value = False
        button.disabled = True
        await interaction.response.edit_message(view=None)
        self.stop()

async def nuke_guild(guild: discord.Guild):
    """Delete all channels and roles (except managed/everyone)."""
    # Delete channels
    for channel in guild.channels:
        try:
            await channel.delete()
            await asyncio.sleep(0.5) # Avoid Rate Limits
        except (discord.HTTPException, discord.Forbidden):
            pass

    # Delete roles
    for role in guild.roles:
        if role.is_default() or role.managed: continue
        try:
            # Check hierarchy
            if role < guild.me.top_role:
                await role.delete()
                await asyncio.sleep(0.5)
        except (discord.HTTPException, discord.Forbidden):
            pass

async def apply_guild_template(guild: discord.Guild, data: Dict[str, Any], status_msg):
    """Apply the template to the guild."""
    role_map = {} # Old ID -> New Role Object
    
    # Update @everyone permissions if possible? 
    # Usually safer to leave default permissions alone or update them last.

    # 1. Create Roles
    total_roles = len(data["roles"])
    for i, role_data in enumerate(reversed(data["roles"])): # Create from bottom up? Or top down?
        # Discord creates roles at bottom. We need to create them and then move?
        # Or create them and then set positions?
        # Simpler: Create them, then we can mass edit positions if needed.
        # But actually, creating them in reverse order (lowest first) makes them stack up?
        # No, new roles are usually above everyone but below bot.
        
        try:
            perms = discord.Permissions(role_data["permissions"])
            new_role = await guild.create_role(
                name=role_data["name"],
                permissions=perms,
                color=discord.Color(role_data["color"]),
                hoist=role_data["hoist"],
                mentionable=role_data["mentionable"]
            )
            role_map[role_data["id"]] = new_role
            await status_msg.edit(content=f"🔄 Criando cargos... ({i+1}/{total_roles})")
            await asyncio.sleep(0.5)
        except Exception as e:
            logger.warning("template.apply.create_role_failed name=%s error=%s", role_data["name"], e)

    # 2. Create Categories
    category_map = {} # Old ID -> New Category Object
    total_cats = len(data["categories"])
    for i, cat_data in enumerate(data["categories"]):
        try:
            overwrites = _build_overwrites(cat_data["overwrites"], role_map, guild)
            new_cat = await guild.create_category(
                name=cat_data["name"],
                overwrites=overwrites,
                position=cat_data["position"]
            )
            category_map[cat_data["id"]] = new_cat
            await status_msg.edit(content=f"🔄 Criando categorias... ({i+1}/{total_cats})")
            await asyncio.sleep(1)
        except Exception as e:
            logger.warning("template.apply.create_category_failed name=%s error=%s", cat_data["name"], e)

    # 3. Create Channels
    total_chans = len(data["channels"])
    for i, chan_data in enumerate(data["channels"]):
        try:
            overwrites = _build_overwrites(chan_data["overwrites"], role_map, guild)
            category = category_map.get(chan_data.get("category_id"))
            
            chan_type = chan_data["type"]
            if "text" in chan_type:
                await guild.create_text_channel(
                    name=chan_data["name"],
                    overwrites=overwrites,
                    category=category,
                    topic=chan_data.get("topic"),
                    nsfw=chan_data.get("nsfw", False),
                    position=chan_data["position"]
                )
            elif "voice" in chan_type:
                await guild.create_voice_channel(
                    name=chan_data["name"],
                    overwrites=overwrites,
                    category=category,
                    bitrate=chan_data.get("bitrate", 64000),
                    user_limit=chan_data.get("user_limit", 0),
                    position=chan_data["position"]
                )
            
            await status_msg.edit(content=f"🔄 Criando canais... ({i+1}/{total_chans})")
            await asyncio.sleep(1.5) # Channels have strict rate limits
        except Exception as e:
            logger.warning("template.apply.create_channel_failed name=%s error=%s", chan_data["name"], e)
            
    await status_msg.edit(content="✅ Template aplicado com sucesso!")

def _build_overwrites(overwrite_list, role_map, guild: discord.Guild):
    overwrites = {}
    for item in overwrite_list:
        target = None
        if item["type"] == "role":
            # Try to find mapped role, or @everyone (id usually same as guild_id in old, but we need to find it in new)
            # Actually @everyone ID varies between guilds.
            # We assume serialization didn't include specific IDs for @everyone unless handled.
            # But standard roles have specific IDs.
            
            # Check if it was a mapped role
            if item["id"] in role_map:
                target = role_map[item["id"]]
            else:
                # Maybe it's @everyone? Not easy to detect by ID cross-server.
                # If we assume the template is generic, we can't map unmapped roles.
                continue
        else:
             # Member permission overwrites are impossible to map unless member exists
             continue

        if target:
            allow = discord.Permissions(item["values"]["allow"])
            deny = discord.Permissions(item["values"]["deny"])
            overwrites[target] = discord.PermissionOverwrite.from_pair(allow, deny)
            
    # Handle @everyone if logic allows (complex)
    return overwrites


# --- Commands ---

class TemplateGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="template", description="Sistema de clonagem de servidor")

    @app_commands.command(name="create", description="Cria um template (backup) da estrutura do servidor")
    @command_logger("template_create")
    async def create(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Apenas administradores.", ephemeral=True)
            return

        await safe_defer(interaction, ephemeral=True)
            
        data = await create_guild_template(interaction.guild)
        json_data = json.dumps(data, indent=4, ensure_ascii=False)
        
        file = discord.File(
            io.BytesIO(json_data.encode("utf-8")), 
            filename=f"template_{interaction.guild.id}.json"
        )
        
        await interaction.followup.send(
            "✅ Template criado! Baixe o arquivo e use `/template apply` no servidor de destino.", 
            file=file
        )

    @app_commands.command(name="apply", description="APLICA um template (⚠️ DESTRUTIVO: Apaga canais/cargos atuais)")
    @app_commands.describe(arquivo="Arquivo JSON do template")
    @command_logger("template_apply")
    async def apply(self, interaction: discord.Interaction, arquivo: discord.Attachment):
        if not interaction.user.guild.owner_id == interaction.user.id:
            await interaction.response.send_message("❌ Apenas o DONO do servidor pode fazer isso.", ephemeral=True)
            return

        if not arquivo.filename.endswith(".json"):
            await interaction.response.send_message("❌ Arquivo inválido.", ephemeral=True)
            return

        content = await arquivo.read()
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            await interaction.response.send_message("❌ JSON inválido.", ephemeral=True)
            return

        # Verification
        view = TemplateConfirmView()
        await interaction.response.send_message(
            "⚠️ **PERIGO: MODO DESTRUTIVO** ⚠️\n\n"
            "Isso irá **APAGAR TODOS** os canais, categorias e cargos (abaixo do bot) deste servidor.\n"
            "Em seguida, recriará a estrutura do template.\n\n"
            "Tem certeza absoluta?",
            view=view,
            ephemeral=True
        )
        
        await view.wait()
        if not view.value:
            await interaction.followup.send("Operação cancelada.", ephemeral=True)
            return

        # Start Process
        status_msg = await interaction.followup.send("🚀 Iniciando clonagem... (Isso pode demorar)", ephemeral=True)
        
        # Nuke
        await status_msg.edit(content="💣 Apagando estrutura atual...")
        await nuke_guild(interaction.guild)
        
        # Apply
        await status_msg.edit(content="🏗️ Aplicando template...")
        await apply_guild_template(interaction.guild, data, status_msg)


bot.tree.add_command(TemplateGroup())
