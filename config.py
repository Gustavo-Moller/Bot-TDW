"""
Módulo de configuração centralizado para o Discord Bot.

Carrega e gerencia todas as variáveis de ambiente e configurações padrão.
Suporta sobrescrita local via config_local.py.
"""

from pathlib import Path
import os

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

_BASE_DIR = Path(__file__).parent
if load_dotenv:
    load_dotenv(_BASE_DIR / ".env", override=True)


# ============================================================================
# Funções Auxiliares de Ambiente
# ============================================================================

def _env_bool(name: str, default: bool = False) -> bool:
    """
    Parse variável de ambiente como booleano.
    
    Args:
        name: Nome da variável de ambiente.
        default: Valor padrão se não existir.
    
    Returns:
        True se a variável é "1", "true", "yes" ou "on", False caso contrário.
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    """
    Parse variável de ambiente como inteiro.
    
    Args:
        name: Nome da variável de ambiente.
        default: Valor padrão se não existir ou for inválido.
    
    Returns:
        Valor inteiro ou padrão se houver erro.
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    raw = raw.strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    """
    Parse variável de ambiente como float.
    
    Args:
        name: Nome da variável de ambiente.
        default: Valor padrão se não existir ou for inválido.
    
    Returns:
        Valor float ou padrão se houver erro.
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    raw = raw.strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_csv_ints(name: str) -> list[int]:
    """
    Parse lista de inteiros separados por vírgula.
    
    Args:
        name: Nome da variável de ambiente.
    
    Returns:
        Lista de inteiros válidos. IDs não-numéricos são ignorados.
    """
    raw = os.getenv(name, "")
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return [int(part) for part in parts if part.isdigit()]


def _env_csv_strings(name: str, default: list[str] | None = None) -> list[str]:
    """
    Parse lista de strings separadas por vírgula.
    
    Args:
        name: Nome da variável de ambiente.
        default: Valor padrão se não existir.
    
    Returns:
        Lista de strings ou valor padrão.
    """
    if default is None:
        default = []
    raw = os.getenv(name)
    if raw is None:
        return list(default)
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return parts or list(default)


def _env_str(name: str, default: str = "") -> str:
    """
    Parse variável de ambiente como string.
    
    Args:
        name: Nome da variável de ambiente.
        default: Valor padrão se não existir.
    
    Returns:
        String limpa ou valor padrão.
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip()


# ============================================================================
# Runtime Core
# ============================================================================

TOKEN: str = os.getenv("DISCORD_TOKEN", "").strip().strip('"').strip("'")
"""Token de autenticação do Discord."""

DISABLE_LOCK: bool = _env_bool("DISABLE_LOCK", False)
"""Se True, desabilita o lock de processo (permite múltiplas instâncias)."""

DEBUG: bool = _env_bool("DEBUG", False)
"""Modo debug - liga logs e avisos extras."""

GUILD_ID: int = 1407363296327237702
"""Guild ID para sync rápido de comandos (sync de guild)."""

CLEAR_GLOBAL_COMMANDS: bool = False
"""Se True, remove comandos globais ao sincronizar."""


# ============================================================================
# Painel Web (OAuth2 & Autenticação)
# ============================================================================

PANEL_SECRET: str = os.getenv("PANEL_SECRET", "")
"""Chave secreta para sessões do painel web."""

PANEL_HOST: str = os.getenv("PANEL_HOST") or os.getenv("HOST", "127.0.0.1")
"""Host onde o painel roda."""

PANEL_PORT: int = _env_int("PANEL_PORT", _env_int("PORT", 8000))
"""Porta do painel web."""

PANEL_COOKIE_SECURE: bool = _env_bool("PANEL_COOKIE_SECURE", False)

PANEL_COOKIE_SAMESITE: str = _env_str("PANEL_COOKIE_SAMESITE", "lax").lower()
"""Se True, cookies só são enviados via HTTPS."""

PANEL_TRUST_PROXY_HEADERS: bool = _env_bool("PANEL_TRUST_PROXY_HEADERS", False)

PANEL_CORS_ORIGINS: list[str] = _env_csv_strings("PANEL_CORS_ORIGINS", [])

PANEL_CORS_ORIGIN_REGEX: str = _env_str("PANEL_CORS_ORIGIN_REGEX", r"^https://.*\\.vertraweb\\.app$")
"""Se True, usa X-Forwarded-For/X-Real-IP para rate limiting."""

PANEL_OPEN_ADMIN_BOOTSTRAP: bool = _env_bool("PANEL_OPEN_ADMIN_BOOTSTRAP", False)
"""Se True, permite bootstrap aberto de admin quando lista estiver vazia."""

PANEL_SESSION_SECONDS: int = _env_int("PANEL_SESSION_SECONDS", 3600)
"""Duração da sessão em segundos."""

PANEL_PUBLIC_URL: str = (os.getenv("PANEL_PUBLIC_URL", "").strip().rstrip("/"))
"""URL pública para acessar o painel."""

# OAuth2 - Google
GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "").strip()
"""Google OAuth2 Client ID."""

GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
"""Google OAuth2 Client Secret."""

# OAuth2 - Discord
DISCORD_CLIENT_ID: str = os.getenv("DISCORD_CLIENT_ID", "").strip()
"""Discord OAuth2 Client ID para login no painel."""

