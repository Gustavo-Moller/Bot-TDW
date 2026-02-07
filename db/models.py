"""
Modelos de dados para configuração de guilds.

Define a estrutura de dados da configuração persistida no banco de dados SQLite.
"""

from dataclasses import dataclass, field
from typing import Any

DEFAULT_ENABLED_MODULES = ["moderation", "welcome", "logs", "utilities"]
"""Módulos habilitados por padrão em nova guild."""


@dataclass
class GuildConfig:
    """
    Configuração persistida de uma guild (servidor Discord).
    
    Armazena preferências, IDs de canais, cargos, limites e features por guild.
    Sincronizado com banco de dados SQLite.
    """

    # ========================================================================
    # Identificação
    # ========================================================================

    guild_id: int
    """ID da guild (servidor Discord)."""

    # ========================================================================
    # Básico
    # ========================================================================

    prefix: str = "!"
    """Prefixo de comandos customizado."""

    language: str = "pt-BR"
    """Idioma da guild."""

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
    """Canal de notificações."""

    notifications_role_id: int = 0
    """Cargo para notificações."""

    notifications_embed_text: str = ""
    """Texto do embed de notificações."""

    notifications_embed_image_url: str = ""
    """URL da imagem do embed de notificações."""

    # ========================================================================
    # Cargos de Punição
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
    """Configurações customizadas do VIP."""

    shawty_role_id: int = 0
    """ID do cargo VIP especial."""

    vip_call_limit: int = 1
    """Limite de calls simultâneas para VIP."""

    # ========================================================================
    # Administração & Permissões
    # ========================================================================

    admin_user_ids: list[int] = field(default_factory=list)
    """User IDs com permissão de admin."""

    admin_role_ids: list[int] = field(default_factory=list)
    """Role IDs considerados admins."""

    enabled_modules: list[str] = field(
        default_factory=lambda: list(DEFAULT_ENABLED_MODULES)
    )
    """Módulos ativados (moderation, welcome, logs, utilities)."""

    command_role_ids: dict[str, list[int]] = field(default_factory=dict)
    """Restrições de cargo por comando (nome -> lista de role IDs)."""

    # ========================================================================
    # Boas-vindas
    # ========================================================================

    welcome_message_text: str = "Bem Vindo(a) à TDW"
    """Texto da mensagem de boas-vindas."""

    welcome_message_prefix: str = ""
    """Prefixo/emoji da mensagem de boas-vindas."""

    welcome_delete_seconds: int = 15
    """Tempo para deletar mensagem de boas-vindas."""

    # ========================================================================
    # Logs - Configuração Geral
    # ========================================================================

    log_category_id: int = 0
    """Categoria onde logs são criados."""

    command_delete_seconds: int = 15
    """Tempo para deletar confirmação de comando."""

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
    """Idade máxima para eventos de audit log de voz."""

    voice_audit_strict: bool = False
    """Se True, exige correspondência strict no audit log de voz."""

    voice_audit_allow_multi_disconnect: bool = True
    """Se True, permite tratar múltiplos disconnects."""

    # ========================================================================
    # Call Time & Ranking
    # ========================================================================

    voice_call_min_seconds: int = 300
    """Tempo mínimo em call para contar no ranking."""

    call_time_delete_seconds: int = 5
    """Tempo para deletar top call do usuário que saiu."""

    top_call_delete_seconds: int = 240
    """Tempo para deletar top 5 call em canais."""

    # ========================================================================
    # Clear/Purge
    # ========================================================================

    clear_purge_limit: int = 300
    """Limite máximo de mensagens por /limpar."""

    clear_purge_batch_size: int = 30
    """Tamanho do lote ao apagar mensagens."""

    clear_purge_batch_delay_seconds: int = 2
    """Delay entre lotes ao apagar mensagens."""

    # ========================================================================
    # Timeout Padrão
    # ========================================================================

    default_timeout_minutes: int = 0
    """Timeout padrão em minutos (0 = sem padrão)."""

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
    """Delay entre post e reação automática."""

    insta_reaction_min_interval_seconds: int = 10
    """Intervalo mínimo entre reações no mesmo canal."""

    insta_reaction_cache_max: int = 2000
    """Tamanho máximo do cache para evitar duplicatas."""

    # ========================================================================
    # Member Topic (Contador de Membros)
    # ========================================================================

    member_topic_channel_id: int = 0
    """Canal cujo tópico mostra total de membros."""

    member_topic_template: str = "MEMBROS TDW: {count}"
    """Template do tópico com placeholder {count}."""

    member_topic_cooldown_seconds: int = 180
    """Intervalo entre atualizações do tópico."""

    member_topic_use_emoji: bool = True
    """Se usar emojis numéricos no tópico."""

    member_topic_digit_emoji_ids: dict[str, str] = field(default_factory=dict)
    """Mapa de dígitos para IDs de emojis."""

    # ========================================================================
    # Support Tickets
    # ========================================================================

    support_form_channel_id: int = 0
    """Canal com formulário de suporte."""

    support_ticket_channel_id: int = 0
    """Canal base para criar tickets de suporte."""

    support_ticket_log_channel_id: int = 0
    """Canal de logs de tickets de suporte."""

    support_embed_text: str = ""
    """Texto do embed de suporte."""

    support_embed_image_url: str = ""
    """URL da imagem do embed de suporte."""

    support_staff_role_ids: list[int] = field(default_factory=list)
    """Cargos com permissão para responder tickets."""

    support_types: list[str] = field(default_factory=list)
    """Tipos de suporte disponíveis (Nome|Descrição)."""

    # ========================================================================
    # Instagram Verification
    # ========================================================================

    insta_verification_form_channel_id: int = 0
    """Canal com formulário de verificação Instagram."""

    insta_verification_ticket_channel_id: int = 0
    """Canal base para tickets de verificação Instagram."""

    insta_verification_log_channel_id: int = 0
    """Canal de logs de verificação Instagram."""

    insta_verification_embed_text: str = ""
    """Texto do embed de verificação Instagram."""

    insta_verification_embed_image_url: str = ""
    """URL da imagem do embed de verificação Instagram."""

    insta_verification_staff_role_ids: list[int] = field(default_factory=list)
    """Cargos com permissão para responder verificações."""

    # ========================================================================
    # Anti-Spam
    # ========================================================================

    anti_spam_enabled: bool = True
    """Se anti-spam está ativado."""

    anti_spam_message_limit: int = 6
    """Limite de mensagens antes de trigger."""

    anti_spam_window_seconds: int = 10
    """Janela de tempo para contar mensagens."""

    anti_spam_timeout_minutes: int = 2
    """Duração do timeout por spam."""

    anti_spam_delete_messages: bool = True
    """Se deleta mensagens de spam."""

    anti_spam_log: bool = True
    """Se loga incidents de spam."""

    anti_link_enabled: bool = False
    """Se bloqueio de links está ativado."""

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
    """Se anti-crash está ativado."""

    anti_crash_log: bool = True
    """Se loga incidents de crash."""

    # ========================================================================
    # Anti-Role Delete
    # ========================================================================

    anti_role_delete_enabled: bool = False
    """Se proteção contra exclusão de cargos está ativada."""

    anti_role_delete_limit: int = 3
    """Limite de deletions em janela."""

    anti_role_delete_window_minutes: int = 1
    """Janela de tempo para contar deletions."""

    anti_role_delete_log_channel_id: int = 0
    """Canal de logs para role deletes."""

    anti_role_delete_action: str = "remove_roles"
    """Ação ao detectar m ultiplicação (remove_roles)."""

    # ========================================================================
    # Anti-Kick
    # ========================================================================

    anti_kick_enabled: bool = False
    """Se proteção contra kicks em massa está ativada."""

    anti_kick_limit: int = 3
    """Limite de kicks em janela."""

    anti_kick_window_minutes: int = 1
    """Janela de tempo para contar kicks."""

    anti_kick_log_channel_id: int = 0
    """Canal de logs para kicks."""

    anti_kick_action: str = "remove_roles"
    """Ação ao detectar kicks em massa."""

    # ========================================================================
    # Anti-Ban
    # ========================================================================

    anti_ban_enabled: bool = False
    """Se proteção contra bans em massa está ativada."""

    anti_ban_limit: int = 3
    """Limite de bans em janela."""

    anti_ban_window_minutes: int = 1
    """Janela de tempo para contar bans."""

    anti_ban_log_channel_id: int = 0
    """Canal de logs para bans."""

    anti_ban_action: str = "remove_roles"
    """Ação ao detectar bans em massa."""

    # ========================================================================
    # Anti-Channel Delete
    # ========================================================================

    anti_channel_delete_enabled: bool = False
    """Se proteção contra exclusão de canais está ativada."""

    anti_channel_delete_limit: int = 3
    """Limite de deletions em janela."""

    anti_channel_delete_window_minutes: int = 1
    """Janela de tempo para contar deletions."""

    anti_channel_delete_log_channel_id: int = 0
    """Canal de logs para channel deletes."""

    anti_channel_delete_action: str = "remove_roles"
    """Ação ao detectar deletions em massa de canais."""

    # ========================================================================
    # Min Account Age
    # ========================================================================

    min_account_age_enabled: bool = False
    """Se verificação de idade de conta está ativada."""

    min_account_age_days: int = 0
    """Idade mínima de conta em dias."""

    # ========================================================================
    # XP System
    # ========================================================================

    xp_enabled: bool = False
    """Se sistema XP está ativado."""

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
    """Se limpeza automática de chats de voz está ativada."""

    voice_chat_cleanup_time: str = "03:00"
    """Hora para limpeza (HH:MM)."""

    voice_chat_cleanup_timezone: str = "America/Sao_Paulo"
    """Timezone para agendamento."""

    # ========================================================================
    # Slash Commands
    # ========================================================================

    slash_enabled_commands: list[str] = field(default_factory=list)
    """Comandos slash ativados (demais ficam apenas em prefixo)."""
