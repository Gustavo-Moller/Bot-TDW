"""
MÃ³dulo de configuraÃ§Ã£o centralizado para o Discord Bot.

Carrega e gerencia todas as variÃ¡veis de ambiente e configuraÃ§Ãµes padrÃ£o.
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
# FunÃ§Ãµes Auxiliares de Ambiente
# ============================================================================

def _env_bool(name: str, default: bool = False) -> bool:
    """
    Parse variÃ¡vel de ambiente como booleano.
    
    Args:
        name: Nome da variÃ¡vel de ambiente.
        default: Valor padrÃ£o se nÃ£o existir.
    
    Returns:
        True se a variÃ¡vel Ã© "1", "true", "yes" ou "on", False caso contrÃ¡rio.
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    """
    Parse variÃ¡vel de ambiente como inteiro.
    
    Args:
        name: Nome da variÃ¡vel de ambiente.
        default: Valor padrÃ£o se nÃ£o existir ou for invÃ¡lido.
    
    Returns:
        Valor inteiro ou padrÃ£o se houver erro.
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
    Parse variÃ¡vel de ambiente como float.
    
    Args:
        name: Nome da variÃ¡vel de ambiente.
        default: Valor padrÃ£o se nÃ£o existir ou for invÃ¡lido.
    
    Returns:
        Valor float ou padrÃ£o se houver erro.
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
    Parse lista de inteiros separados por vÃ­rgula.
    
    Args:
        name: Nome da variÃ¡vel de ambiente.
    
    Returns:
        Lista de inteiros vÃ¡lidos. IDs nÃ£o-numÃ©ricos sÃ£o ignorados.
    """
    raw = os.getenv(name, "")
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return [int(part) for part in parts if part.isdigit()]


def _env_csv_strings(name: str, default: list[str] | None = None) -> list[str]:
    """
    Parse lista de strings separadas por vÃ­rgula.
    
    Args:
        name: Nome da variÃ¡vel de ambiente.
        default: Valor padrÃ£o se nÃ£o existir.
    
    Returns:
        Lista de strings ou valor padrÃ£o.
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
    Parse variÃ¡vel de ambiente como string.
    
    Args:
        name: Nome da variÃ¡vel de ambiente.
        default: Valor padrÃ£o se nÃ£o existir.
    
    Returns:
        String limpa ou valor padrÃ£o.
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip()


# ============================================================================
# Runtime Core
# ============================================================================

TOKEN: str = os.getenv("DISCORD_TOKEN", "").strip().strip('"').strip("'")
"""Token de autenticaÃ§Ã£o do Discord."""

DISABLE_LOCK: bool = _env_bool("DISABLE_LOCK", False)
"""Se True, desabilita o lock de processo (permite mÃºltiplas instÃ¢ncias)."""

DEBUG: bool = _env_bool("DEBUG", False)
"""Modo debug - liga logs e avisos extras."""

APP_RUN_MODE: str = _env_str("APP_RUN_MODE", "all").lower()
"""Modo de execucao: all|bot|panel (main.py)."""

DATABASE_URL: str = _env_str("DATABASE_URL", "")
"""URL de banco de dados. Ex: postgresql://user:pass@host:5432/dbname."""

DB_ENABLE_POSTGRES_BETA: bool = _env_bool("DB_ENABLE_POSTGRES_BETA", True)
"""Mantido por compatibilidade; runtime atual exige PostgreSQL."""

DB_FORCE_SQLITE: bool = False
"""Desativado no runtime atual (PostgreSQL obrigatorio)."""

DB_POOL_SIZE: int = _env_int("DB_POOL_SIZE", 10)
"""Tamanho base do pool de conexoes para PostgreSQL."""

DB_MAX_OVERFLOW: int = _env_int("DB_MAX_OVERFLOW", 20)
"""Conexoes extras temporarias acima do pool base."""

DB_POOL_TIMEOUT_SECONDS: int = _env_int("DB_POOL_TIMEOUT_SECONDS", 30)
"""Tempo maximo para aguardar conexao livre no pool."""