DISCORD_CLIENT_SECRET: str = os.getenv("DISCORD_CLIENT_SECRET", "").strip()
"""Discord OAuth2 Client Secret."""

# Restrições de acesso ao painel
PANEL_ALLOWED_EMAILS: list[str] = _env_csv_strings("PANEL_ALLOWED_EMAILS", [])
"""Emails permitidos para acessar o painel (se vazio, qualquer um pode)."""

PANEL_ALLOWED_DISCORD_IDS: list[str] = _env_csv_strings("PANEL_ALLOWED_DISCORD_IDS", [])
"""Discord IDs permitidos para acessar o painel."""

PANEL_ACCESS_CODES: list[str] = _env_csv_strings("PANEL_ACCESS_CODES", [])
"""Códigos de acesso ao painel."""


# ============================================================================
# Canais & Categorias
# ============================================================================

WELCOME_CHANNEL_ID: int = _env_int("WELCOME_CHANNEL_ID", 1407381191535100027)
"""Canal de boas-vindas (0 = auto, bot escolhe canal do sistema ou primeiro permitido)."""

RULES_CHANNEL_ID: int = _env_int("RULES_CHANNEL_ID", 0)
"""Canal de regras (embed da comunidade)."""

RULES_IMAGE_PATH: str = str(_BASE_DIR / "assets" / "regras.png")
"""Caminho da imagem de regras."""

BOOSTER_CHANNEL_ID: int = _env_int("BOOSTER_CHANNEL_ID", 0)
"""Canal de boosters (embed de vantagens)."""

BOOSTER_IMAGE_PATH: str = str(_BASE_DIR / "assets" / "boosters.png")
"""Caminho da imagem de boosters."""

INFLUENCER_CHANNEL_ID: int = _env_int("INFLUENCER_CHANNEL_ID", 0)
"""Canal de influencers (requisitos/benefícios)."""

INFLUENCER_IMAGE_PATH: str = str(_BASE_DIR / "assets" / "parcerias.png")
"""Caminho da imagem de influencers."""

NOTIFICATIONS_CHANNEL_ID: int = _env_int("NOTIFICATIONS_CHANNEL_ID", 0)
"""Canal de notificações (embed com botão)."""

NOTIFICATIONS_ROLE_ID: int = _env_int("NOTIFICATIONS_ROLE_ID", 0)
"""Cargo de notificações."""

CASTIGO_ROLE_ID: int = _env_int("CASTIGO_ROLE_ID", 0)
"""Cargo de castigo padrão."""

MUTADO_ROLE_ID: int = _env_int("MUTADO_ROLE_ID", 0)
"""Cargo de mutado padrão."""

NOTIFICATIONS_IMAGE_PATH: str = str(_BASE_DIR / "assets" / "notificar.png")
"""Caminho da imagem de notificações."""

COMMANDS_CHANNEL_ID: int = _env_int("COMMANDS_CHANNEL_ID", 1407381361278582865)
"""Canal principal para comandos. Restringe uso em outros canais (exceto /limpar)."""

COMMANDS_CHANNEL_NAME: str = os.getenv("COMMANDS_CHANNEL_NAME", "????comandos")
"""Nome do canal de comandos (sem #). Usado quando COMMANDS_CHANNEL_ID = 0."""

LOG_CATEGORY_ID: int = _env_int("LOG_CATEGORY_ID", 1421516677929242818)
"""Categoria para logs automáticos. Bot cria canais (logs-entrada, logs-saida, etc)."""

# ============================================================================
# Instagram Reactions
# ============================================================================

INSTA_REACTIONS_ENABLED: bool = _env_bool("INSTA_REACTIONS_ENABLED", False)
"""Ativa reações automáticas nos canais de Instagram."""

INSTA_REPOST_ENABLED: bool = _env_bool("INSTA_REPOST_ENABLED", True)
"""Repostar posts do Instagram com botões e apagar original."""

INSTA_BOYS_CHANNEL_ID: int = 1465762848281067591
"""Canal feed Instagram - boys (reações automáticas em fotos)."""

INSTA_GIRLS_CHANNEL_ID: int = 1465762852945137694
"""Canal feed Instagram - girls (reações automáticas em fotos)."""

INSTA_REACTION_EMOJI_IDS: tuple[int, ...] = (1419103087183790190, 1424419233961607248)
"""IDs de emojis para reagir em fotos nos canais Instagram."""

INSTA_REACTION_DELAY_SECONDS: float = 0.4
"""Delay entre o post e a reação automática."""

INSTA_REACTION_MIN_INTERVAL_SECONDS: int = 10
"""Intervalo mínimo entre reações no mesmo canal."""

INSTA_REACTION_CACHE_MAX: int = 2000
"""Tamanho máximo do cache para evitar reações duplicadas."""


# ============================================================================
# Member Topic (Contador de Membros)
# ============================================================================

MEMBER_TOPIC_CHANNEL_ID: int = 1407381191535100027
"""Canal cujo tópico mostra total de membros (0 = desativado)."""

MEMBER_TOPIC_TEMPLATE: str = "MEMBROS : {count}"
"""Template do tópico com placeholder {count}."""

