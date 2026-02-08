import discord
from discord import app_commands

from db import repositories
from app.bot_instance import bot
from db.repositories import get_guild_config


def _get_vip_role(member: discord.Member, guild_config) -> discord.Role | None:
    vip_ids = set(getattr(guild_config, "vip_role_ids", []) or [])
    if not vip_ids:
        return None
    for role in sorted(member.roles, key=lambda r: r.position, reverse=True):
        if role.id in vip_ids:
            return role
    return None


def _get_vip_settings(guild_config, role_id: int) -> dict:
    settings = getattr(guild_config, "vip_settings", {}) or {}
    return settings.get(str(role_id), {}) if isinstance(settings, dict) else {}


def _parse_color(raw: str) -> discord.Color | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.startswith("#"):
        text = text[1:]
    if len(text) != 6:
        return None
    try:
        value = int(text, 16)
    except ValueError:
        return None
    return discord.Color(value)


def _safe_channel_name(raw: str) -> str:
    name = str(raw or "").strip()
    if not name:
        return ""
    clean = []
    for ch in name:
        if ch.isalnum() or ch in {"-", "_", " "}:
            clean.append(ch)
    value = "".join(clean).strip()
    value = " ".join(value.split())
    return value[:80]


def _is_admin_member(member: discord.Member) -> bool:
    if member.guild.owner_id == member.id:
        return True
    if member.guild_permissions.administrator:
        return True
    return any(role.permissions.administrator for role in member.roles)


async def _ensure_vip(interaction: discord.Interaction) -> tuple[discord.Member | None, discord.Role | None, object | None]:
    if interaction.guild is None or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message(
            "Comando disponível apenas em servidor.", ephemeral=True
        )
        return None, None, None
    guild_config = await get_guild_config(interaction.guild.id)
    vip_role = _get_vip_role(interaction.user, guild_config)
    if vip_role is None:
        await interaction.response.send_message(
            "Você não possui um cargo VIP configurado.", ephemeral=True
        )
        return None, None, None
    return interaction.user, vip_role, guild_config


async def _prune_shawty_assignments(
    guild: discord.Guild, owner_id: int, shawty_role: discord.Role
):
    targets = await repositories.list_shawty_targets(guild.id, owner_id)
    for target_id in targets:
        member = guild.get_member(int(target_id))
        if member is None or shawty_role not in member.roles:
            await repositories.remove_shawty_target(guild.id, owner_id, int(target_id))