DB_POOL_RECYCLE_SECONDS: int = _env_int("DB_POOL_RECYCLE_SECONDS", 1800)
"""Tempo para reciclar conexoes do pool e evitar sessoes stale."""

GUILD_ID: int = _env_int("GUILD_ID", 0)
"""Guild ID para sync rÃ¡pido de comandos (sync de guild)."""

CLEAR_GLOBAL_COMMANDS: bool = False
"""Se True, remove comandos globais ao sincronizar."""


# ============================================================================
# Painel Web (OAuth2 & AutenticaÃ§Ã£o)
# ============================================================================

PANEL_SECRET: str = os.getenv("PANEL_SECRET", "")
"""Chave secreta para sessÃµes do painel web."""

PANEL_HOST: str = os.getenv("PANEL_HOST") or os.getenv("HOST", "127.0.0.1")
"""Host onde o painel roda."""

PANEL_PORT: int = _env_int("PANEL_PORT", _env_int("PORT", 8000))
"""Porta do painel web."""

PANEL_COOKIE_SECURE: bool = _env_bool("PANEL_COOKIE_SECURE", True)

PANEL_COOKIE_SAMESITE: str = _env_str("PANEL_COOKIE_SAMESITE", "lax").lower()
"""Se True, cookies sÃ³ sÃ£o enviados via HTTPS."""

PANEL_REQUIRE_SECRET: bool = _env_bool("PANEL_REQUIRE_SECRET", True)
"""Se True, painel nao inicia sem PANEL_SECRET definido."""

PANEL_TRUST_PROXY_HEADERS: bool = _env_bool("PANEL_TRUST_PROXY_HEADERS", False)

PANEL_CORS_ORIGINS: list[str] = _env_csv_strings("PANEL_CORS_ORIGINS", [])

PANEL_CORS_ORIGIN_REGEX: str = _env_str("PANEL_CORS_ORIGIN_REGEX", r"^https://.*\\.vertraweb\\.app$")
"""Se True, usa X-Forwarded-For/X-Real-IP para rate limiting."""

PANEL_OPEN_ADMIN_BOOTSTRAP: bool = _env_bool("PANEL_OPEN_ADMIN_BOOTSTRAP", False)
"""Se True, permite bootstrap aberto de admin quando lista estiver vazia."""

PANEL_SESSION_SECONDS: int = _env_int("PANEL_SESSION_SECONDS", 3600)
"""DuraÃ§Ã£o da sessÃ£o em segundos."""

PANEL_PUBLIC_URL: str = (os.getenv("PANEL_PUBLIC_URL", "").strip().rstrip("/"))
"""URL pÃºblica para acessar o painel."""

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

# RestriÃ§Ãµes de acesso ao painel
PANEL_ALLOWED_EMAILS: list[str] = _env_csv_strings("PANEL_ALLOWED_EMAILS", [])
"""Emails permitidos para acessar o painel (se vazio, qualquer um pode)."""

PANEL_ALLOWED_DISCORD_IDS: list[str] = _env_csv_strings("PANEL_ALLOWED_DISCORD_IDS", [])
"""Discord IDs permitidos para acessar o painel."""

PANEL_ACCESS_CODES: list[str] = _env_csv_strings("PANEL_ACCESS_CODES", [])
"""CÃ³digos de acesso ao painel."""

LICENSE_ENFORCE_TENANCY: bool = _env_bool("LICENSE_ENFORCE_TENANCY", True)
"""Quando True, aplica controle Buyer/Staff/Root por tenant nas rotas de guild."""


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
"""Canal de influencers (requisitos/benefÃ­cios)."""

INFLUENCER_IMAGE_PATH: str = str(_BASE_DIR / "assets" / "parcerias.png")
"""Caminho da imagem de influencers."""

NOTIFICATIONS_CHANNEL_ID: int = _env_int("NOTIFICATIONS_CHANNEL_ID", 0)
"""Canal de notificaÃ§Ãµes (embed com botÃ£o)."""