MEMBER_TOPIC_COOLDOWN_SECONDS: int = 180
"""Intervalo entre atualizações do tópico."""

MEMBER_TOPIC_USE_EMOJI: bool = True
"""Se True, usa emojis numéricos no tópico."""

MEMBER_TOPIC_DIGIT_EMOJI_IDS: dict[str, str] = {
    "0": "1461019001076584572",
    "1": "1461018856536408075",
    "2": "1461018972269969620",
    "3": "1461018946496102554",
    "4": "1461018788257595463",
    "5": "1461018740375425105",
    "6": "1461018915802185728",
    "7": "1461018890711859290",
    "8": "1461018763783835858",
    "9": "1461018822369738793",
}
"""Mapa de dígitos para IDs de emojis numéricos."""

# ============================================================================
# Support Tickets
# ============================================================================

SUPPORT_FORM_CHANNEL_ID: int = _env_int("SUPPORT_FORM_CHANNEL_ID", 0)
"""Canal com formulário de suporte."""

SUPPORT_TICKET_CHANNEL_ID: int = _env_int("SUPPORT_TICKET_CHANNEL_ID", 0)
"""Canal base para criar tickets de suporte."""

SUPPORT_TICKET_LOG_CHANNEL_ID: int = _env_int("SUPPORT_TICKET_LOG_CHANNEL_ID", 0)
"""Canal de logs de tickets de suporte."""

# Instagram Verification
INSTA_VERIFICATION_FORM_CHANNEL_ID: int = _env_int("INSTA_VERIFICATION_FORM_CHANNEL_ID", 0)
"""Canal com formulário de verificação Instagram."""

INSTA_VERIFICATION_TICKET_CHANNEL_ID: int = _env_int("INSTA_VERIFICATION_TICKET_CHANNEL_ID", 0)
"""Canal base para tickets de verificação Instagram."""

INSTA_VERIFICATION_LOG_CHANNEL_ID: int = _env_int("INSTA_VERIFICATION_LOG_CHANNEL_ID", 0)
"""Canal de logs de verificação Instagram."""

# Staff roles
SUPPORT_STAFF_ROLE_IDS: list[int] = _env_csv_ints("SUPPORT_STAFF_ROLE_IDS")
"""Cargos com permissão para responder tickets de suporte."""

INSTA_VERIFICATION_STAFF_ROLE_IDS: list[int] = _env_csv_ints("INSTA_VERIFICATION_STAFF_ROLE_IDS")
"""Cargos com permissão para respon der tickets de verificação Instagram."""

# Embeds
SUPPORT_EMBED_TEXT: str = _env_str("SUPPORT_EMBED_TEXT", "")
"""Texto do embed para formulário de suporte."""

SUPPORT_EMBED_IMAGE_URL: str = _env_str("SUPPORT_EMBED_IMAGE_URL", "")
"""URL da imagem do embed de suporte."""

INSTA_VERIFICATION_EMBED_TEXT: str = _env_str("INSTA_VERIFICATION_EMBED_TEXT", "")
"""Texto do embed para formulário de verificação Instagram."""

INSTA_VERIFICATION_EMBED_IMAGE_URL: str = _env_str("INSTA_VERIFICATION_EMBED_IMAGE_URL", "")
"""URL da imagem do embed de verificação Instagram."""

# Tipos de suporte
SUPPORT_TYPES: list[str] = _env_csv_strings(
    "SUPPORT_TYPES",
    [
        "Denúncias|Reportar um membro do servidor",
        "Apelações|Recorrer de punições recebidas",
        "Reportar Staff|Denunciar um membro da equipe",
        "Remoção de Cargo|Solicitar remoção de cargos",
    ],
)
"""Tipos de suporte disponíveis (formato: Nome|Descrição)."""


# ============================================================================
# VIP System
# ============================================================================

VIP_ROLE_IDS: list[int] = _env_csv_ints("VIP_ROLE_IDS")
"""IDs dos cargos VIP."""

SHAWTY_ROLE_ID: int = _env_int("SHAWTY_ROLE_ID", 0)
"""ID do cargo VIP especial."""

VIP_CALL_LIMIT: int = _env_int("VIP_CALL_LIMIT", 1)
VIP_EXPIRATION_WATCH_INTERVAL_SECONDS: int = _env_int("VIP_EXPIRATION_WATCH_INTERVAL_SECONDS", 300)
"""Limite de calls simultaneas para VIP."""

MP_ACCESS_TOKEN: str = _env_str("MP_ACCESS_TOKEN", "")
MP_WEBHOOK_SECRET: str = _env_str("MP_WEBHOOK_SECRET", "")
MP_ALLOW_UNSIGNED_WEBHOOKS: bool = _env_bool("MP_ALLOW_UNSIGNED_WEBHOOKS", False)
MP_ENV: str = (_env_str("MP_ENV", "sandbox") or "sandbox").lower()
MP_WEBHOOK_URL: str = _env_str("MP_WEBHOOK_URL", "")


# ============================================================================
# XP System
# ============================================================================

XP_ENABLED: bool = _env_bool("XP_ENABLED", False)
"""Ativa sistema de XP por mensagens, reações e tempo em call."""

XP_MESSAGE_POINTS: int = _env_int("XP_MESSAGE_POINTS", 5)
"""XP por mensagem individual."""

