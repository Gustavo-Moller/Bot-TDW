"""
Modelos de dados para configuraÃ§Ã£o de guilds.

Define a estrutura de dados da configuraÃ§Ã£o persistida no banco de dados SQLite.
"""

from dataclasses import dataclass, field
from typing import Any

DEFAULT_ENABLED_MODULES = ["moderation", "welcome", "logs", "utilities"]
"""MÃ³dulos habilitados por padrÃ£o em nova guild."""


@dataclass
class GuildConfig:
    """
    ConfiguraÃ§Ã£o persistida de uma guild (servidor Discord).
    
    Armazena preferÃªncias, IDs de canais, cargos, limites e features por guild.
    Sincronizado com banco de dados SQLite.
    """

    # ========================================================================
    # IdentificaÃ§Ã£o
    # ========================================================================

    guild_id: int
    """ID da guild (servidor Discord)."""

    # ========================================================================
    # BÃ¡sico
    # ========================================================================

    prefix: str = "!"
    """Prefixo de comandos customizado."""

    language: str = "pt-BR"
    """Idioma da guild."""

    default_embed_color: str = "#5865f2"
    """Cor hexadecimal padrão para embeds do bot."""

    # ========================================================================
    # Canais Principais
    # ========================================================================

    log_channel_id: int = 0
    """Canal centralizado para logs (se vazio, usa categoria)."""

    command_channel_id: int = 0
    """Canal onde comandos devem ser executados."""

    welcome_channel_id: int = 0
    """Canal de boas-vindas."""

    # ========================================================================
    # Canais de Embeds (Community)
    # ========================================================================

    rules_channel_id: int = 0
    """Canal de regras."""

    rules_embed_text: str = ""
    """Texto do embed de regras."""

    rules_embed_image_url: str = ""
    """URL da imagem do embed de regras."""

    booster_channel_id: int = 0
    """Canal de boosters."""

    booster_embed_text: str = ""
    """Texto do embed de boosters."""

    booster_embed_image_url: str = ""
    """URL da imagem do embed de boosters."""

    influencer_channel_id: int = 0
    """Canal de influencers."""

    influencer_embed_text: str = ""
    """Texto do embed de influenciadores."""

    influencer_embed_image_url: str = ""
    """URL da imagem do embed de influenciadores."""

    notifications_channel_id: int = 0
    """Canal de notificaÃ§Ãµes."""

    notifications_role_id: int = 0
    """Cargo para notificaÃ§Ãµes."""

    notifications_embed_text: str = ""
    """Texto do embed de notificaÃ§Ãµes."""

    notifications_embed_image_url: str = ""
    """URL da imagem do embed de notificaÃ§Ãµes."""

    # ========================================================================
    # Cargos de PuniÃ§Ã£o
    # ========================================================================

    castigo_role_id: int = 0
    """Cargo de castigo (sem escrever nem falar)."""

    muted_role_id: int = 0
    """Cargo de mute (apenas sem falar)."""

    # ========================================================================
    # VIP System
    # ========================================================================

    vip_role_ids: list[int] = field(default_factory=list)
    """IDs dos cargos VIP."""

    vip_settings: dict[str, Any] = field(default_factory=dict)
    """ConfiguraÃ§Ãµes customizadas do VIP."""

    shawty_role_id: int = 0
    """ID do cargo VIP especial."""

    vip_call_limit: int = 1
    """Limite de calls simultÃ¢neas para VIP."""

    vip_expiry_log_channel_id: int = 0
    """Canal dedicado para logs de expiraÃ§Ã£o VIP."""

    vip_renewal_log_channel_id: int = 0
    """Canal dedicado para logs de renovaÃ§Ã£o/ativaÃ§Ã£o VIP."""

    vip_expiry_notice_days: list[int] = field(default_factory=lambda: [7, 3, 1])
    """Dias para avisos de expiraÃ§Ã£o VIP (ex.: 7, 3, 1)."""

    vip_expiry_notice_window_seconds: int = 3600
    """Janela para disparo de aviso de expiraÃ§Ã£o VIP."""

    # ========================================================================
    # AdministraÃ§Ã£o & PermissÃµes
    # ========================================================================

    admin_user_ids: list[int] = field(default_factory=list)
    """User IDs com permissÃ£o de admin."""

    admin_role_ids: list[int] = field(default_factory=list)
    """Role IDs considerados admins."""

    enabled_modules: list[str] = field(
        default_factory=lambda: list(DEFAULT_ENABLED_MODULES)
    )
    """MÃ³dulos ativados (moderation, welcome, logs, utilities)."""

    command_role_ids: dict[str, list[int]] = field(default_factory=dict)
    """RestriÃ§Ãµes de cargo por comando (nome -> lista de role IDs)."""

    # ========================================================================
    # Boas-vindas
    # ========================================================================

    welcome_message_text: str = "Bem Vindo(a) Ã  TDW"
    """Texto da mensagem de boas-vindas."""

    welcome_message_prefix: str = ""
    """Prefixo/emoji da mensagem de boas-vindas."""

    welcome_delete_seconds: int = 15
    """Tempo para deletar mensagem de boas-vindas."""

    # ========================================================================
    # Logs - ConfiguraÃ§Ã£o Geral
    # ========================================================================

    log_category_id: int = 0
    """Categoria onde logs sÃ£o criados."""

    command_delete_seconds: int = 15
    """Tempo para deletar confirmaÃ§Ã£o de comando."""

    # ========================================================================
    # Logs - Cache & Timing
    # ========================================================================

    invites_fetch_cooldown_seconds: int = 15
    """Cooldown para buscar convites do servidor."""

    audit_log_cache_seconds: int = 5
    """TTL do cache geral de audit log."""

    channel_audit_cache_seconds: int = 10
    """TTL do cache de audit log de canais."""

    voice_audit_delay_seconds: int = 6
    """Delay para consultar audit log de voz."""

    voice_audit_max_age_seconds: int = 20
    """Idade mÃ¡xima para eventos de audit log de voz."""

    voice_audit_strict: bool = False
    """Se True, exige correspondÃªncia strict no audit log de voz."""

    voice_audit_allow_multi_disconnect: bool = True
    """Se True, permite tratar mÃºltiplos disconnects."""

    # ========================================================================
    # Call Time & Ranking
    # ========================================================================

    voice_call_min_seconds: int = 300
    """Tempo mÃ­nimo em call para contar no ranking."""

    call_time_delete_seconds: int = 5
    """Tempo para deletar top call do usuÃ¡rio que saiu."""

    top_call_delete_seconds: int = 240
    """Tempo para deletar top 5 call em canais."""

    # ========================================================================
    # Clear/Purge
    # ========================================================================

    clear_purge_limit: int = 300
    """Limite mÃ¡ximo de mensagens por /limpar."""

    clear_purge_batch_size: int = 30
    """Tamanho do lote ao apagar mensagens."""

    clear_purge_batch_delay_seconds: int = 2
    """Delay entre lotes ao apagar mensagens."""

    # ========================================================================
    # Timeout PadrÃ£o
    # ========================================================================

    default_timeout_minutes: int = 0
    """Timeout padrÃ£o em minutos (0 = sem padrÃ£o)."""

    # ========================================================================
    # Instagram Features
    # ========================================================================

    insta_boys_channel_id: int = 0
    """Canal feed Instagram - boys."""

    insta_girls_channel_id: int = 0
    """Canal feed Instagram - girls."""

    insta_reaction_emoji_ids: list[int] = field(default_factory=list)
    """IDs de emojis para reagir em fotos Instagram."""

    insta_reaction_delay_seconds: float = 0.4
    """Delay entre post e reaÃ§Ã£o automÃ¡tica."""

    insta_reaction_min_interval_seconds: int = 10
    """Intervalo mÃ­nimo entre reaÃ§Ãµes no mesmo canal."""

    insta_reaction_cache_max: int = 2000
    """Tamanho mÃ¡ximo do cache para evitar duplicatas."""

    # ========================================================================
    # Member Topic (Contador de Membros)
    # ========================================================================

    member_topic_channel_id: int = 0
    """Canal cujo tÃ³pico mostra total de membros."""

    member_topic_template: str = "MEMBROS TDW: {count}"
    """Template do tÃ³pico com placeholder {count}."""

    member_topic_cooldown_seconds: int = 180
    """Intervalo entre atualizaÃ§Ãµes do tÃ³pico."""

    member_topic_use_emoji: bool = True
    """Se usar emojis numÃ©ricos no tÃ³pico."""

    member_topic_digit_emoji_ids: dict[str, str] = field(default_factory=dict)
    """Mapa de dÃ­gitos para IDs de emojis."""

    # ========================================================================
    # Support Tickets
    # ========================================================================

    support_form_channel_id: int = 0
    """Canal com formulÃ¡rio de suporte."""

    support_ticket_channel_id: int = 0
    """Canal base para criar tickets de suporte."""

    support_ticket_log_channel_id: int = 0
    """Canal de logs de tickets de suporte."""

    support_embed_text: str = ""
    """Texto do embed de suporte."""

    support_embed_image_url: str = ""
    """URL da imagem do embed de suporte."""
    support_embed_color: str = "#5865f2"
    """Cor hexadecimal do embed de suporte."""

    support_staff_role_ids: list[int] = field(default_factory=list)
    """Cargos com permissÃ£o para responder tickets."""

    support_types: list[str] = field(default_factory=list)
    """Tipos de suporte disponÃ­veis (Nome|DescriÃ§Ã£o)."""

    support_mention_staff: bool = True
    """Se menciona cargos de staff quando ticket for criado."""

    support_require_close_reason: bool = False
    """Se exige motivo ao fechar ticket."""

    support_lock_to_claimer: bool = False
    """Se somente staff que assumiu pode responder no ticket."""

    support_business_hours_start: str = "13:00"
    """Horario inicial de atendimento (HH:MM)."""

    support_business_hours_end: str = "23:00"
    """Horario final de atendimento (HH:MM)."""

    support_enforce_business_hours: bool = False
    """Se bloqueia abertura de ticket fora do horario definido."""

    # ========================================================================
    # Anti-Bot (Bloqueio)
    # ========================================================================

    anti_bot_enabled: bool = False
    """Se bots sao expulsos automaticamente ao entrar (exceto se adicionados por admins)."""

    # ========================================================================
    # Warn System
    # ========================================================================

    warn_limit: int = 3
    """Limite de avisos antes de punicao."""

    warn_action: str = "timeout"
    """Acao ao atingir limite: timeout, kick, ban."""

    # ========================================================================
    # Instagram Verification
    # ========================================================================

    insta_verification_form_channel_id: int = 0
    """Canal com formulÃ¡rio de verificaÃ§Ã£o Instagram."""

    insta_verification_ticket_channel_id: int = 0
    """Canal base para tickets de verificaÃ§Ã£o Instagram."""

    insta_verification_log_channel_id: int = 0
    """Canal de logs de verificaÃ§Ã£o Instagram."""

    insta_verification_business_hours_start: str = "13:00"
    """Horario inicial de atendimento da verificacao (HH:MM)."""

    insta_verification_business_hours_end: str = "23:00"
    """Horario final de atendimento da verificacao (HH:MM)."""

    insta_verification_enforce_business_hours: bool = False
    """Se bloqueia abertura de verificacao fora do horario definido."""

    insta_verification_embed_text: str = ""
    """Texto do embed de verificaÃ§Ã£o Instagram."""

    insta_verification_embed_image_url: str = ""
    """URL da imagem do embed de verificaÃ§Ã£o Instagram."""
    insta_verification_embed_color: str = "#5865f2"
    """Cor hexadecimal do embed de verificaÃ§Ã£o Instagram."""

    insta_verification_staff_role_ids: list[int] = field(default_factory=list)
    """Cargos com permissÃ£o para responder verificaÃ§Ãµes."""

    # ========================================================================
    # Anti-Spam
    # ========================================================================

    anti_spam_enabled: bool = True
    """Se anti-spam estÃ¡ ativado."""

    anti_spam_message_limit: int = 6
    """Limite de mensagens antes de trigger."""

    anti_spam_window_seconds: int = 10
    """Janela de tempo para contar mensagens."""

    anti_spam_timeout_minutes: int = 2
    """DuraÃ§Ã£o do timeout por spam."""

    anti_spam_delete_messages: bool = True
    """Se deleta mensagens de spam."""

    anti_spam_log: bool = True
    """Se loga incidents de spam."""

    anti_link_enabled: bool = False
    """Se bloqueio de links estÃ¡ ativado."""

    anti_link_delete_messages: bool = True
    """Se deleta mensagens com links bloqueados."""

    anti_link_log: bool = True
    """Se registra logs de links bloqueados."""

    anti_link_timeout_minutes: int = 0
    """Timeout em minutos por envio de link (0 = desativado)."""

    anti_link_allowed_domains: list[str] = field(default_factory=list)
    """Dominios permitidos no anti-link (whitelist)."""

    # ========================================================================
    # Anti-Crash
    # ========================================================================

    anti_crash_enabled: bool = True
    """Se anti-crash estÃ¡ ativado."""

    anti_crash_log: bool = True
    """Se loga incidents de crash."""

    # ========================================================================
    # Anti-Role Delete
    # ========================================================================

    anti_role_delete_enabled: bool = False
    """Se proteÃ§Ã£o contra exclusÃ£o de cargos estÃ¡ ativada."""

    anti_role_delete_limit: int = 3
    """Limite de deletions em janela."""

    anti_role_delete_window_minutes: int = 1
    """Janela de tempo para contar deletions."""

    anti_role_delete_log_channel_id: int = 0
    """Canal de logs para role deletes."""

    anti_role_delete_action: str = "remove_roles"
    """AÃ§Ã£o ao detectar m ultiplicaÃ§Ã£o (remove_roles)."""

    # ========================================================================
    # Anti-Kick
    # ========================================================================

    anti_kick_enabled: bool = False
    """Se proteÃ§Ã£o contra kicks em massa estÃ¡ ativada."""

    anti_kick_limit: int = 3
    """Limite de kicks em janela."""

    anti_kick_window_minutes: int = 1
    """Janela de tempo para contar kicks."""

    anti_kick_log_channel_id: int = 0
    """Canal de logs para kicks."""

    anti_kick_action: str = "remove_roles"
    """AÃ§Ã£o ao detectar kicks em massa."""

    # ========================================================================
    # Anti-Ban
    # ========================================================================

    anti_ban_enabled: bool = False
    """Se proteÃ§Ã£o contra bans em massa estÃ¡ ativada."""

    anti_ban_limit: int = 3
    """Limite de bans em janela."""

    anti_ban_window_minutes: int = 1
    """Janela de tempo para contar bans."""

    anti_ban_log_channel_id: int = 0
    """Canal de logs para bans."""

    anti_ban_action: str = "remove_roles"
    """AÃ§Ã£o ao detectar bans em massa."""

    # ========================================================================
    # Anti-Channel Delete
    # ========================================================================

    anti_channel_delete_enabled: bool = False
    """Se proteÃ§Ã£o contra exclusÃ£o de canais estÃ¡ ativada."""

    anti_channel_delete_limit: int = 3
    """Limite de deletions em janela."""

    anti_channel_delete_window_minutes: int = 1
    """Janela de tempo para contar deletions."""

    anti_channel_delete_log_channel_id: int = 0
    """Canal de logs para channel deletes."""

    anti_channel_delete_action: str = "remove_roles"
    """AÃ§Ã£o ao detectar deletions em massa de canais."""

    # ========================================================================
    # Min Account Age
    # ========================================================================

    min_account_age_enabled: bool = False
    """Se verificaÃ§Ã£o de idade de conta estÃ¡ ativada."""

    min_account_age_days: int = 0
    """Idade mÃ­nima de conta em dias."""

    # ========================================================================
    # XP System
    # ========================================================================

    xp_enabled: bool = False
    """Se sistema XP estÃ¡ ativado."""

    xp_message_points: int = 5
    """XP por mensagem individual."""

    xp_message_batch_size: int = 5
    """Quantidade de mensagens para ativar batch."""

    xp_message_batch_points: int = 10
    """XP extra por batch de mensagens."""

    xp_message_cooldown_seconds: int = 30
    """Cooldown entre XP gains de mensagem."""

    xp_voice_points_per_hour: int = 60
    """XP por hora em call."""

    # ========================================================================
    # Voice Chat Cleanup
    # ========================================================================

    voice_chat_cleanup_enabled: bool = False
    """Se limpeza automÃ¡tica de chats de voz estÃ¡ ativada."""

    voice_chat_cleanup_time: str = "03:00"
    """Hora para limpeza (HH:MM)."""

    voice_chat_cleanup_timezone: str = "America/Sao_Paulo"
    """Timezone para agendamento."""

    # ========================================================================
    # Sugestões
    # ========================================================================

    suggestion_channel_id: int = 0
    """Canal para envio de sugestões."""

    migration_channel_id: int = 0
    migration_log_channel_id: int = 0

    # ========================================================================
    # Slash Commands
    # ========================================================================

    slash_enabled_commands: list[str] = field(default_factory=list)
    """Comandos slash ativados (demais ficam apenas em prefixo)."""
