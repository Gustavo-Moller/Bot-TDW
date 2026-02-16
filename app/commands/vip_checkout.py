import io
from decimal import Decimal

import discord
from discord import app_commands

from app.bot_instance import bot
from app.payments import vip_checkout
from db import repositories
from db.repositories import get_guild_config

async def _resolve_available_plans(guild: discord.Guild):
    cfg = await get_guild_config(guild.id)
    vip_ids = [int(role_id) for role_id in (getattr(cfg, "vip_role_ids", []) or []) if int(role_id)]
    prices = await vip_checkout.get_role_price_map(guild.id, vip_ids)
    plans: list[tuple[discord.Role, Decimal]] = []
    for role_id in vip_ids:
        role = guild.get_role(int(role_id))
        amount = prices.get(int(role_id))
        if role is None or amount is None:
            continue
        plans.append((role, amount))
    # Ordena por valor (maior -> menor) para facilitar a escolha no painel.
    plans.sort(key=lambda item: (item[1], item[0].name.lower()), reverse=True)
    return plans


def _plan_option(role: discord.Role, amount: Decimal) -> discord.SelectOption:
    amount_txt = format(amount.quantize(Decimal("0.01")), "f").replace(".", ",")
    return discord.SelectOption(
        label=f"{role.name} - R$ {amount_txt}",
        value=str(int(role.id)),
        description=f"Comprar {role.name}",
    )