XP_MESSAGE_BATCH_SIZE: int = _env_int("XP_MESSAGE_BATCH_SIZE", 5)
"""Quantidade de mensagens para ativar XP em lote."""

XP_MESSAGE_BATCH_POINTS: int = _env_int("XP_MESSAGE_BATCH_POINTS", 10)
"""XP extra por ating batch de mensagens."""

XP_MESSAGE_COOLDOWN_SECONDS: int = _env_int("XP_MESSAGE_COOLDOWN_SECONDS", 30)
"""Cooldown entre XPgains de mensagem."""

XP_VOICE_POINTS_PER_HOUR: int = _env_int("XP_VOICE_POINTS_PER_HOUR", 60)
"""XP por hora em call."""


# ============================================================================
# Voice Chat Cleanup
# ============================================================================

VOICE_CHAT_CLEANUP_ENABLED: bool = _env_bool("VOICE_CHAT_CLEANUP_ENABLED", False)
"""Ativa limpeza automática de chats de voz."""

VOICE_CHAT_CLEANUP_TIME: str = os.getenv("VOICE_CHAT_CLEANUP_TIME", "03:00")
"""Hora do dia para limpeza (HH:MM)."""

VOICE_CHAT_CLEANUP_TIMEZONE: str = os.getenv("VOICE_CHAT_CLEANUP_TIMEZONE", "America/Sao_Paulo")
"""Timezone para agendamento da limpeza."""

# ============================================================================
# Moderation & Limits
# ============================================================================

MUTE_WATCH_INTERVAL_SECONDS: int = 2
"""Intervalo para checar expiração de mutes/castigos."""

INVITES_FETCH_COOLDOWN_SECONDS: int = 15
"""Cooldown para buscar convites do servidor."""

AUDIT_LOG_CACHE_SECONDS: int = 5
"""TTL do cache geral de audit log."""

CHANNEL_AUDIT_CACHE_SECONDS: int = 10
"""TTL do cache de audit log de canais."""

VOICE_AUDIT_DELAY_SECONDS: int = 6
"""Delay para consultar audit log de voz."""

VOICE_AUDIT_MAX_AGE_SECONDS: int = 20
"""Idade máxima para aceitar eventos de audit log de voz."""

VOICE_AUDIT_STRICT: bool = False
"""Se True, exige correspondência mais strict no audit log de voz."""

VOICE_AUDIT_ALLOW_MULTI_DISCONNECT: bool = True
"""Se True, permite tratar múltiplos disconnects."""

VOICE_CALL_MIN_SECONDS: int = 300
"""Tempo mínimo em call para contar no ranking."""

CLEAR_PURGE_LIMIT: int = 300
"""Limite máximo de mensagens por operação de limpar."""

CLEAR_PURGE_BATCH_SIZE: int = 30
"""Tamanho do lote ao apagar mensagens."""

CLEAR_PURGE_BATCH_DELAY_SECONDS: int = 2
"""Delay entre lotes ao apagar mensagens."""

CALL_TIME_DELETE_SECONDS: int = 5
"""Tempo antes de apagar o top call do usuário que saiu do canal."""

TOP_CALL_DELETE_SECONDS: int = 240
"""Tempo antes de apagar o top 5 call em canais."""


# ============================================================================
# Local Overrides
# ============================================================================

try:
    import config_local as _config_local
except ImportError:
    _config_local = None

if _config_local:
    # Aplicar sobrescritas de configuração local
    for _name in dir(_config_local):
        if _name.isupper() and _name != "TOKEN":
            globals()[_name] = getattr(_config_local, _name)


# ============================================================================
# Guild Database Defaults
# ============================================================================

# Valores padrão usado para criar configurações de guild no SQLite.

DEFAULT_PREFIX: str = os.getenv("DEFAULT_PREFIX", "!")
"""Prefix padrão para comandos."""

DEFAULT_LANGUAGE: str = os.getenv("DEFAULT_LANGUAGE", "pt-BR")
"""Idioma padrão."""

DEFAULT_LOG_CHANNEL_ID: int = _env_int("DEFAULT_LOG_CHANNEL_ID", 0)
"""ID do canal de logs padrão."""

DEFAULT_COMMAND_CHANNEL_ID: int = _env_int("DEFAULT_COMMAND_CHANNEL_ID", COMMANDS_CHANNEL_ID)
"""ID do canal de comandos padrão."""

DEFAULT_WELCOME_CHANNEL_ID: int = _env_int("DEFAULT_WELCOME_CHANNEL_ID", WELCOME_CHANNEL_ID)
"""ID do canal de boas-vindas padrão."""

DEFAULT_RULES_CHANNEL_ID: int = _env_int("DEFAULT_RULES_CHANNEL_ID", RULES_CHANNEL_ID)
DEFAULT_BOOSTER_CHANNEL_ID: int = _env_int("DEFAULT_BOOSTER_CHANNEL_ID", BOOSTER_CHANNEL_ID)
DEFAULT_INFLUENCER_CHANNEL_ID: int = _env_int("DEFAULT_INFLUENCER_CHANNEL_ID", INFLUENCER_CHANNEL_ID)
DEFAULT_NOTIFICATIONS_CHANNEL_ID: int = _env_int("DEFAULT_NOTIFICATIONS_CHANNEL_ID", NOTIFICATIONS_CHANNEL_ID)
DEFAULT_NOTIFICATIONS_ROLE_ID: int = _env_int("DEFAULT_NOTIFICATIONS_ROLE_ID", NOTIFICATIONS_ROLE_ID)