class _VipCallModal(discord.ui.Modal):
    def __init__(self, owner_id: int):
        super().__init__(title="Criar call VIP")
        self.owner_id = owner_id
        self.name_field = discord.ui.TextInput(
            label="Nome da call",
            placeholder="Ex: Call Driller",
            max_length=80,
        )
        self.limit_field = discord.ui.TextInput(
            label="Limite de pessoas (opcional)",
            placeholder="Deixe vazio para ilimitado",
            required=False,
            max_length=3,
        )
        self.add_item(self.name_field)
        self.add_item(self.limit_field)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return
        member, vip_role, guild_config = await _ensure_vip(interaction)
        if not member:
            return
        limit_raw = str(self.limit_field.value or "").strip()
        if limit_raw:
            if not limit_raw.isdigit():
                await interaction.response.send_message(
                    "Limite de pessoas inválido.", ephemeral=True
                )
                return
            user_limit = int(limit_raw)
            if user_limit < 0 or user_limit > 99:
                await interaction.response.send_message(
                    "Limite de pessoas deve ser entre 0 e 99.", ephemeral=True
                )
                return
        else:
            user_limit = 0
        role_id = await repositories.get_vip_custom_role(interaction.guild.id, member.id)
        role = interaction.guild.get_role(role_id) if role_id else None
        if role is None:
            await interaction.response.send_message(
                "Crie seu cargo VIP antes de criar a call.", ephemeral=True
            )
            return
        settings = _get_vip_settings(guild_config, vip_role.id)
        category_id = int(settings.get("call_category_id", 0) or 0)
        if category_id <= 0:
            await interaction.response.send_message(
                "Categoria da call não configurada para seu VIP.", ephemeral=True
            )
            return
        category = interaction.guild.get_channel(category_id)
        if not isinstance(category, discord.CategoryChannel):
            await interaction.response.send_message(
                "Categoria da call inválida.", ephemeral=True
            )
            return
        call_limit = int(getattr(guild_config, "vip_call_limit", 1) or 1)
        existing_id = await repositories.get_vip_call(interaction.guild.id, member.id)
        if existing_id:
            channel = interaction.guild.get_channel(existing_id)
            if isinstance(channel, discord.VoiceChannel):
                name = _safe_channel_name(self.name_field.value)
                if not name:
                    await interaction.response.send_message(
                        "Nome da call inválido.", ephemeral=True
                    )
                    return
                me = interaction.guild.me
                if me:
                    channel_perms = channel.permissions_for(me)
                    if not channel_perms.manage_channels:
                        await interaction.response.send_message(
                            "Bot sem permissão para editar a call.", ephemeral=True
                        )
                        return
                overwrites = {
                    interaction.guild.default_role: discord.PermissionOverwrite(
                        view_channel=False, connect=False
                    ),
                    role: discord.PermissionOverwrite(
                        view_channel=True, connect=True, speak=True
                    ),
                }
                if me:
                    overwrites[me] = discord.PermissionOverwrite(
                        view_channel=True,
                        connect=True,
                        manage_channels=True,
                        move_members=True,
                    )
                await interaction.response.defer(ephemeral=True)
                try:
                    await channel.edit(
                        name=name,
                        category=category,
                        overwrites=overwrites,
                        user_limit=user_limit,
                        reason=f"Call VIP renomeada por {member} ({member.id})",
                    )
                except discord.Forbidden:
                    await interaction.followup.send(
                        "Sem permissão para editar a call.", ephemeral=True
                    )
                    return
                except discord.HTTPException:
                    await interaction.followup.send(
                        "Não foi possível atualizar a call.", ephemeral=True
                    )
                    return
                await interaction.followup.send(
                    f"Call atualizada: {channel.mention} (pode levar alguns segundos).",
                    ephemeral=True,
                )
                return
            await repositories.clear_vip_call(interaction.guild.id, member.id)
        if call_limit <= 0:
            await interaction.response.send_message(
                "Limite de calls desativado no servidor.", ephemeral=True
            )
            return
        name = _safe_channel_name(self.name_field.value)
        if not name:
            await interaction.response.send_message(
                "Nome da call inválido.", ephemeral=True
            )
            return
        me = interaction.guild.me
        if me:
            perms = category.permissions_for(me)
            if not perms.manage_channels:
                await interaction.response.send_message(
                    "Bot sem permissão para criar canais.", ephemeral=True
                )
                return
        await interaction.response.defer(ephemeral=True)
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(
                view_channel=False, connect=False
            ),
            role: discord.PermissionOverwrite(
                view_channel=True, connect=True, speak=True
            ),
        }
        if me:
            overwrites[me] = discord.PermissionOverwrite(
                view_channel=True, connect=True, manage_channels=True, move_members=True
            )
        channel = await interaction.guild.create_voice_channel(
            name=name,
            category=category,
            overwrites=overwrites,
            user_limit=user_limit,
            reason=f"Call VIP criada por {member} ({member.id})",
        )
        await repositories.upsert_vip_call(interaction.guild.id, member.id, channel.id)
        await interaction.followup.send(
            f"Call criada: {channel.mention}", ephemeral=True
        )