NOTIFICATIONS_ROLE_ID: int = _env_int("NOTIFICATIONS_ROLE_ID", 0)
"""Cargo de notificaÃ§Ãµes."""

CASTIGO_ROLE_ID: int = _env_int("CASTIGO_ROLE_ID", 0)
"""Cargo de castigo padrÃ£o."""

MUTADO_ROLE_ID: int = _env_int("MUTADO_ROLE_ID", 0)
"""Cargo de mutado padrÃ£o."""

NOTIFICATIONS_IMAGE_PATH: str = str(_BASE_DIR / "assets" / "notificar.png")
"""Caminho da imagem de notificaÃ§Ãµes."""

COMMANDS_CHANNEL_ID: int = _env_int("COMMANDS_CHANNEL_ID", 1407381361278582865)
"""Canal principal para comandos. Restringe uso em outros canais (exceto /limpar)."""

COMMANDS_CHANNEL_NAME: str = os.getenv("COMMANDS_CHANNEL_NAME", "????comandos")
"""Nome do canal de comandos (sem #). Usado quando COMMANDS_CHANNEL_ID = 0."""

LOG_CATEGORY_ID: int = _env_int("LOG_CATEGORY_ID", 1421516677929242818)
"""Categoria para logs automÃ¡ticos. Bot cria canais (logs-entrada, logs-saida, etc)."""

# ============================================================================
# Instagram Reactions
# ============================================================================

INSTA_REACTIONS_ENABLED: bool = _env_bool("INSTA_REACTIONS_ENABLED", False)
"""Ativa reaÃ§Ãµes automÃ¡ticas nos canais de Instagram."""

INSTA_REPOST_ENABLED: bool = _env_bool("INSTA_REPOST_ENABLED", True)
"""Repostar posts do Instagram com botÃµes e apagar original."""

INSTA_BOYS_CHANNEL_ID: int = 1465762848281067591
"""Canal feed Instagram - boys (reaÃ§Ãµes automÃ¡ticas em fotos)."""

INSTA_GIRLS_CHANNEL_ID: int = 1465762852945137694
"""Canal feed Instagram - girls (reaÃ§Ãµes automÃ¡ticas em fotos)."""

INSTA_REACTION_EMOJI_IDS: tuple[int, ...] = (1419103087183790190, 1424419233961607248)
"""IDs de emojis para reagir em fotos nos canais Instagram."""

INSTA_REACTION_DELAY_SECONDS: float = 0.4
"""Delay entre o post e a reaÃ§Ã£o automÃ¡tica."""

INSTA_REACTION_MIN_INTERVAL_SECONDS: int = 10
"""Intervalo mÃ­nimo entre reaÃ§Ãµes no mesmo canal."""

INSTA_REACTION_CACHE_MAX: int = 2000
"""Tamanho mÃ¡ximo do cache para evitar reaÃ§Ãµes duplicadas."""


# ============================================================================
# Member Topic (Contador de Membros)
# ============================================================================

MEMBER_TOPIC_CHANNEL_ID: int = 1407381191535100027
"""Canal cujo tÃ³pico mostra total de membros (0 = desativado)."""

MEMBER_TOPIC_TEMPLATE: str = "MEMBROS : {count}"
"""Template do tÃ³pico com placeholder {count}."""

MEMBER_TOPIC_COOLDOWN_SECONDS: int = 180
"""Intervalo entre atualizaÃ§Ãµes do tÃ³pico."""

MEMBER_TOPIC_USE_EMOJI: bool = True
"""Se True, usa emojis numÃ©ricos no tÃ³pico."""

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
"""Mapa de dÃ­gitos para IDs de emojis numÃ©ricos."""

# ============================================================================
# Support Tickets
# ============================================================================

SUPPORT_FORM_CHANNEL_ID: int = _env_int("SUPPORT_FORM_CHANNEL_ID", 0)
"""Canal com formulÃ¡rio de suporte."""