# Embeds padrão
DEFAULT_RULES_EMBED_TEXT: str = os.getenv("DEFAULT_RULES_EMBED_TEXT", "").strip()
DEFAULT_RULES_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_RULES_EMBED_IMAGE_URL", "").strip()
DEFAULT_BOOSTER_EMBED_TEXT: str = os.getenv("DEFAULT_BOOSTER_EMBED_TEXT", "").strip()
DEFAULT_BOOSTER_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_BOOSTER_EMBED_IMAGE_URL", "").strip()
DEFAULT_INFLUENCER_EMBED_TEXT: str = os.getenv("DEFAULT_INFLUENCER_EMBED_TEXT", "").strip()
DEFAULT_INFLUENCER_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_INFLUENCER_EMBED_IMAGE_URL", "").strip()
DEFAULT_NOTIFICATIONS_EMBED_TEXT: str = os.getenv("DEFAULT_NOTIFICATIONS_EMBED_TEXT", "").strip()
DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL", "").strip()

# Cargos padrão
DEFAULT_CASTIGO_ROLE_ID: int = _env_int("DEFAULT_CASTIGO_ROLE_ID", CASTIGO_ROLE_ID)
DEFAULT_MUTED_ROLE_ID: int = _env_int("DEFAULT_MUTED_ROLE_ID", MUTADO_ROLE_ID)
DEFAULT_LOG_CATEGORY_ID: int = _env_int("DEFAULT_LOG_CATEGORY_ID", LOG_CATEGORY_ID)

# Timeouts padrão
DEFAULT_WELCOME_DELETE_SECONDS: int = _env_int("DEFAULT_WELCOME_DELETE_SECONDS", 15)
DEFAULT_COMMAND_DELETE_SECONDS: int = _env_int("DEFAULT_COMMAND_DELETE_SECONDS", 15)
DEFAULT_DEFAULT_TIMEOUT_MINUTES: int = _env_int("DEFAULT_DEFAULT_TIMEOUT_MINUTES", 0)

# Admin padrão
DEFAULT_ADMIN_USER_IDS: list[int] = _env_csv_ints("DEFAULT_ADMIN_USER_IDS")
DEFAULT_ADMIN_ROLE_IDS: list[int] = _env_csv_ints("DEFAULT_ADMIN_ROLE_IDS")

# Módulos ativados
DEFAULT_ENABLED_MODULES: list[str] = _env_csv_strings(
    "DEFAULT_ENABLED_MODULES",
    ["moderation", "welcome", "logs", "utilities"],
)

# Welcome message
WELCOME_MESSAGE_TEXT: str = os.getenv("WELCOME_MESSAGE_TEXT", "Bem Vindo(a) à TDW")
WELCOME_MESSAGE_PREFIX: str = os.getenv("WELCOME_MESSAGE_PREFIX", "<:tdw:1424419272922366123>")
DEFAULT_WELCOME_MESSAGE_TEXT: str = os.getenv("DEFAULT_WELCOME_MESSAGE_TEXT", WELCOME_MESSAGE_TEXT)
DEFAULT_WELCOME_MESSAGE_PREFIX: str = os.getenv("DEFAULT_WELCOME_MESSAGE_PREFIX", WELCOME_MESSAGE_PREFIX)

# Timing defaults
DEFAULT_INVITES_FETCH_COOLDOWN_SECONDS: int = _env_int(
    "DEFAULT_INVITES_FETCH_COOLDOWN_SECONDS", INVITES_FETCH_COOLDOWN_SECONDS
)
DEFAULT_AUDIT_LOG_CACHE_SECONDS: int = _env_int(
    "DEFAULT_AUDIT_LOG_CACHE_SECONDS", AUDIT_LOG_CACHE_SECONDS
)
DEFAULT_CHANNEL_AUDIT_CACHE_SECONDS: int = _env_int(
    "DEFAULT_CHANNEL_AUDIT_CACHE_SECONDS", CHANNEL_AUDIT_CACHE_SECONDS
)
DEFAULT_VOICE_AUDIT_DELAY_SECONDS: int = _env_int(
    "DEFAULT_VOICE_AUDIT_DELAY_SECONDS", VOICE_AUDIT_DELAY_SECONDS
)
DEFAULT_VOICE_AUDIT_MAX_AGE_SECONDS: int = _env_int(
    "DEFAULT_VOICE_AUDIT_MAX_AGE_SECONDS", VOICE_AUDIT_MAX_AGE_SECONDS
)
DEFAULT_VOICE_AUDIT_STRICT: bool = _env_bool("DEFAULT_VOICE_AUDIT_STRICT", VOICE_AUDIT_STRICT)
DEFAULT_VOICE_AUDIT_ALLOW_MULTI_DISCONNECT: bool = _env_bool(
    "DEFAULT_VOICE_AUDIT_ALLOW_MULTI_DISCONNECT", VOICE_AUDIT_ALLOW_MULTI_DISCONNECT
)
DEFAULT_VOICE_CALL_MIN_SECONDS: int = _env_int(
    "DEFAULT_VOICE_CALL_MIN_SECONDS", VOICE_CALL_MIN_SECONDS
)