class _VipRoleModal(discord.ui.Modal):
    def __init__(self, owner_id: int):
        super().__init__(title="Criar/editar cargo VIP")
        self.owner_id = owner_id
        self.name_field = discord.ui.TextInput(
            label="Nome do cargo",
            placeholder="Ex: Vip Driller",
            max_length=80,
            required=False,
        )
        self.color_field = discord.ui.TextInput(
            label="Cor (HEX)",
            placeholder="#ff0066",
            required=False,
            max_length=7,
        )
        self.add_item(self.name_field)
        self.add_item(self.color_field)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return
        member, vip_role, guild_config = await _ensure_vip(interaction)
        if not member:
            return
        me = interaction.guild.me
        if not me or not me.guild_permissions.manage_roles:
            await interaction.response.send_message(
                "Bot sem permissão para gerenciar cargos.", ephemeral=True
            )
            return
        color = _parse_color(self.color_field.value)
        existing_id = await repositories.get_vip_custom_role(interaction.guild.id, member.id)
        role = interaction.guild.get_role(existing_id) if existing_id else None
        role_name = str(self.name_field.value or "").strip()
        if not role_name:
            if role is None:
                await interaction.response.send_message(
                    "Informe o nome para criar seu cargo.", ephemeral=True
                )
                return
            role_name = role.name
        try:
            if role:
                await role.edit(
                    name=role_name,
                    color=color or role.color,
                    reason=f"Cargo VIP editado por {member} ({member.id})",
                )
            else:
                role = await interaction.guild.create_role(
                    name=role_name,
                    color=color or discord.Color.default(),
                    reason=f"Cargo VIP criado por {member} ({member.id})",
                )
                await repositories.upsert_vip_custom_role(interaction.guild.id, member.id, role.id)
            if role not in member.roles:
                await member.add_roles(
                    role, reason=f"Cargo VIP aplicado ao dono {member} ({member.id})"
                )
        except discord.Forbidden:
            await interaction.response.send_message(
                "Sem permissão para criar/editar cargos.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Cargo configurado: {role.mention}", ephemeral=True
        )


class _VipAssignRoleView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=120)
        self.owner_id = owner_id
        self.add_item(_VipAssignUserSelect(owner_id))


class _VipAssignUserSelect(discord.ui.UserSelect):
    def __init__(self, owner_id: int):
        super().__init__(
            placeholder="Selecione quem vai receber seu cargo",
            min_values=1,
            max_values=1,
        )
        self.owner_id = owner_id

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return
        member, vip_role, guild_config = await _ensure_vip(interaction)
        if not member:
            return
        target = self.values[0] if self.values else None
        if not isinstance(target, discord.Member):
            await interaction.response.send_message(
                "Usuário inválido.", ephemeral=True
            )
            return
        if _is_admin_member(target):
            await interaction.response.send_message(
                "Não é permitido aplicar cargo VIP em quem possui Administrador.",
                ephemeral=True,
            )
            return
        role_id = await repositories.get_vip_custom_role(interaction.guild.id, member.id)
        role = interaction.guild.get_role(role_id) if role_id else None
        if role is None:
            await interaction.response.send_message(
                "Você ainda não configurou seu cargo VIP.", ephemeral=True
            )
            return
        if role in target.roles:
            await interaction.response.send_message(
                f"{target.mention} já possui esse cargo.", ephemeral=True
            )
            return
        bot_member = interaction.guild.me
        if not bot_member or role >= bot_member.top_role:
            await interaction.response.send_message(
                "Meu cargo precisa estar acima do cargo VIP.", ephemeral=True
            )
            return
        try:
            await target.add_roles(role, reason=f"VIP setado por {member} ({member.id})")
        except discord.Forbidden:
            await interaction.response.send_message(
                "Sem permissão para aplicar o cargo.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Cargo aplicado em {target.mention}.", ephemeral=True
        )


class _VipShawtyView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=120)
        self.owner_id = owner_id
        self.add_item(_VipShawtyUserSelect(owner_id))


