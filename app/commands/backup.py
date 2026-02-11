import discord
from discord import app_commands
import logging
import json
import io
import dataclasses

from app.bot_instance import bot
from db import repositories
from db.models import GuildConfig

logger = logging.getLogger(__name__)


class BackupGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="backup", description="Sistema de backup e restore")

    @app_commands.command(name="export", description="Exporta as configurações do servidor para um arquivo JSON")
    async def export_backup(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Apenas administradores podem usar este comando.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        
        try:
            guild_config = await repositories.get_guild_config(interaction.guild_id)
            
            # Convert dataclass to dict
            config_dict = dataclasses.asdict(guild_config)
            
            # Serializa JSON
            json_data = json.dumps(config_dict, indent=4, ensure_ascii=False)
            file = discord.File(io.BytesIO(json_data.encode("utf-8")), filename=f"backup_{interaction.guild.name}_{interaction.guild_id}.json")
            
            await interaction.followup.send("Backup gerado com sucesso!", file=file)
            
        except Exception as e:
            logger.error(f"Erro ao exportar backup: {e}", exc_info=True)
            await interaction.followup.send(f"Erro ao gerar backup: {e}", ephemeral=True)

    @app_commands.command(name="import", description="Restaura as configurações do servidor a partir de um arquivo JSON")
    @app_commands.describe(file="Arquivo JSON de backup")
    async def import_backup(self, interaction: discord.Interaction, file: discord.Attachment):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Apenas administradores podem usar este comando.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        if not file.filename.endswith(".json"):
            await interaction.followup.send("Por favor, envie um arquivo .json válido.", ephemeral=True)
            return

        try:
            # Check size limit (e.g., 1MB)
            if file.size > 1024 * 1024:
                await interaction.followup.send("O arquivo é muito grande.", ephemeral=True)
                return

            content = await file.read()
            data = json.loads(content.decode("utf-8"))
            
            # Validação básica
            if "guild_id" not in data:
                 await interaction.followup.send("Arquivo de backup inválido (faltando guild_id).", ephemeral=True)
                 return
            
            # Força o ID da guilda atual para evitar restaurar em servidor errado
            data["guild_id"] = interaction.guild_id
            
            # Recria objeto GuildConfig
            # Filtra chaves que não existem no modelo atual para evitar erros em versões futuras/passadas
            valid_keys = {f.name for f in dataclasses.fields(GuildConfig)}
            filtered_data = {k: v for k, v in data.items() if k in valid_keys}
            
            new_config = GuildConfig(**filtered_data)
            
            # Atualiza no banco
            await repositories.update_guild_config(new_config)
            
            await interaction.followup.send("Configurações restauradas com sucesso!", ephemeral=True)

        except json.JSONDecodeError:
            await interaction.followup.send("Arquivo JSON inválido/corrompido.", ephemeral=True)
        except Exception as e:
            logger.error(f"Erro ao importar backup: {e}", exc_info=True)
            await interaction.followup.send(f"Erro ao restaurar backup: {e}", ephemeral=True)


bot.tree.add_command(BackupGroup())