# Clear/Purge defaults
DEFAULT_CLEAR_PURGE_LIMIT: int = _env_int("DEFAULT_CLEAR_PURGE_LIMIT", CLEAR_PURGE_LIMIT)
DEFAULT_CLEAR_PURGE_BATCH_SIZE: int = _env_int(
    "DEFAULT_CLEAR_PURGE_BATCH_SIZE", CLEAR_PURGE_BATCH_SIZE
)
DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS: int = _env_int(
    "DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS", CLEAR_PURGE_BATCH_DELAY_SECONDS
)
DEFAULT_CALL_TIME_DELETE_SECONDS: int = _env_int(
    "DEFAULT_CALL_TIME_DELETE_SECONDS", CALL_TIME_DELETE_SECONDS
)
DEFAULT_TOP_CALL_DELETE_SECONDS: int = _env_int("DEFAULT_TOP_CALL_DELETE_SECONDS", TOP_CALL_DELETE_SECONDS)

# Instagram defaults
DEFAULT_INSTA_BOYS_CHANNEL_ID: int = _env_int(
    "DEFAULT_INSTA_BOYS_CHANNEL_ID", INSTA_BOYS_CHANNEL_ID
)
DEFAULT_INSTA_GIRLS_CHANNEL_ID: int = _env_int(
    "DEFAULT_INSTA_GIRLS_CHANNEL_ID", INSTA_GIRLS_CHANNEL_ID
)
DEFAULT_INSTA_REACTION_EMOJI_IDS: list[int] = (
    _env_csv_ints("DEFAULT_INSTA_REACTION_EMOJI_IDS") or list(INSTA_REACTION_EMOJI_IDS)
)
DEFAULT_INSTA_REACTION_DELAY_SECONDS: float = _env_float(
    "DEFAULT_INSTA_REACTION_DELAY_SECONDS", INSTA_REACTION_DELAY_SECONDS
)
DEFAULT_INSTA_REACTION_MIN_INTERVAL_SECONDS: int = _env_int(
    "DEFAULT_INSTA_REACTION_MIN_INTERVAL_SECONDS", INSTA_REACTION_MIN_INTERVAL_SECONDS
)
DEFAULT_INSTA_REACTION_CACHE_MAX: int = _env_int(
    "DEFAULT_INSTA_REACTION_CACHE_MAX", INSTA_REACTION_CACHE_MAX
)

# Member topic defaults
DEFAULT_MEMBER_TOPIC_CHANNEL_ID: int = _env_int(
    "DEFAULT_MEMBER_TOPIC_CHANNEL_ID", MEMBER_TOPIC_CHANNEL_ID
)
DEFAULT_MEMBER_TOPIC_TEMPLATE: str = os.getenv("DEFAULT_MEMBER_TOPIC_TEMPLATE", MEMBER_TOPIC_TEMPLATE)
DEFAULT_MEMBER_TOPIC_COOLDOWN_SECONDS: int = _env_int(
    "DEFAULT_MEMBER_TOPIC_COOLDOWN_SECONDS", MEMBER_TOPIC_COOLDOWN_SECONDS
)
DEFAULT_MEMBER_TOPIC_USE_EMOJI: bool = _env_bool(
    "DEFAULT_MEMBER_TOPIC_USE_EMOJI", MEMBER_TOPIC_USE_EMOJI
)
DEFAULT_MEMBER_TOPIC_DIGIT_EMOJI_IDS: dict[str, str] = MEMBER_TOPIC_DIGIT_EMOJI_IDS

# Support defaults
DEFAULT_SUPPORT_FORM_CHANNEL_ID: int = _env_int(
    "DEFAULT_SUPPORT_FORM_CHANNEL_ID", SUPPORT_FORM_CHANNEL_ID
)
DEFAULT_SUPPORT_TICKET_CHANNEL_ID: int = _env_int(
    "DEFAULT_SUPPORT_TICKET_CHANNEL_ID", SUPPORT_TICKET_CHANNEL_ID
)
DEFAULT_SUPPORT_TICKET_LOG_CHANNEL_ID: int = _env_int(
    "DEFAULT_SUPPORT_TICKET_LOG_CHANNEL_ID", SUPPORT_TICKET_LOG_CHANNEL_ID
)
DEFAULT_INSTA_VERIFICATION_FORM_CHANNEL_ID: int = _env_int(
    "DEFAULT_INSTA_VERIFICATION_FORM_CHANNEL_ID", INSTA_VERIFICATION_FORM_CHANNEL_ID
)
DEFAULT_INSTA_VERIFICATION_TICKET_CHANNEL_ID: int = _env_int(
    "DEFAULT_INSTA_VERIFICATION_TICKET_CHANNEL_ID", INSTA_VERIFICATION_TICKET_CHANNEL_ID
)
DEFAULT_INSTA_VERIFICATION_LOG_CHANNEL_ID: int = _env_int(
    "DEFAULT_INSTA_VERIFICATION_LOG_CHANNEL_ID", INSTA_VERIFICATION_LOG_CHANNEL_ID
)
DEFAULT_SUPPORT_STAFF_ROLE_IDS: list[int] = _env_csv_ints("DEFAULT_SUPPORT_STAFF_ROLE_IDS")
DEFAULT_INSTA_VERIFICATION_STAFF_ROLE_IDS: list[int] = _env_csv_ints("DEFAULT_INSTA_VERIFICATION_STAFF_ROLE_IDS")
DEFAULT_SUPPORT_EMBED_TEXT: str = _env_str("DEFAULT_SUPPORT_EMBED_TEXT", SUPPORT_EMBED_TEXT)
DEFAULT_SUPPORT_EMBED_IMAGE_URL: str = _env_str(
    "DEFAULT_SUPPORT_EMBED_IMAGE_URL", SUPPORT_EMBED_IMAGE_URL
)
DEFAULT_INSTA_VERIFICATION_EMBED_TEXT: str = _env_str(
    "DEFAULT_INSTA_VERIFICATION_EMBED_TEXT", INSTA_VERIFICATION_EMBED_TEXT
)
DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL: str = _env_str(
    "DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL", INSTA_VERIFICATION_EMBED_IMAGE_URL
)
DEFAULT_SUPPORT_TYPES: list[str] = _env_csv_strings("DEFAULT_SUPPORT_TYPES", SUPPORT_TYPES)