class _VipCheckoutModal(discord.ui.Modal):
    def __init__(self, role_id: int):
        super().__init__(title="Comprar VIP")
        self.role_id = int(role_id)
        self.doc = discord.ui.TextInput(label="CPF", placeholder="Somente números", max_length=18)
        self.email = discord.ui.TextInput(label="Email", placeholder="voce@email.com", max_length=120)
        self.phone = discord.ui.TextInput(label="Telefone", placeholder="DDD + número", max_length=20)
        self.name = discord.ui.TextInput(label="Nome completo", placeholder="Seu nome completo", max_length=120)
        self.coupon = discord.ui.TextInput(label="Cupom", required=False, max_length=50)
        for field in (self.doc, self.email, self.phone, self.name, self.coupon):
            self.add_item(field)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("Comando disponível apenas em servidor.", ephemeral=True)
            return
        settings = await repositories.get_vip_payment_settings(interaction.guild.id)
        allowed_channel = int(settings.get("vip_purchase_channel_id") or 0)
        if allowed_channel and int(interaction.channel_id or 0) != allowed_channel:
            await interaction.response.send_message(
                f"Use este fluxo no canal configurado: <#{allowed_channel}>.",
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await vip_checkout.create_checkout_payment(
            guild=interaction.guild,
            member=interaction.user,
            vip_role_id=self.role_id,
            payer_name=str(self.name.value or "").strip(),
            payer_email=str(self.email.value or "").strip(),
            payer_document=str(self.doc.value or "").strip(),
            payer_phone=str(self.phone.value or "").strip(),
            coupon=str(self.coupon.value or "").strip(),
            source_channel_id=int(interaction.channel_id or 0),
            source_thread_id=int(interaction.channel_id if isinstance(interaction.channel, discord.Thread) else 0),
        )
        if not result.get("ok"):
            await interaction.followup.send(str(result.get("error") or "Falha ao criar cobrança Pix."), ephemeral=True)
            return
        payment = result["payment"]
        role = result["role"]
        qr_bytes = vip_checkout.decode_qr_base64(payment.get("qr_code_base64") or "")
        embed = vip_checkout._build_public_payment_embed(
            member=interaction.user,
            role=role,
            amount_brl=float(payment.get("amount_brl") or 0.0),
            expires_at=payment.get("expires_at"),
            qr_bytes=qr_bytes,
            status=str(payment.get("status") or "pending"),
        )
        if payment.get("qr_code_text"):
            embed.add_field(name="Pix copia e cola", value=f"```{str(payment.get('qr_code_text'))[:900]}```", inline=False)
        view = VipPaymentActionsView(int(payment["id"]))
        file = discord.File(io.BytesIO(qr_bytes), filename="pix_qr.png") if qr_bytes else None
        target_channel = interaction.channel
        source_channel_id = int(interaction.channel_id or 0)
        source_thread_id = int(interaction.channel_id if isinstance(interaction.channel, discord.Thread) else 0)
        if isinstance(interaction.channel, discord.TextChannel):
            thread_name = f"vip-{interaction.user.display_name}".lower().replace(" ", "-")[:80]
            try:
                thread = await interaction.channel.create_thread(
                    name=thread_name,
                    type=discord.ChannelType.private_thread,
                    auto_archive_duration=60,
                    invitable=False,
                    reason=f"Ticket de compra VIP para {interaction.user} ({interaction.user.id})",
                )
                try:
                    await thread.add_user(interaction.user)
                except (discord.Forbidden, discord.HTTPException):
                    pass
                target_channel = thread
                source_channel_id = int(interaction.channel.id)
                source_thread_id = int(thread.id)
            except (discord.Forbidden, discord.HTTPException):
                target_channel = interaction.channel
        try:
            if file:
                message = await target_channel.send(embed=embed, view=view, file=file)
            else:
                message = await target_channel.send(embed=embed, view=view)
        except (discord.Forbidden, discord.HTTPException):
            await interaction.followup.send("Cobranca criada, mas nao consegui publicar no canal.", ephemeral=True)
            return
        await repositories.update_vip_payment(
            int(payment["id"]),
            {
                "source_message_id": int(message.id),
                "source_channel_id": int(source_channel_id),
                "source_thread_id": int(source_thread_id),
            },
        )
        if source_thread_id:
            location_text = f"<#{source_thread_id}>"
            try:
                if isinstance(target_channel, discord.Thread):
                    await target_channel.send(
                        f"{interaction.user.mention} cobranca criada. Continue por aqui."
                    )
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                pass
            await interaction.followup.send(
                f"Cobranca Pix criada para {role.mention}. Acompanhe em {location_text}.\n{message.jump_url}",
                ephemeral=True,
            )
        else:
            await interaction.followup.send(
                f"Cobranca Pix criada para {role.mention}. Acompanhe no canal atual.",
                ephemeral=True,
            )


class VipPlanSelect(discord.ui.Select):
    def __init__(self, options: list[discord.SelectOption]):
        super().__init__(
            placeholder="Selecione o tipo de VIP",
            min_values=1,
            max_values=1,
            options=options[:25],
            custom_id="vip_purchase_plan_select",
        )

    async def callback(self, interaction: discord.Interaction):
        role_id = int(self.values[0])
        await interaction.response.send_modal(_VipCheckoutModal(role_id))


class VipPlanView(discord.ui.View):
    def __init__(self, options: list[discord.SelectOption], *, timeout: float | None = 180):
        super().__init__(timeout=timeout)
        self.add_item(VipPlanSelect(options))


class _VipPlanPersistentSelect(discord.ui.Select):
    """Persistent fallback handler for the static VIP purchase panel after bot restart."""

    def __init__(self):
        super().__init__(
            placeholder="Selecione o tipo de VIP",
            min_values=1,
            max_values=1,
            # Discord renders the options from the message component; this option
            # only satisfies local component construction for persistent routing.
            options=[discord.SelectOption(label="Carregando planos...", value="0")],
            custom_id="vip_purchase_plan_select",
        )

    async def callback(self, interaction: discord.Interaction):
        try:
            role_id = int((self.values or ["0"])[0])
        except (TypeError, ValueError):
            role_id = 0
        if role_id <= 0:
            await interaction.response.send_message(
                "Nao consegui identificar o plano selecionado. Tente novamente.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(_VipCheckoutModal(role_id))


class _VipPlanPersistentView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(_VipPlanPersistentSelect())


_vip_purchase_view_registered = False


def register_vip_purchase_view() -> None:
    global _vip_purchase_view_registered
    if _vip_purchase_view_registered:
        return
    bot.add_view(_VipPlanPersistentView())
    _vip_purchase_view_registered = True


def _build_purchase_panel_embed() -> discord.Embed:
    embed = discord.Embed(
        title="Comprar VIP",
        description=(
            "Escolha seu plano no menu abaixo e preencha o formulário para gerar "
            "o pagamento via Pix."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="❗ Atenção!",
        value="Preencha apenas com seus dados reais para evitar falha no pagamento.",
        inline=False,
    )
    embed.add_field(
        name="Como funciona",
        value="1) Selecione o VIP\n2) Envie os dados\n3) Pague no QR Code gerado",
        inline=False,
    )
    return embed


def _message_has_vip_panel_select(message: discord.Message) -> bool:
    for row in (message.components or []):
        for component in (getattr(row, "children", None) or []):
            if getattr(component, "custom_id", "") == "vip_purchase_plan_select":
                return True
    return False


def _message_has_components(message: discord.Message) -> bool:
    for row in (message.components or []):
        if getattr(row, "children", None):
            return True
    return False


async def _snapshot_sendable_message(message: discord.Message) -> dict | None:
    embeds = [discord.Embed.from_dict(embed.to_dict()) for embed in (message.embeds or [])]
    files_payload: list[tuple[str, bytes, bool]] = []
    for att in (message.attachments or []):
        try:
            data = await att.read()
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            return None
        if not data:
            return None
        files_payload.append((att.filename or "arquivo", data, bool(att.is_spoiler())))
    content = str(message.content or "").strip()
    if not content and not embeds and not files_payload:
        return None
    return {"content": content, "embeds": embeds, "files_payload": files_payload}


async def _send_message_snapshot(channel: discord.abc.Messageable, snapshot: dict) -> None:
    payload_files = [
        discord.File(io.BytesIO(data), filename=name, spoiler=spoiler)
        for name, data, spoiler in snapshot.get("files_payload", [])
    ]
    kwargs: dict = {}
    content = str(snapshot.get("content") or "").strip()
    embeds = list(snapshot.get("embeds") or [])
    if content:
        kwargs["content"] = content
    if embeds:
        kwargs["embeds"] = embeds
    if payload_files:
        kwargs["files"] = payload_files
    await channel.send(**kwargs)


async def ensure_static_purchase_panel(guild: discord.Guild, *, force_refresh: bool = False) -> None:
    settings = await repositories.get_vip_payment_settings(guild.id)
    if not bool(settings.get("mp_enabled")):
        return
    channel_id = int(settings.get("vip_purchase_channel_id") or 0)
    if channel_id <= 0:
        return
    channel = guild.get_channel(channel_id)
    if channel is None:
        try:
            channel = await guild.fetch_channel(channel_id)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            return
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        return
    plans = await _resolve_available_plans(guild)
    if not plans:
        return
    options = [_plan_option(role, amount) for role, amount in plans]
    embed = _build_purchase_panel_embed()
    view = VipPlanView(options, timeout=None)
    target_message: discord.Message | None = None
    tail_snapshots: list[dict] = []
    messages: list[discord.Message] = []
    try:
        async for message in channel.history(limit=100):
            messages.append(message)
    except (discord.Forbidden, discord.HTTPException):
        return
    ordered = list(reversed(messages))
    target_index = -1
    for index, message in enumerate(ordered):
        if message.author.id != bot.user.id:
            continue
        if _message_has_vip_panel_select(message):
            target_message = message
            target_index = index
            break

    if target_message is not None and not force_refresh:
        # Watcher periodico: se ja existe painel, nao reenviar para evitar churn.
        return

    if target_message is not None and target_index >= 0:
        tail_messages: list[discord.Message] = []
        for message in ordered[target_index + 1 :]:
            # So move o bloco contiguo de mensagens do proprio bot logo abaixo.
            if message.author.id != bot.user.id:
                break
            # Evita clonar mensagens com componentes desconhecidos.
            if _message_has_components(message):
                break
            snapshot = await _snapshot_sendable_message(message)
            if snapshot is None:
                break
            tail_messages.append(message)
            tail_snapshots.append(snapshot)
        for message in tail_messages:
            try:
                await message.delete()
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                pass

    try:
        if target_message is not None:
            try:
                await target_message.delete()
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                pass
        await channel.send(embed=embed, view=view)
        for snapshot in tail_snapshots:
            await _send_message_snapshot(channel, snapshot)
    except (discord.Forbidden, discord.HTTPException):
        return


class VipPaymentActionsView(discord.ui.View):
    def __init__(self, payment_id: int):
        super().__init__(timeout=900)
        self.payment_id = int(payment_id)

    async def _load_context(self, interaction: discord.Interaction):
        row = await repositories.get_vip_payment_by_id(self.payment_id)
        if row is None:
            await interaction.response.send_message("Cobrança não encontrada.", ephemeral=True)
            return None, None
        if interaction.guild is None:
            await interaction.response.send_message("Ação disponível apenas em servidor.", ephemeral=True)
            return None, None
        guild = interaction.guild
        return row, guild

    @discord.ui.button(label="Já paguei", style=discord.ButtonStyle.success)
    async def already_paid(self, interaction: discord.Interaction, _button: discord.ui.Button):
        row, guild = await self._load_context(interaction)
        if row is None:
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await vip_checkout.refresh_payment_from_gateway(guild, row, source="button_recheck")
        if not result.get("ok"):
            await interaction.followup.send(str(result.get("error") or "Falha ao validar pagamento."), ephemeral=True)
            return
        await interaction.followup.send(
            f"Status atualizado: {vip_checkout.payment_status_label_pt(str(result.get('status') or 'pending'))}.",
            ephemeral=True,
        )

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.danger)
    async def cancel_payment(self, interaction: discord.Interaction, _button: discord.ui.Button):
        row, guild = await self._load_context(interaction)
        if row is None:
            return
        status = str(row.get("status") or "")
        if status in vip_checkout.PAYMENT_STATUS_FINAL:
            if status.lower() in {"cancelled", "expired"}:
                await vip_checkout.close_payment_context(guild, row, reason=status.lower())
            await interaction.response.send_message(
                f"Esse pedido já está finalizado ({vip_checkout.payment_status_label_pt(status)}).",
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await vip_checkout.apply_status_effects(guild, row, new_status="cancelled", source="button_cancel")
        if not result.get("ok"):
            await interaction.followup.send(str(result.get("error") or "Falha ao cancelar cobrança."), ephemeral=True)
            return
        await interaction.followup.send("Cobranca cancelada e topico encerrado.", ephemeral=True)


@bot.tree.command(name="comprarvip", description="Comprar VIP via Pix (Mercado Pago)")
async def comprarvip(interaction: discord.Interaction):
    if interaction.guild is None or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message("Comando disponível apenas em servidor.", ephemeral=True)
        return
    settings = await repositories.get_vip_payment_settings(interaction.guild.id)
    if not bool(settings.get("mp_enabled")):
        await interaction.response.send_message("Compra VIP está desativada no painel.", ephemeral=True)
        return
    allowed_channel = int(settings.get("vip_purchase_channel_id") or 0)
    if allowed_channel and int(interaction.channel_id or 0) != allowed_channel:
        await interaction.response.send_message(
            f"Use este comando no canal configurado: <#{allowed_channel}>.",
            ephemeral=True,
        )
        return
    plans = await _resolve_available_plans(interaction.guild)
    if not plans:
        await interaction.response.send_message("Nenhum plano VIP com preço configurado.", ephemeral=True)
        return
    options = [_plan_option(role, amount) for role, amount in plans]
    embed = _build_purchase_panel_embed()
    await interaction.response.send_message(embed=embed, view=VipPlanView(options), ephemeral=True)
