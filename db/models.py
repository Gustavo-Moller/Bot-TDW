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
    castigo_role_name: str = "Castigo"
    muted_role_name: str = "mutadokkkj"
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
    anti_spam_enabled: bool = True
    anti_spam_message_limit: int = 6
    anti_spam_window_seconds: int = 10
    anti_spam_timeout_minutes: int = 2
    anti_spam_delete_messages: bool = True
    anti_spam_log: bool = True
    anti_crash_enabled: bool = True
    anti_crash_log: bool = True
    min_account_age_enabled: bool = False
    min_account_age_days: int = 0
    # Mapa nome_comando -> lista de role_ids autorizados (admins sempre podem)
    command_role_ids: dict[str, list[int]] = field(default_factory=dict)