# VIP defaults
DEFAULT_VIP_ROLE_IDS: list[int] = _env_csv_ints("DEFAULT_VIP_ROLE_IDS")
DEFAULT_SHAWTY_ROLE_ID: int = _env_int("DEFAULT_SHAWTY_ROLE_ID", SHAWTY_ROLE_ID)
DEFAULT_VIP_CALL_LIMIT: int = _env_int("DEFAULT_VIP_CALL_LIMIT", VIP_CALL_LIMIT)
DEFAULT_VIP_SETTINGS: dict = {}

# Anti-Spam defaults
DEFAULT_ANTI_SPAM_ENABLED: bool = _env_bool("DEFAULT_ANTI_SPAM_ENABLED", True)
DEFAULT_ANTI_SPAM_MESSAGE_LIMIT: int = _env_int("DEFAULT_ANTI_SPAM_MESSAGE_LIMIT", 6)
DEFAULT_ANTI_SPAM_WINDOW_SECONDS: int = _env_int("DEFAULT_ANTI_SPAM_WINDOW_SECONDS", 10)
DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES: int = _env_int("DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES", 2)
DEFAULT_ANTI_SPAM_DELETE_MESSAGES: bool = _env_bool("DEFAULT_ANTI_SPAM_DELETE_MESSAGES", True)
DEFAULT_ANTI_SPAM_LOG: bool = _env_bool("DEFAULT_ANTI_SPAM_LOG", True)

# Anti-Link defaults
DEFAULT_ANTI_LINK_ENABLED: bool = _env_bool("DEFAULT_ANTI_LINK_ENABLED", False)
DEFAULT_ANTI_LINK_DELETE_MESSAGES: bool = _env_bool("DEFAULT_ANTI_LINK_DELETE_MESSAGES", True)
DEFAULT_ANTI_LINK_LOG: bool = _env_bool("DEFAULT_ANTI_LINK_LOG", True)
DEFAULT_ANTI_LINK_TIMEOUT_MINUTES: int = _env_int("DEFAULT_ANTI_LINK_TIMEOUT_MINUTES", 0)
DEFAULT_ANTI_LINK_ALLOWED_DOMAINS: list[str] = _env_csv_strings(
    "DEFAULT_ANTI_LINK_ALLOWED_DOMAINS",
    ["discord.com", "discord.gg", "youtube.com", "youtu.be"],
)

# Anti-Crash defaults
DEFAULT_ANTI_CRASH_ENABLED: bool = _env_bool("DEFAULT_ANTI_CRASH_ENABLED", True)
DEFAULT_ANTI_CRASH_LOG: bool = _env_bool("DEFAULT_ANTI_CRASH_LOG", True)

# Anti-Role Delete defaults
DEFAULT_ANTI_ROLE_DELETE_ENABLED: bool = _env_bool("DEFAULT_ANTI_ROLE_DELETE_ENABLED", False)
DEFAULT_ANTI_ROLE_DELETE_LIMIT: int = _env_int("DEFAULT_ANTI_ROLE_DELETE_LIMIT", 3)
DEFAULT_ANTI_ROLE_DELETE_WINDOW_MINUTES: int = _env_int(
    "DEFAULT_ANTI_ROLE_DELETE_WINDOW_MINUTES", 1
)
DEFAULT_ANTI_ROLE_DELETE_LOG_CHANNEL_ID: int = _env_int(
    "DEFAULT_ANTI_ROLE_DELETE_LOG_CHANNEL_ID", 0
)
DEFAULT_ANTI_ROLE_DELETE_ACTION: str = (
    os.getenv("DEFAULT_ANTI_ROLE_DELETE_ACTION", "remove_roles").strip() or "remove_roles"
)