SUPPORT_TICKET_CHANNEL_ID: int = _env_int("SUPPORT_TICKET_CHANNEL_ID", 0)
"""Canal base para criar tickets de suporte."""

SUPPORT_TICKET_LOG_CHANNEL_ID: int = _env_int("SUPPORT_TICKET_LOG_CHANNEL_ID", 0)
"""Canal de logs de tickets de suporte."""

SUPPORT_MENTION_STAFF: bool = _env_bool("SUPPORT_MENTION_STAFF", True)
"""Se True, menciona os cargos de staff quando ticket for criado."""

SUPPORT_REQUIRE_CLOSE_REASON: bool = _env_bool("SUPPORT_REQUIRE_CLOSE_REASON", False)
"""Se True, exige motivo ao fechar ticket."""

SUPPORT_LOCK_TO_CLAIMER: bool = _env_bool("SUPPORT_LOCK_TO_CLAIMER", False)
"""Se True, somente staff que assumiu pode responder no ticket."""

SUPPORT_BUSINESS_HOURS_START: str = _env_str("SUPPORT_BUSINESS_HOURS_START", "13:00")
"""Horario inicial de atendimento (HH:MM)."""

SUPPORT_BUSINESS_HOURS_END: str = _env_str("SUPPORT_BUSINESS_HOURS_END", "23:00")
"""Horario final de atendimento (HH:MM)."""

SUPPORT_ENFORCE_BUSINESS_HOURS: bool = _env_bool("SUPPORT_ENFORCE_BUSINESS_HOURS", False)
"""Se True, bloqueia abertura de ticket fora do horario definido."""

INSTA_VERIFICATION_BUSINESS_HOURS_START: str = _env_str(
    "INSTA_VERIFICATION_BUSINESS_HOURS_START", "13:00"
)
"""Horario inicial de atendimento para verificacao (HH:MM)."""

INSTA_VERIFICATION_BUSINESS_HOURS_END: str = _env_str(
    "INSTA_VERIFICATION_BUSINESS_HOURS_END", "23:00"
)
"""Horario final de atendimento para verificacao (HH:MM)."""

INSTA_VERIFICATION_ENFORCE_BUSINESS_HOURS: bool = _env_bool(
    "INSTA_VERIFICATION_ENFORCE_BUSINESS_HOURS", False
)
"""Se True, bloqueia abertura de verificacao fora do horario definido."""

# Instagram Verification
INSTA_VERIFICATION_FORM_CHANNEL_ID: int = _env_int("INSTA_VERIFICATION_FORM_CHANNEL_ID", 0)
"""Canal com formulÃ¡rio de verificaÃ§Ã£o Instagram."""

INSTA_VERIFICATION_TICKET_CHANNEL_ID: int = _env_int("INSTA_VERIFICATION_TICKET_CHANNEL_ID", 0)
"""Canal base para tickets de verificaÃ§Ã£o Instagram."""

INSTA_VERIFICATION_LOG_CHANNEL_ID: int = _env_int("INSTA_VERIFICATION_LOG_CHANNEL_ID", 0)
"""Canal de logs de verificaÃ§Ã£o Instagram."""

# Staff roles
SUPPORT_STAFF_ROLE_IDS: list[int] = _env_csv_ints("SUPPORT_STAFF_ROLE_IDS")
"""Cargos com permissÃ£o para responder tickets de suporte."""

INSTA_VERIFICATION_STAFF_ROLE_IDS: list[int] = _env_csv_ints("INSTA_VERIFICATION_STAFF_ROLE_IDS")
"""Cargos com permissÃ£o para respon der tickets de verificaÃ§Ã£o Instagram."""

# Embeds
SUPPORT_EMBED_TEXT: str = _env_str("SUPPORT_EMBED_TEXT", "")
"""Texto do embed para formulÃ¡rio de suporte."""

SUPPORT_EMBED_IMAGE_URL: str = _env_str("SUPPORT_EMBED_IMAGE_URL", "")
"""URL da imagem do embed de suporte."""

