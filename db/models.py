from dataclasses import dataclass, field

DEFAULT_ENABLED_MODULES = ["moderation", "welcome", "logs", "utilities"]


@dataclass
class GuildConfig:
    guild_id: int
    prefix: str = "!"
    language: str = "pt-BR"
    log_channel_id: int = 0
    command_channel_id: int = 0
    welcome_channel_id: int = 0
    rules_channel_id: int = 0
    booster_channel_id: int = 0
    influencer_channel_id: int = 0
    notifications_channel_id: int = 0
    notifications_role_id: int = 0
    rules_embed_text: str = ""
    rules_embed_image_url: str = ""
    booster_embed_text: str = ""
    booster_embed_image_url: str = ""
    influencer_embed_text: str = ""
    influencer_embed_image_url: str = ""
    notifications_embed_text: str = ""
    notifications_embed_image_url: str = ""
    castigo_role_id: int = 0
    muted_role_id: int = 0
    log_category_id: int = 0
    welcome_delete_seconds: int = 15
    command_delete_seconds: int = 15
    default_timeout_minutes: int = 0
    admin_user_ids: list[int] = field(default_factory=list)
    admin_role_ids: list[int] = field(default_factory=list)
    enabled_modules: list[str] = field(default_factory=lambda: list(DEFAULT_ENABLED_MODULES))
    welcome_message_text: str = "Bem Vindo(a) a TDW"
    welcome_message_prefix: str = ""
    invites_fetch_cooldown_seconds: int = 15
    audit_log_cache_seconds: int = 5
    channel_audit_cache_seconds: int = 10
    voice_audit_delay_seconds: int = 6
    voice_audit_max_age_seconds: int = 20
    voice_audit_strict: bool = False
    voice_audit_allow_multi_disconnect: bool = True
    voice_call_min_seconds: int = 300
    clear_purge_limit: int = 300
    clear_purge_batch_size: int = 30
    clear_purge_batch_delay_seconds: int = 2
    call_time_delete_seconds: int = 5
    top_call_delete_seconds: int = 240
    insta_boys_channel_id: int = 0
    insta_girls_channel_id: int = 0
    insta_reaction_emoji_ids: list[int] = field(default_factory=list)
    insta_reaction_delay_seconds: float = 0.4
    insta_reaction_min_interval_seconds: int = 10
    insta_reaction_cache_max: int = 2000
    member_topic_channel_id: int = 0
    member_topic_template: str = "MEMBROS TDW: {count}"
    member_topic_cooldown_seconds: int = 180
    member_topic_use_emoji: bool = True
    member_topic_digit_emoji_ids: dict[str, str] = field(default_factory=dict)
    support_form_channel_id: int = 0
    support_ticket_channel_id: int = 0
    support_staff_role_ids: list[int] = field(default_factory=list)
    support_types: list[str] = field(default_factory=list)
    anti_spam_enabled: bool = True
    anti_spam_message_limit: int = 6
    anti_spam_window_seconds: int = 10
    anti_spam_timeout_minutes: int = 2
    anti_spam_delete_messages: bool = True
    anti_spam_log: bool = True
    anti_crash_enabled: bool = True
    anti_crash_log: bool = True
    anti_role_delete_enabled: bool = False
    anti_role_delete_limit: int = 3
    anti_role_delete_window_minutes: int = 1
    anti_role_delete_log_channel_id: int = 0
    anti_role_delete_action: str = "remove_roles"
    anti_kick_enabled: bool = False
    anti_kick_limit: int = 3
    anti_kick_window_minutes: int = 1
    anti_kick_log_channel_id: int = 0
    anti_kick_action: str = "remove_roles"
    anti_ban_enabled: bool = False
    anti_ban_limit: int = 3
    anti_ban_window_minutes: int = 1
    anti_ban_log_channel_id: int = 0
    anti_ban_action: str = "remove_roles"
    anti_channel_delete_enabled: bool = False
    anti_channel_delete_limit: int = 3
    anti_channel_delete_window_minutes: int = 1
    anti_channel_delete_log_channel_id: int = 0
    anti_channel_delete_action: str = "remove_roles"
    min_account_age_enabled: bool = False
    min_account_age_days: int = 0
    xp_enabled: bool = False
    xp_message_points: int = 5
    xp_message_batch_size: int = 5
    xp_message_batch_points: int = 10
    xp_message_cooldown_seconds: int = 30
    xp_voice_points_per_hour: int = 60
    voice_chat_cleanup_enabled: bool = False
    voice_chat_cleanup_time: str = "03:00"
    slash_enabled_commands: list[str] = field(default_factory=list)
    # Mapa nome_comando -> lista de role_ids autorizados (admins sempre podem)
    command_role_ids: dict[str, list[int]] = field(default_factory=dict)