class _VipShawtyUserSelect(discord.ui.UserSelect):
    def __init__(self, owner_id: int):
        super().__init__(
            placeholder="Selecionar pessoa para Shawty",
            min_values=1,
            max_values=1,
        )
        self.owner_id = owner_id

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return
        member, vip_role, guild_config = await _ensure_vip(interaction)
        if not member:
            return
        settings = _get_vip_settings(guild_config, vip_role.id)
        if not settings.get("allow_shawty"):
            await interaction.response.send_message(
                "Seu VIP não permite usar Shawty.", ephemeral=True
            )
            return
        limit = int(settings.get("shawty_limit", 0) or 0)
        if limit <= 0:
            await interaction.response.send_message(
                "Limite de Shawty não configurado para seu VIP.", ephemeral=True
            )
            return
        shawty_role_id = int(getattr(guild_config, "shawty_role_id", 0) or 0)
        if not shawty_role_id:
            await interaction.response.send_message(
                "Cargo Shawty não configurado no painel.", ephemeral=True
            )
            return
        shawty_role = interaction.guild.get_role(shawty_role_id)
        if shawty_role is None:
            await interaction.response.send_message(
                "Cargo Shawty inválido.", ephemeral=True
            )
            return
        target = self.values[0] if self.values else None
        if not isinstance(target, discord.Member):
            await interaction.response.send_message("Usuário inválido.", ephemeral=True)
            return
        await _prune_shawty_assignments(interaction.guild, member.id, shawty_role)
        current_targets = await repositories.list_shawty_targets(interaction.guild.id, member.id)
        if target.id in current_targets:
            try:
                await target.remove_roles(shawty_role, reason="Shawty removido pelo VIP")
            except discord.Forbidden:
                await interaction.response.send_message(
                    "Sem permissão para remover Shawty.", ephemeral=True
                )
                return
            await repositories.remove_shawty_target(interaction.guild.id, member.id, target.id)
            await interaction.response.send_message(
                f"Shawty removido de {target.mention}.", ephemeral=True
            )
            return
        if _is_admin_member(target):
            await interaction.response.send_message(
                "Não é permitido aplicar Shawty em quem possui Administrador.",
                ephemeral=True,
            )
            return
        if len(current_targets) >= limit:
            await interaction.response.send_message(
                f"Você já atingiu o limite de Shawty ({limit}).", ephemeral=True
            )
            return
        bot_member = interaction.guild.me
        if not bot_member or shawty_role >= bot_member.top_role:
            await interaction.response.send_message(
                "Meu cargo precisa estar acima do cargo Shawty.", ephemeral=True
            )
            return
        try:
            await target.add_roles(shawty_role, reason="Shawty aplicado pelo VIP")
        except discord.Forbidden:
            await interaction.response.send_message(
                "Sem permissão para aplicar Shawty.", ephemeral=True
            )
            return
        await repositories.add_shawty_target(interaction.guild.id, member.id, target.id)
        await interaction.response.send_message(
            f"Shawty aplicado em {target.mention}.", ephemeral=True
        )


class _VipRemoveRoleView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=120)
        self.owner_id = owner_id
        self.add_item(_VipRemoveUserSelect(owner_id))


class _VipRemoveUserSelect(discord.ui.UserSelect):
    def __init__(self, owner_id: int):
        super().__init__(
            placeholder="Selecione quem vai perder seu cargo",
            min_values=1,
            max_values=1,
        )
        self.owner_id = owner_id

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return
        member, _vip_role, _guild_config = await _ensure_vip(interaction)
        if not member:
            return
        target = self.values[0] if self.values else None
        if not isinstance(target, discord.Member):
            await interaction.response.send_message(
                "Usuário inválido.", ephemeral=True
            )
            return
        if target.id == member.id:
            existing_call = await repositories.get_vip_call(interaction.guild.id, member.id)
            if existing_call:
                await interaction.response.send_message(
                    "Você não pode remover seu próprio cargo enquanto tiver uma call VIP.",
                    ephemeral=True,
                )
                return
        role_id = await repositories.get_vip_custom_role(interaction.guild.id, member.id)
        role = interaction.guild.get_role(role_id) if role_id else None
        if role is None:
            await interaction.response.send_message(
                "Você ainda não configurou seu cargo VIP.", ephemeral=True
            )
            return
        if role not in target.roles:
            await interaction.response.send_message(
                f"{target.mention} não possui esse cargo.", ephemeral=True
            )
            return
        try:
            await target.remove_roles(role, reason=f"VIP removido por {member} ({member.id})")
        except discord.Forbidden:
            await interaction.response.send_message(
                "Sem permissão para remover o cargo.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Cargo removido de {target.mention}.", ephemeral=True
        )