SUPPORT_EMBED_COLOR: str = _env_str("SUPPORT_EMBED_COLOR", "#5865f2")
"""Cor hexadecimal do embed de suporte."""

INSTA_VERIFICATION_EMBED_TEXT: str = _env_str("INSTA_VERIFICATION_EMBED_TEXT", "")
"""Texto do embed para formulÃ¡rio de verificaÃ§Ã£o Instagram."""

INSTA_VERIFICATION_EMBED_IMAGE_URL: str = _env_str("INSTA_VERIFICATION_EMBED_IMAGE_URL", "")
"""URL da imagem do embed de verificaÃ§Ã£o Instagram."""

INSTA_VERIFICATION_EMBED_COLOR: str = _env_str("INSTA_VERIFICATION_EMBED_COLOR", "#5865f2")
"""Cor hexadecimal do embed de verificaÃ§Ã£o Instagram."""

# Tipos de suporte
SUPPORT_TYPES: list[str] = _env_csv_strings(
    "SUPPORT_TYPES",
    [
        "DenÃºncias|Reportar um membro do servidor",
        "ApelaÃ§Ãµes|Recorrer de puniÃ§Ãµes recebidas",
        "Reportar Staff|Denunciar um membro da equipe",
        "RemoÃ§Ã£o de Cargo|Solicitar remoÃ§Ã£o de cargos",
    ],
)
"""Tipos de suporte disponÃ­veis (formato: Nome|DescriÃ§Ã£o)."""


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
VIP_EXPIRY_LOG_CHANNEL_ID: int = _env_int("VIP_EXPIRY_LOG_CHANNEL_ID", 0)
"""Canal dedicado para logs de contagem regressiva de expiracao VIP."""
VIP_RENEWAL_LOG_CHANNEL_ID: int = _env_int("VIP_RENEWAL_LOG_CHANNEL_ID", 0)
"""Canal dedicado para logs de renovacao/ativacao VIP."""
VIP_EXPIRY_NOTICE_DAYS: list[int] = sorted(
    {max(1, int(day)) for day in _env_csv_ints("VIP_EXPIRY_NOTICE_DAYS")},
    reverse=True,
) or [7, 3, 1]
"""Dias para avisos de contagem regressiva do VIP (ex.: 7,3,1)."""
VIP_EXPIRY_NOTICE_WINDOW_SECONDS: int = _env_int("VIP_EXPIRY_NOTICE_WINDOW_SECONDS", 3600)
"""Janela em segundos para disparar cada aviso sem perder o ponto exato."""

MP_ACCESS_TOKEN: str = _env_str("MP_ACCESS_TOKEN", "")
MP_WEBHOOK_SECRET: str = _env_str("MP_WEBHOOK_SECRET", "")
MP_ALLOW_UNSIGNED_WEBHOOKS: bool = _env_bool("MP_ALLOW_UNSIGNED_WEBHOOKS", False)
MP_ENV: str = (_env_str("MP_ENV", "sandbox") or "sandbox").lower()
MP_WEBHOOK_URL: str = _env_str("MP_WEBHOOK_URL", "")


# ============================================================================
# XP System
# ============================================================================

XP_ENABLED: bool = _env_bool("XP_ENABLED", False)
"""Ativa sistema de XP por mensagens, reaÃ§Ãµes e tempo em call."""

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
"""Ativa limpeza automÃ¡tica de chats de voz."""

VOICE_CHAT_CLEANUP_TIME: str = os.getenv("VOICE_CHAT_CLEANUP_TIME", "03:00")
"""Hora do dia para limpeza (HH:MM)."""

VOICE_CHAT_CLEANUP_TIMEZONE: str = os.getenv("VOICE_CHAT_CLEANUP_TIMEZONE", "America/Sao_Paulo")
"""Timezone para agendamento da limpeza."""

# ============================================================================
# Moderation & Limits
# ============================================================================

MUTE_WATCH_INTERVAL_SECONDS: int = 2
"""Intervalo para checar expiraÃ§Ã£o de mutes/castigos."""