# Anti-Kick defaults
DEFAULT_ANTI_KICK_ENABLED: bool = _env_bool("DEFAULT_ANTI_KICK_ENABLED", False)
DEFAULT_ANTI_KICK_LIMIT: int = _env_int("DEFAULT_ANTI_KICK_LIMIT", 3)
DEFAULT_ANTI_KICK_WINDOW_MINUTES: int = _env_int("DEFAULT_ANTI_KICK_WINDOW_MINUTES", 1)
DEFAULT_ANTI_KICK_LOG_CHANNEL_ID: int = _env_int("DEFAULT_ANTI_KICK_LOG_CHANNEL_ID", 0)
DEFAULT_ANTI_KICK_ACTION: str = (
    os.getenv("DEFAULT_ANTI_KICK_ACTION", "remove_roles").strip() or "remove_roles"
)

# Anti-Ban defaults
DEFAULT_ANTI_BAN_ENABLED: bool = _env_bool("DEFAULT_ANTI_BAN_ENABLED", False)
DEFAULT_ANTI_BAN_LIMIT: int = _env_int("DEFAULT_ANTI_BAN_LIMIT", 3)
DEFAULT_ANTI_BAN_WINDOW_MINUTES: int = _env_int("DEFAULT_ANTI_BAN_WINDOW_MINUTES", 1)
DEFAULT_ANTI_BAN_LOG_CHANNEL_ID: int = _env_int("DEFAULT_ANTI_BAN_LOG_CHANNEL_ID", 0)
DEFAULT_ANTI_BAN_ACTION: str = (
    os.getenv("DEFAULT_ANTI_BAN_ACTION", "remove_roles").strip() or "remove_roles"
)

# Anti-Channel Delete defaults
DEFAULT_ANTI_CHANNEL_DELETE_ENABLED: bool = _env_bool("DEFAULT_ANTI_CHANNEL_DELETE_ENABLED", False)
DEFAULT_ANTI_CHANNEL_DELETE_LIMIT: int = _env_int("DEFAULT_ANTI_CHANNEL_DELETE_LIMIT", 3)
DEFAULT_ANTI_CHANNEL_DELETE_WINDOW_MINUTES: int = _env_int(
    "DEFAULT_ANTI_CHANNEL_DELETE_WINDOW_MINUTES", 1
)
DEFAULT_ANTI_CHANNEL_DELETE_LOG_CHANNEL_ID: int = _env_int(
    "DEFAULT_ANTI_CHANNEL_DELETE_LOG_CHANNEL_ID", 0
)
DEFAULT_ANTI_CHANNEL_DELETE_ACTION: str = (
    os.getenv("DEFAULT_ANTI_CHANNEL_DELETE_ACTION", "remove_roles").strip() or "remove_roles"
)

# Min Account Age defaults
DEFAULT_MIN_ACCOUNT_AGE_ENABLED: bool = _env_bool("DEFAULT_MIN_ACCOUNT_AGE_ENABLED", False)
DEFAULT_MIN_ACCOUNT_AGE_DAYS: int = _env_int("DEFAULT_MIN_ACCOUNT_AGE_DAYS", 0)

# XP defaults
DEFAULT_XP_ENABLED: bool = _env_bool("DEFAULT_XP_ENABLED", XP_ENABLED)
DEFAULT_XP_MESSAGE_POINTS: int = _env_int("DEFAULT_XP_MESSAGE_POINTS", XP_MESSAGE_POINTS)
DEFAULT_XP_MESSAGE_BATCH_SIZE: int = _env_int(
    "DEFAULT_XP_MESSAGE_BATCH_SIZE", XP_MESSAGE_BATCH_SIZE
)
DEFAULT_XP_MESSAGE_BATCH_POINTS: int = _env_int(
    "DEFAULT_XP_MESSAGE_BATCH_POINTS", XP_MESSAGE_BATCH_POINTS
)
DEFAULT_XP_MESSAGE_COOLDOWN_SECONDS: int = _env_int(
    "DEFAULT_XP_MESSAGE_COOLDOWN_SECONDS", XP_MESSAGE_COOLDOWN_SECONDS
)
DEFAULT_XP_VOICE_POINTS_PER_HOUR: int = _env_int(
    "DEFAULT_XP_VOICE_POINTS_PER_HOUR", XP_VOICE_POINTS_PER_HOUR
)

# Voice Chat Cleanup defaults
DEFAULT_VOICE_CHAT_CLEANUP_ENABLED: bool = _env_bool(
    "DEFAULT_VOICE_CHAT_CLEANUP_ENABLED", VOICE_CHAT_CLEANUP_ENABLED
)
DEFAULT_VOICE_CHAT_CLEANUP_TIME: str = os.getenv(
    "DEFAULT_VOICE_CHAT_CLEANUP_TIME", VOICE_CHAT_CLEANUP_TIME
)
DEFAULT_VOICE_CHAT_CLEANUP_TIMEZONE: str = os.getenv(
    "DEFAULT_VOICE_CHAT_CLEANUP_TIMEZONE", VOICE_CHAT_CLEANUP_TIMEZONE
)

# Slash Commands defaults
DEFAULT_SLASH_ENABLED_COMMANDS: list[str] = _env_csv_strings(
    "DEFAULT_SLASH_ENABLED_COMMANDS",
    ["perfil", "tempo-call", "top-xp", "nectarvip", "comprarvip"],
)

# Command Role IDs (nome -> lista de role IDs)
DEFAULT_COMMAND_ROLE_IDS: dict[str, list[int]] = {}