class _VipListRoleHoldersButton(discord.ui.Button):
    def __init__(self, owner_id: int):
        super().__init__(label="📋 Ver membros", style=discord.ButtonStyle.secondary)
        self.owner_id = owner_id

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return
        member, _vip_role, _guild_config = await _ensure_vip(interaction)
        if not member:
            return
        role_id = await repositories.get_vip_custom_role(interaction.guild.id, member.id)
        role = interaction.guild.get_role(role_id) if role_id else None
        if role is None:
            await interaction.response.send_message(
                "Você ainda não configurou seu cargo VIP.", ephemeral=True
            )
            return
        holders = [m.mention for m in role.members[:30]]
        if not holders:
            await interaction.response.send_message(
                "Ninguém possui esse cargo.", ephemeral=True
            )
            return
        total_holders = len(role.members)
        overflow = total_holders - len(holders)
        description = " ".join(holders)
        if overflow > 0:
            description = f"{description}\n+{overflow} membro(s) não exibido(s)."
        embed = discord.Embed(
            title="Membros com seu cargo",
            description=description,
            color=discord.Color.blurple(),
        )
        embed.add_field(name="Cargo", value=role.mention, inline=True)
        embed.add_field(name="Total", value=str(total_holders), inline=True)
        await interaction.response.send_message(
            embed=embed,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )


class NectarVipView(discord.ui.View):
    def __init__(self, owner_id: int, allow_shawty: bool):
        super().__init__(timeout=180)
        self.owner_id = owner_id
        if allow_shawty:
            self.add_item(_VipShawtyButton(owner_id))
        self.add_item(_VipListRoleHoldersButton(owner_id))

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="🎙️ Call VIP", style=discord.ButtonStyle.primary)
    async def create_call(self, interaction: discord.Interaction, _button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(_VipCallModal(self.owner_id))

    @discord.ui.button(label="🎨 Meu cargo", style=discord.ButtonStyle.secondary)
    async def create_role(self, interaction: discord.Interaction, _button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(_VipRoleModal(self.owner_id))

    @discord.ui.button(label="✅ Dar cargo", style=discord.ButtonStyle.success)
    async def apply_role(self, interaction: discord.Interaction, _button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_message(
            "Escolha o usuário para receber seu cargo:",
            view=_VipAssignRoleView(self.owner_id),
            ephemeral=True,
        )

    @discord.ui.button(label="🧹 Remover cargo", style=discord.ButtonStyle.danger)
    async def remove_role(self, interaction: discord.Interaction, _button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_message(
            "Escolha o usuário para remover seu cargo:",
            view=_VipRemoveRoleView(self.owner_id),
            ephemeral=True,
        )

class _VipShawtyButton(discord.ui.Button):
    def __init__(self, owner_id: int):
        super().__init__(label="💚 Shawty", style=discord.ButtonStyle.primary)
        self.owner_id = owner_id

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ação inválida.", ephemeral=True)
            return
        await interaction.response.send_message(
            "Selecione a pessoa para aplicar/remover Shawty:",
            view=_VipShawtyView(self.owner_id),
            ephemeral=True,
        )


@bot.tree.command(name="nectarvip", description="Painel VIP para calls e cargos")
async def nectarvip(interaction: discord.Interaction):
    member, vip_role, guild_config = await _ensure_vip(interaction)
    if not member:
        return
    settings = _get_vip_settings(guild_config, vip_role.id)
    allow_shawty = bool(settings.get("allow_shawty")) and int(
        settings.get("shawty_limit", 0) or 0
    ) > 0
    embed = discord.Embed(
        title="Painel VIP",
        description=(
            "**Passo a passo**\n"
            "1) **Meu cargo**: crie/edite o seu cargo VIP.\n"
            "2) **Call VIP**: crie ou renomeie sua call.\n"
            "3) **Dar/Remover cargo**: gerencie quem recebe seu cargo.\n"
            "4) **Shawty**: disponível apenas se seu VIP permitir.\n"
        ),
        color=discord.Color.gold(),
    )
    embed.add_field(name="Seu VIP", value=vip_role.mention, inline=False)
    await interaction.response.send_message(
        embed=embed,
        view=NectarVipView(member.id, allow_shawty),
        ephemeral=True,
    )