INVITES_FETCH_COOLDOWN_SECONDS: int = 15
"""Cooldown para buscar convites do servidor."""

AUDIT_LOG_CACHE_SECONDS: int = 5
"""TTL do cache geral de audit log."""

CHANNEL_AUDIT_CACHE_SECONDS: int = 10
"""TTL do cache de audit log de canais."""

VOICE_AUDIT_DELAY_SECONDS: int = 6
"""Delay para consultar audit log de voz."""

VOICE_AUDIT_MAX_AGE_SECONDS: int = 20
"""Idade mÃ¡xima para aceitar eventos de audit log de voz."""

VOICE_AUDIT_STRICT: bool = False
"""Se True, exige correspondÃªncia mais strict no audit log de voz."""

VOICE_AUDIT_ALLOW_MULTI_DISCONNECT: bool = True
"""Se True, permite tratar mÃºltiplos disconnects."""

VOICE_CALL_MIN_SECONDS: int = 300
"""Tempo mÃ­nimo em call para contar no ranking."""

CLEAR_PURGE_LIMIT: int = 300
"""Limite mÃ¡ximo de mensagens por operaÃ§Ã£o de limpar."""

CLEAR_PURGE_BATCH_SIZE: int = 30
"""Tamanho do lote ao apagar mensagens."""

CLEAR_PURGE_BATCH_DELAY_SECONDS: int = 2
"""Delay entre lotes ao apagar mensagens."""

CALL_TIME_DELETE_SECONDS: int = 5
"""Tempo antes de apagar o top call do usuÃ¡rio que saiu do canal."""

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
    # Aplicar sobrescritas de configuraÃ§Ã£o local
    for _name in dir(_config_local):
        if _name.isupper() and _name != "TOKEN":
            globals()[_name] = getattr(_config_local, _name)


# ============================================================================
# Guild Database Defaults
# ============================================================================

# Valores padrÃ£o usado para criar configuraÃ§Ãµes de guild no SQLite.

DEFAULT_PREFIX: str = os.getenv("DEFAULT_PREFIX", "!")
"""Prefix padrÃ£o para comandos."""

DEFAULT_LANGUAGE: str = os.getenv("DEFAULT_LANGUAGE", "pt-BR")
"""Idioma padrÃ£o."""

DEFAULT_LOG_CHANNEL_ID: int = _env_int("DEFAULT_LOG_CHANNEL_ID", 0)
"""ID do canal de logs padrÃ£o."""

DEFAULT_COMMAND_CHANNEL_ID: int = _env_int("DEFAULT_COMMAND_CHANNEL_ID", COMMANDS_CHANNEL_ID)
"""ID do canal de comandos padrÃ£o."""

DEFAULT_WELCOME_CHANNEL_ID: int = _env_int("DEFAULT_WELCOME_CHANNEL_ID", WELCOME_CHANNEL_ID)
"""ID do canal de boas-vindas padrÃ£o."""

DEFAULT_RULES_CHANNEL_ID: int = _env_int("DEFAULT_RULES_CHANNEL_ID", RULES_CHANNEL_ID)
DEFAULT_BOOSTER_CHANNEL_ID: int = _env_int("DEFAULT_BOOSTER_CHANNEL_ID", BOOSTER_CHANNEL_ID)
DEFAULT_INFLUENCER_CHANNEL_ID: int = _env_int("DEFAULT_INFLUENCER_CHANNEL_ID", INFLUENCER_CHANNEL_ID)
DEFAULT_NOTIFICATIONS_CHANNEL_ID: int = _env_int("DEFAULT_NOTIFICATIONS_CHANNEL_ID", NOTIFICATIONS_CHANNEL_ID)
DEFAULT_NOTIFICATIONS_ROLE_ID: int = _env_int("DEFAULT_NOTIFICATIONS_ROLE_ID", NOTIFICATIONS_ROLE_ID)

# Embeds padrÃ£o
DEFAULT_RULES_EMBED_TEXT: str = os.getenv("DEFAULT_RULES_EMBED_TEXT", "").strip()
DEFAULT_RULES_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_RULES_EMBED_IMAGE_URL", "").strip()
DEFAULT_BOOSTER_EMBED_TEXT: str = os.getenv("DEFAULT_BOOSTER_EMBED_TEXT", "").strip()
DEFAULT_BOOSTER_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_BOOSTER_EMBED_IMAGE_URL", "").strip()
DEFAULT_INFLUENCER_EMBED_TEXT: str = os.getenv("DEFAULT_INFLUENCER_EMBED_TEXT", "").strip()
DEFAULT_INFLUENCER_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_INFLUENCER_EMBED_IMAGE_URL", "").strip()
DEFAULT_NOTIFICATIONS_EMBED_TEXT: str = os.getenv("DEFAULT_NOTIFICATIONS_EMBED_TEXT", "").strip()
DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL: str = os.getenv("DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL", "").strip()

# Cargos padrÃ£o
DEFAULT_CASTIGO_ROLE_ID: int = _env_int("DEFAULT_CASTIGO_ROLE_ID", CASTIGO_ROLE_ID)
DEFAULT_MUTED_ROLE_ID: int = _env_int("DEFAULT_MUTED_ROLE_ID", MUTADO_ROLE_ID)
DEFAULT_LOG_CATEGORY_ID: int = _env_int("DEFAULT_LOG_CATEGORY_ID", LOG_CATEGORY_ID)

# Timeouts padrÃ£o
DEFAULT_WELCOME_DELETE_SECONDS: int = _env_int("DEFAULT_WELCOME_DELETE_SECONDS", 15)
DEFAULT_COMMAND_DELETE_SECONDS: int = _env_int("DEFAULT_COMMAND_DELETE_SECONDS", 15)
DEFAULT_DEFAULT_TIMEOUT_MINUTES: int = _env_int("DEFAULT_DEFAULT_TIMEOUT_MINUTES", 0)

# Admin padrÃ£o
DEFAULT_ADMIN_USER_IDS: list[int] = _env_csv_ints("DEFAULT_ADMIN_USER_IDS")
DEFAULT_ADMIN_ROLE_IDS: list[int] = _env_csv_ints("DEFAULT_ADMIN_ROLE_IDS")

# MÃ³dulos ativados
DEFAULT_ENABLED_MODULES: list[str] = _env_csv_strings(
    "DEFAULT_ENABLED_MODULES",
    ["moderation", "welcome", "logs", "utilities"],
)

# Welcome message
WELCOME_MESSAGE_TEXT: str = os.getenv("WELCOME_MESSAGE_TEXT", "Bem Vindo(a) Ã  TDW")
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
DEFAULT_SUPPORT_MENTION_STAFF: bool = _env_bool(
    "DEFAULT_SUPPORT_MENTION_STAFF", SUPPORT_MENTION_STAFF
)
DEFAULT_SUPPORT_REQUIRE_CLOSE_REASON: bool = _env_bool(
    "DEFAULT_SUPPORT_REQUIRE_CLOSE_REASON", SUPPORT_REQUIRE_CLOSE_REASON
)
DEFAULT_SUPPORT_LOCK_TO_CLAIMER: bool = _env_bool(
    "DEFAULT_SUPPORT_LOCK_TO_CLAIMER", SUPPORT_LOCK_TO_CLAIMER
)
DEFAULT_SUPPORT_BUSINESS_HOURS_START: str = _env_str(
    "DEFAULT_SUPPORT_BUSINESS_HOURS_START", SUPPORT_BUSINESS_HOURS_START
)
DEFAULT_SUPPORT_BUSINESS_HOURS_END: str = _env_str(
    "DEFAULT_SUPPORT_BUSINESS_HOURS_END", SUPPORT_BUSINESS_HOURS_END
)
DEFAULT_SUPPORT_ENFORCE_BUSINESS_HOURS: bool = _env_bool(
    "DEFAULT_SUPPORT_ENFORCE_BUSINESS_HOURS", SUPPORT_ENFORCE_BUSINESS_HOURS
)
DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_START: str = _env_str(
    "DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_START",
    INSTA_VERIFICATION_BUSINESS_HOURS_START,
)
DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_END: str = _env_str(
    "DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_END",
    INSTA_VERIFICATION_BUSINESS_HOURS_END,
)
DEFAULT_INSTA_VERIFICATION_ENFORCE_BUSINESS_HOURS: bool = _env_bool(
    "DEFAULT_INSTA_VERIFICATION_ENFORCE_BUSINESS_HOURS",
    INSTA_VERIFICATION_ENFORCE_BUSINESS_HOURS,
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
DEFAULT_SUPPORT_EMBED_COLOR: str = _env_str(
    "DEFAULT_SUPPORT_EMBED_COLOR", SUPPORT_EMBED_COLOR
)
DEFAULT_INSTA_VERIFICATION_EMBED_TEXT: str = _env_str(
    "DEFAULT_INSTA_VERIFICATION_EMBED_TEXT", INSTA_VERIFICATION_EMBED_TEXT
)
DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL: str = _env_str(
    "DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL", INSTA_VERIFICATION_EMBED_IMAGE_URL
)
DEFAULT_INSTA_VERIFICATION_EMBED_COLOR: str = _env_str(
    "DEFAULT_INSTA_VERIFICATION_EMBED_COLOR", INSTA_VERIFICATION_EMBED_COLOR
)
DEFAULT_SUPPORT_TYPES: list[str] = _env_csv_strings("DEFAULT_SUPPORT_TYPES", SUPPORT_TYPES)

# Cor global de embed
DEFAULT_EMBED_COLOR: str = _env_str("DEFAULT_EMBED_COLOR", "#5865f2")
"""Cor hexadecimal padrão para embeds do bot."""

# VIP defaults
DEFAULT_VIP_ROLE_IDS: list[int] = _env_csv_ints("DEFAULT_VIP_ROLE_IDS")
DEFAULT_SHAWTY_ROLE_ID: int = _env_int("DEFAULT_SHAWTY_ROLE_ID", SHAWTY_ROLE_ID)
DEFAULT_VIP_CALL_LIMIT: int = _env_int("DEFAULT_VIP_CALL_LIMIT", VIP_CALL_LIMIT)
DEFAULT_VIP_EXPIRY_LOG_CHANNEL_ID: int = _env_int(
    "DEFAULT_VIP_EXPIRY_LOG_CHANNEL_ID",
    VIP_EXPIRY_LOG_CHANNEL_ID,
)
DEFAULT_VIP_RENEWAL_LOG_CHANNEL_ID: int = _env_int(
    "DEFAULT_VIP_RENEWAL_LOG_CHANNEL_ID",
    VIP_RENEWAL_LOG_CHANNEL_ID,
)
DEFAULT_VIP_EXPIRY_NOTICE_DAYS: list[int] = sorted(
    {max(1, int(day)) for day in _env_csv_ints("DEFAULT_VIP_EXPIRY_NOTICE_DAYS")},
    reverse=True,
) or list(VIP_EXPIRY_NOTICE_DAYS)
DEFAULT_VIP_EXPIRY_NOTICE_WINDOW_SECONDS: int = _env_int(
    "DEFAULT_VIP_EXPIRY_NOTICE_WINDOW_SECONDS",
    VIP_EXPIRY_NOTICE_WINDOW_SECONDS,
)
DEFAULT_VIP_SETTINGS: dict = {}

# Anti-Bot defaults
DEFAULT_ANTI_BOT_ENABLED: bool = _env_bool("DEFAULT_ANTI_BOT_ENABLED", False)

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

# Warn System defaults
DEFAULT_WARN_LIMIT: int = _env_int("DEFAULT_WARN_LIMIT", 3)
DEFAULT_WARN_ACTION: str = os.getenv("DEFAULT_WARN_ACTION", "timeout").strip() or "timeout"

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

