import os

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if load_dotenv:
    load_dotenv(os.path.join(_BASE_DIR, ".env"), override=True)


# ------------------------------
# Env helpers
# ------------------------------

def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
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
    raw = os.getenv(name, "")
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    values = []
    for part in parts:
        if part.isdigit():
            values.append(int(part))
    return values


def _env_csv_strings(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if raw is None:
        return list(default)
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return parts or list(default)


# ------------------------------
# Core runtime
# ------------------------------

TOKEN = os.getenv("DISCORD_TOKEN", "").strip().strip('"').strip("'")
DISABLE_LOCK = _env_bool("DISABLE_LOCK", False)

# ------------------------------
# Panel
# ------------------------------

PANEL_SECRET = os.getenv("PANEL_SECRET", "")
PANEL_HOST = os.getenv("PANEL_HOST") or os.getenv("HOST", "127.0.0.1")
PANEL_PORT = _env_int("PANEL_PORT", _env_int("PORT", 8000))
PANEL_COOKIE_SECURE = _env_bool("PANEL_COOKIE_SECURE", False)
PANEL_SESSION_SECONDS = _env_int("PANEL_SESSION_SECONDS", 3600)
PANEL_PUBLIC_URL = os.getenv("PANEL_PUBLIC_URL", "").strip().rstrip("/")
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "").strip()
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "").strip()
PANEL_ALLOWED_EMAILS = _env_csv_strings("PANEL_ALLOWED_EMAILS", [])
PANEL_ALLOWED_DISCORD_IDS = _env_csv_strings("PANEL_ALLOWED_DISCORD_IDS", [])
PANEL_ACCESS_CODES = _env_csv_strings("PANEL_ACCESS_CODES", [])


# ------------------------------
# Channels and logs
# ------------------------------

# Canal de boas-vindas onde o bot envia a mensagem de entrada.
# Use 0 para o bot escolher automaticamente (canal do sistema ou primeiro canal permitido).
WELCOME_CHANNEL_ID = _env_int("WELCOME_CHANNEL_ID", 1407381191535100027)

# Canal de regras (embed da comunidade).
RULES_CHANNEL_ID = _env_int("RULES_CHANNEL_ID", 0)
RULES_IMAGE_PATH = os.path.join(_BASE_DIR, "assets", "regras.png")

# Canal de booster (embed de vantagens).
BOOSTER_CHANNEL_ID = _env_int("BOOSTER_CHANNEL_ID", 0)
BOOSTER_IMAGE_PATH = os.path.join(_BASE_DIR, "assets", "boosters.png")

# Canal de influencer (embed de requisitos/beneficios).
INFLUENCER_CHANNEL_ID = _env_int("INFLUENCER_CHANNEL_ID", 0)
INFLUENCER_IMAGE_PATH = os.path.join(_BASE_DIR, "assets", "parcerias.png")

# Canal de notificacoes (embed com botao).
NOTIFICATIONS_CHANNEL_ID = _env_int("NOTIFICATIONS_CHANNEL_ID", 0)
NOTIFICATIONS_ROLE_ID = _env_int("NOTIFICATIONS_ROLE_ID", 0)
NOTIFICATIONS_IMAGE_PATH = os.path.join(_BASE_DIR, "assets", "notificar.png")

# Canal principal para comandos de moderacao.
# Se o comando for usado em outro canal, o bot avisa e nao executa (exceto /limpar).
# Use o ID ou o nome do canal (sem #). Se ambos estiverem vazios, libera em qualquer canal.
COMMANDS_CHANNEL_ID = _env_int("COMMANDS_CHANNEL_ID", 1407381361278582865)
# Nome do canal de comandos (sem #). Usado quando COMMANDS_CHANNEL_ID = 0.
COMMANDS_CHANNEL_NAME = os.getenv("COMMANDS_CHANNEL_NAME", "????comandos")

# Categoria onde os canais de logs serao criados automaticamente (ex.: logs-entrada, logs-saida).
# O bot precisa de permissao para criar canais dentro dessa categoria.
LOG_CATEGORY_ID = _env_int("LOG_CATEGORY_ID", 1421516677929242818)

# ------------------------------
# Instagram reactions
# ------------------------------

# Ativar reacoes automaticas nos canais de Instagram.
INSTA_REACTIONS_ENABLED = _env_bool("INSTA_REACTIONS_ENABLED", False)
# Repostar posts do Instagram com botoes e apagar o original.
INSTA_REPOST_ENABLED = _env_bool("INSTA_REPOST_ENABLED", True)

# Canais de feed do Instagram (reacoes automaticas em fotos).
INSTA_BOYS_CHANNEL_ID = 1465762848281067591
INSTA_GIRLS_CHANNEL_ID = 1465762852945137694
# Emojis para reagir em fotos nesses canais (IDs de emoji).
INSTA_REACTION_EMOJI_IDS = (1419103087183790190, 1424419233961607248)
# Tempo entre o post e a reacao automatica.
INSTA_REACTION_DELAY_SECONDS = 0.4
# Intervalo minimo entre reacoes no mesmo canal.
INSTA_REACTION_MIN_INTERVAL_SECONDS = 10
# Cache maximo para evitar reagir repetido.
INSTA_REACTION_CACHE_MAX = 2000

# ------------------------------
# Member topic
# ------------------------------

# Canal cujo assunto mostra o total de membros.
# Use o ID de um canal de texto; se for 0, essa funcionalidade fica desativada.
MEMBER_TOPIC_CHANNEL_ID = 1407381191535100027
# Texto do assunto com o total de membros.
MEMBER_TOPIC_TEMPLATE = "MEMBROS TDW: {count}"
# Cooldown entre atualizacoes do assunto.
MEMBER_TOPIC_COOLDOWN_SECONDS = 180
# Se true, usa emojis numericos no assunto.
MEMBER_TOPIC_USE_EMOJI = True
# Mapa de digitos para emojis (string -> emoji id).
MEMBER_TOPIC_DIGIT_EMOJI_IDS = {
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

# ------------------------------
# Support tickets
# ------------------------------

SUPPORT_FORM_CHANNEL_ID = _env_int("SUPPORT_FORM_CHANNEL_ID", 0)
SUPPORT_TICKET_CHANNEL_ID = _env_int("SUPPORT_TICKET_CHANNEL_ID", 0)
SUPPORT_STAFF_ROLE_IDS = _env_csv_ints("SUPPORT_STAFF_ROLE_IDS")
SUPPORT_TYPES = _env_csv_strings(
    "SUPPORT_TYPES",
    [
        "Denúncias|Reportar um membro do servidor",
        "Apelações|Recorrer de punições recebidas",
        "Reportar Staff|Denunciar um membro da equipe",
        "Remoção de Cargo|Solicitar remoção de cargos",
    ],
)

# ------------------------------
# XP
# ------------------------------

# Sistema de XP por mensagens, reacoes e tempo em call.
XP_ENABLED = _env_bool("XP_ENABLED", False)
XP_MESSAGE_POINTS = _env_int("XP_MESSAGE_POINTS", 5)
XP_MESSAGE_BATCH_SIZE = _env_int("XP_MESSAGE_BATCH_SIZE", 5)
XP_MESSAGE_BATCH_POINTS = _env_int("XP_MESSAGE_BATCH_POINTS", 10)
XP_MESSAGE_COOLDOWN_SECONDS = _env_int("XP_MESSAGE_COOLDOWN_SECONDS", 30)
XP_VOICE_POINTS_PER_HOUR = _env_int("XP_VOICE_POINTS_PER_HOUR", 60)

# ------------------------------
# Voice chat cleanup
# ------------------------------

VOICE_CHAT_CLEANUP_ENABLED = _env_bool("VOICE_CHAT_CLEANUP_ENABLED", False)
VOICE_CHAT_CLEANUP_TIME = os.getenv("VOICE_CHAT_CLEANUP_TIME", "03:00")
VOICE_CHAT_CLEANUP_TIMEZONE = os.getenv(
    "VOICE_CHAT_CLEANUP_TIMEZONE", "America/Sao_Paulo"
)

# ------------------------------
# Runtime sync/debug
# ------------------------------

# Opcional: sincroniza comandos apenas neste servidor.
# Isso faz os comandos aparecerem instantaneamente (sync de guild).
GUILD_ID = 1407363296327237702
# Modo debug (liga logs/avisos extras).
DEBUG = True
# Se true, remove comandos globais ao sincronizar.
CLEAR_GLOBAL_COMMANDS = False

# ------------------------------
# Moderation and limits
# ------------------------------

# Intervalo para checar expiracao de mute/castigo.
MUTE_WATCH_INTERVAL_SECONDS = 2
# Cooldown para buscar convites do servidor.
INVITES_FETCH_COOLDOWN_SECONDS = 15
# Cache para audit log geral.
AUDIT_LOG_CACHE_SECONDS = 5
# Cache para audit log de canais.
CHANNEL_AUDIT_CACHE_SECONDS = 10
# Delay para consultar audit log de voz.
VOICE_AUDIT_DELAY_SECONDS = 6
# Idade maxima para aceitar eventos de audit log de voz.
VOICE_AUDIT_MAX_AGE_SECONDS = 20
# Se true, exige correspondencia mais strict no audit log de voz.
VOICE_AUDIT_STRICT = False
# Se true, permite tratar multiplos disconnects.
VOICE_AUDIT_ALLOW_MULTI_DISCONNECT = True
# Tempo minimo em call para contar no ranking.
VOICE_CALL_MIN_SECONDS = 300
# Limite maximo de mensagens por operacao de limpar.
CLEAR_PURGE_LIMIT = 300
# Tamanho do lote ao apagar mensagens.
CLEAR_PURGE_BATCH_SIZE = 30
# Delay entre lotes ao apagar mensagens.
CLEAR_PURGE_BATCH_DELAY_SECONDS = 2
# Tempo em segundos antes de apagar o top call da pessoa que saiu do canal.
CALL_TIME_DELETE_SECONDS = 5
# Tempo em segundos antes de apagar o top 5 call em canais.
TOP_CALL_DELETE_SECONDS = 240

# ------------------------------
# Roles
# ------------------------------

# Cargos de castigo (sem escrever nem falar) e de mute (apenas sem falar).
# Se o ID estiver errado, o bot tenta encontrar pelo nome.
CASTIGO_ROLE_ID = 1460778864308392030
# Cargo de mute (apenas sem falar).
MUTADO_ROLE_ID = 1428512295775895622

# ------------------------------
# Local overrides
# ------------------------------

try:
    import config_local as _config_local
except ImportError:
    _config_local = None

if _config_local:
    for _name in dir(_config_local):
        if _name.isupper() and _name != "TOKEN":
            globals()[_name] = getattr(_config_local, _name)

# ------------------------------
# Defaults used for guild config
# ------------------------------

# Defaults usados para criar configuracoes de guild no SQLite.
DEFAULT_PREFIX = os.getenv("DEFAULT_PREFIX", "!")
DEFAULT_LANGUAGE = os.getenv("DEFAULT_LANGUAGE", "pt-BR")
DEFAULT_LOG_CHANNEL_ID = _env_int("DEFAULT_LOG_CHANNEL_ID", 0)
DEFAULT_COMMAND_CHANNEL_ID = _env_int("DEFAULT_COMMAND_CHANNEL_ID", COMMANDS_CHANNEL_ID)
DEFAULT_WELCOME_CHANNEL_ID = _env_int("DEFAULT_WELCOME_CHANNEL_ID", WELCOME_CHANNEL_ID)
DEFAULT_RULES_CHANNEL_ID = _env_int("DEFAULT_RULES_CHANNEL_ID", RULES_CHANNEL_ID)
DEFAULT_BOOSTER_CHANNEL_ID = _env_int("DEFAULT_BOOSTER_CHANNEL_ID", BOOSTER_CHANNEL_ID)
DEFAULT_INFLUENCER_CHANNEL_ID = _env_int("DEFAULT_INFLUENCER_CHANNEL_ID", INFLUENCER_CHANNEL_ID)
DEFAULT_NOTIFICATIONS_CHANNEL_ID = _env_int(
    "DEFAULT_NOTIFICATIONS_CHANNEL_ID",
    NOTIFICATIONS_CHANNEL_ID,
)
DEFAULT_NOTIFICATIONS_ROLE_ID = _env_int(
    "DEFAULT_NOTIFICATIONS_ROLE_ID",
    NOTIFICATIONS_ROLE_ID,
)
DEFAULT_RULES_EMBED_TEXT = os.getenv("DEFAULT_RULES_EMBED_TEXT", "").strip()
DEFAULT_RULES_EMBED_IMAGE_URL = os.getenv("DEFAULT_RULES_EMBED_IMAGE_URL", "").strip()
DEFAULT_BOOSTER_EMBED_TEXT = os.getenv("DEFAULT_BOOSTER_EMBED_TEXT", "").strip()
DEFAULT_BOOSTER_EMBED_IMAGE_URL = os.getenv("DEFAULT_BOOSTER_EMBED_IMAGE_URL", "").strip()
DEFAULT_INFLUENCER_EMBED_TEXT = os.getenv("DEFAULT_INFLUENCER_EMBED_TEXT", "").strip()
DEFAULT_INFLUENCER_EMBED_IMAGE_URL = os.getenv("DEFAULT_INFLUENCER_EMBED_IMAGE_URL", "").strip()
DEFAULT_NOTIFICATIONS_EMBED_TEXT = os.getenv("DEFAULT_NOTIFICATIONS_EMBED_TEXT", "").strip()
DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL = os.getenv("DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL", "").strip()
DEFAULT_CASTIGO_ROLE_ID = _env_int("DEFAULT_CASTIGO_ROLE_ID", CASTIGO_ROLE_ID)
DEFAULT_MUTED_ROLE_ID = _env_int("DEFAULT_MUTED_ROLE_ID", MUTADO_ROLE_ID)
DEFAULT_LOG_CATEGORY_ID = _env_int("DEFAULT_LOG_CATEGORY_ID", LOG_CATEGORY_ID)
DEFAULT_WELCOME_DELETE_SECONDS = _env_int("DEFAULT_WELCOME_DELETE_SECONDS", 15)
DEFAULT_COMMAND_DELETE_SECONDS = _env_int("DEFAULT_COMMAND_DELETE_SECONDS", 15)
DEFAULT_DEFAULT_TIMEOUT_MINUTES = _env_int("DEFAULT_DEFAULT_TIMEOUT_MINUTES", 0)
DEFAULT_ADMIN_USER_IDS = _env_csv_ints("DEFAULT_ADMIN_USER_IDS")
DEFAULT_ADMIN_ROLE_IDS = _env_csv_ints("DEFAULT_ADMIN_ROLE_IDS")
DEFAULT_ENABLED_MODULES = _env_csv_strings(
    "DEFAULT_ENABLED_MODULES",
    ["moderation", "welcome", "logs", "utilities"],
)
WELCOME_MESSAGE_TEXT = os.getenv("WELCOME_MESSAGE_TEXT", "Bem Vindo(a) à TDW")
WELCOME_MESSAGE_PREFIX = os.getenv("WELCOME_MESSAGE_PREFIX", "<:tdw:1424419272922366123>")
DEFAULT_WELCOME_MESSAGE_TEXT = os.getenv("DEFAULT_WELCOME_MESSAGE_TEXT", WELCOME_MESSAGE_TEXT)
DEFAULT_WELCOME_MESSAGE_PREFIX = os.getenv("DEFAULT_WELCOME_MESSAGE_PREFIX", WELCOME_MESSAGE_PREFIX)
DEFAULT_INVITES_FETCH_COOLDOWN_SECONDS = _env_int(
    "DEFAULT_INVITES_FETCH_COOLDOWN_SECONDS", INVITES_FETCH_COOLDOWN_SECONDS
)
DEFAULT_AUDIT_LOG_CACHE_SECONDS = _env_int(
    "DEFAULT_AUDIT_LOG_CACHE_SECONDS", AUDIT_LOG_CACHE_SECONDS
)
DEFAULT_CHANNEL_AUDIT_CACHE_SECONDS = _env_int(
    "DEFAULT_CHANNEL_AUDIT_CACHE_SECONDS", CHANNEL_AUDIT_CACHE_SECONDS
)
DEFAULT_VOICE_AUDIT_DELAY_SECONDS = _env_int(
    "DEFAULT_VOICE_AUDIT_DELAY_SECONDS", VOICE_AUDIT_DELAY_SECONDS
)
DEFAULT_VOICE_AUDIT_MAX_AGE_SECONDS = _env_int(
    "DEFAULT_VOICE_AUDIT_MAX_AGE_SECONDS", VOICE_AUDIT_MAX_AGE_SECONDS
)
DEFAULT_VOICE_AUDIT_STRICT = _env_bool("DEFAULT_VOICE_AUDIT_STRICT", VOICE_AUDIT_STRICT)
DEFAULT_VOICE_AUDIT_ALLOW_MULTI_DISCONNECT = _env_bool(
    "DEFAULT_VOICE_AUDIT_ALLOW_MULTI_DISCONNECT", VOICE_AUDIT_ALLOW_MULTI_DISCONNECT
)
DEFAULT_VOICE_CALL_MIN_SECONDS = _env_int(
    "DEFAULT_VOICE_CALL_MIN_SECONDS", VOICE_CALL_MIN_SECONDS
)
DEFAULT_CLEAR_PURGE_LIMIT = _env_int("DEFAULT_CLEAR_PURGE_LIMIT", CLEAR_PURGE_LIMIT)
DEFAULT_CLEAR_PURGE_BATCH_SIZE = _env_int(
    "DEFAULT_CLEAR_PURGE_BATCH_SIZE", CLEAR_PURGE_BATCH_SIZE
)
DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS = _env_int(
    "DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS", CLEAR_PURGE_BATCH_DELAY_SECONDS
)
DEFAULT_CALL_TIME_DELETE_SECONDS = _env_int(
    "DEFAULT_CALL_TIME_DELETE_SECONDS", CALL_TIME_DELETE_SECONDS
)
DEFAULT_TOP_CALL_DELETE_SECONDS = _env_int("DEFAULT_TOP_CALL_DELETE_SECONDS", TOP_CALL_DELETE_SECONDS)
DEFAULT_INSTA_BOYS_CHANNEL_ID = _env_int(
    "DEFAULT_INSTA_BOYS_CHANNEL_ID", INSTA_BOYS_CHANNEL_ID
)
DEFAULT_INSTA_GIRLS_CHANNEL_ID = _env_int(
    "DEFAULT_INSTA_GIRLS_CHANNEL_ID", INSTA_GIRLS_CHANNEL_ID
)
DEFAULT_INSTA_REACTION_EMOJI_IDS = _env_csv_ints(
    "DEFAULT_INSTA_REACTION_EMOJI_IDS"
) or list(INSTA_REACTION_EMOJI_IDS)
DEFAULT_INSTA_REACTION_DELAY_SECONDS = _env_float(
    "DEFAULT_INSTA_REACTION_DELAY_SECONDS", INSTA_REACTION_DELAY_SECONDS
)
DEFAULT_INSTA_REACTION_MIN_INTERVAL_SECONDS = _env_int(
    "DEFAULT_INSTA_REACTION_MIN_INTERVAL_SECONDS", INSTA_REACTION_MIN_INTERVAL_SECONDS
)
DEFAULT_INSTA_REACTION_CACHE_MAX = _env_int(
    "DEFAULT_INSTA_REACTION_CACHE_MAX", INSTA_REACTION_CACHE_MAX
)
DEFAULT_MEMBER_TOPIC_CHANNEL_ID = _env_int(
    "DEFAULT_MEMBER_TOPIC_CHANNEL_ID", MEMBER_TOPIC_CHANNEL_ID
)
DEFAULT_MEMBER_TOPIC_TEMPLATE = os.getenv("DEFAULT_MEMBER_TOPIC_TEMPLATE", MEMBER_TOPIC_TEMPLATE)
DEFAULT_MEMBER_TOPIC_COOLDOWN_SECONDS = _env_int(
    "DEFAULT_MEMBER_TOPIC_COOLDOWN_SECONDS", MEMBER_TOPIC_COOLDOWN_SECONDS
)
DEFAULT_MEMBER_TOPIC_USE_EMOJI = _env_bool(
    "DEFAULT_MEMBER_TOPIC_USE_EMOJI", MEMBER_TOPIC_USE_EMOJI
)
DEFAULT_MEMBER_TOPIC_DIGIT_EMOJI_IDS = MEMBER_TOPIC_DIGIT_EMOJI_IDS
DEFAULT_SUPPORT_FORM_CHANNEL_ID = _env_int(
    "DEFAULT_SUPPORT_FORM_CHANNEL_ID", SUPPORT_FORM_CHANNEL_ID
)
DEFAULT_SUPPORT_TICKET_CHANNEL_ID = _env_int(
    "DEFAULT_SUPPORT_TICKET_CHANNEL_ID", SUPPORT_TICKET_CHANNEL_ID
)
DEFAULT_SUPPORT_STAFF_ROLE_IDS = _env_csv_ints("DEFAULT_SUPPORT_STAFF_ROLE_IDS")
DEFAULT_SUPPORT_TYPES = _env_csv_strings("DEFAULT_SUPPORT_TYPES", SUPPORT_TYPES)
DEFAULT_ANTI_SPAM_ENABLED = _env_bool("DEFAULT_ANTI_SPAM_ENABLED", True)
DEFAULT_ANTI_SPAM_MESSAGE_LIMIT = _env_int("DEFAULT_ANTI_SPAM_MESSAGE_LIMIT", 6)
DEFAULT_ANTI_SPAM_WINDOW_SECONDS = _env_int("DEFAULT_ANTI_SPAM_WINDOW_SECONDS", 10)
DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES = _env_int("DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES", 2)
DEFAULT_ANTI_SPAM_DELETE_MESSAGES = _env_bool("DEFAULT_ANTI_SPAM_DELETE_MESSAGES", True)
DEFAULT_ANTI_SPAM_LOG = _env_bool("DEFAULT_ANTI_SPAM_LOG", True)
DEFAULT_ANTI_CRASH_ENABLED = _env_bool("DEFAULT_ANTI_CRASH_ENABLED", True)
DEFAULT_ANTI_CRASH_LOG = _env_bool("DEFAULT_ANTI_CRASH_LOG", True)
# Protecao contra exclusao em massa de cargos
DEFAULT_ANTI_ROLE_DELETE_ENABLED = _env_bool("DEFAULT_ANTI_ROLE_DELETE_ENABLED", False)
DEFAULT_ANTI_ROLE_DELETE_LIMIT = _env_int("DEFAULT_ANTI_ROLE_DELETE_LIMIT", 3)
DEFAULT_ANTI_ROLE_DELETE_WINDOW_MINUTES = _env_int(
    "DEFAULT_ANTI_ROLE_DELETE_WINDOW_MINUTES", 1
)
DEFAULT_ANTI_ROLE_DELETE_LOG_CHANNEL_ID = _env_int(
    "DEFAULT_ANTI_ROLE_DELETE_LOG_CHANNEL_ID", 0
)
DEFAULT_ANTI_ROLE_DELETE_ACTION = os.getenv(
    "DEFAULT_ANTI_ROLE_DELETE_ACTION", "remove_roles"
).strip() or "remove_roles"
# Protecao contra kick em massa
DEFAULT_ANTI_KICK_ENABLED = _env_bool("DEFAULT_ANTI_KICK_ENABLED", False)
DEFAULT_ANTI_KICK_LIMIT = _env_int("DEFAULT_ANTI_KICK_LIMIT", 3)
DEFAULT_ANTI_KICK_WINDOW_MINUTES = _env_int("DEFAULT_ANTI_KICK_WINDOW_MINUTES", 1)
DEFAULT_ANTI_KICK_LOG_CHANNEL_ID = _env_int("DEFAULT_ANTI_KICK_LOG_CHANNEL_ID", 0)
DEFAULT_ANTI_KICK_ACTION = os.getenv("DEFAULT_ANTI_KICK_ACTION", "remove_roles").strip() or "remove_roles"
# Protecao contra ban em massa
DEFAULT_ANTI_BAN_ENABLED = _env_bool("DEFAULT_ANTI_BAN_ENABLED", False)
DEFAULT_ANTI_BAN_LIMIT = _env_int("DEFAULT_ANTI_BAN_LIMIT", 3)
DEFAULT_ANTI_BAN_WINDOW_MINUTES = _env_int("DEFAULT_ANTI_BAN_WINDOW_MINUTES", 1)
DEFAULT_ANTI_BAN_LOG_CHANNEL_ID = _env_int("DEFAULT_ANTI_BAN_LOG_CHANNEL_ID", 0)
DEFAULT_ANTI_BAN_ACTION = os.getenv("DEFAULT_ANTI_BAN_ACTION", "remove_roles").strip() or "remove_roles"
# Protecao contra exclusao de canais em massa
DEFAULT_ANTI_CHANNEL_DELETE_ENABLED = _env_bool("DEFAULT_ANTI_CHANNEL_DELETE_ENABLED", False)
DEFAULT_ANTI_CHANNEL_DELETE_LIMIT = _env_int("DEFAULT_ANTI_CHANNEL_DELETE_LIMIT", 3)
DEFAULT_ANTI_CHANNEL_DELETE_WINDOW_MINUTES = _env_int(
    "DEFAULT_ANTI_CHANNEL_DELETE_WINDOW_MINUTES", 1
)
DEFAULT_ANTI_CHANNEL_DELETE_LOG_CHANNEL_ID = _env_int(
    "DEFAULT_ANTI_CHANNEL_DELETE_LOG_CHANNEL_ID", 0
)
DEFAULT_ANTI_CHANNEL_DELETE_ACTION = os.getenv(
    "DEFAULT_ANTI_CHANNEL_DELETE_ACTION", "remove_roles"
).strip() or "remove_roles"
# Bloqueio de contas novas
DEFAULT_MIN_ACCOUNT_AGE_ENABLED = _env_bool("DEFAULT_MIN_ACCOUNT_AGE_ENABLED", False)
DEFAULT_MIN_ACCOUNT_AGE_DAYS = _env_int("DEFAULT_MIN_ACCOUNT_AGE_DAYS", 0)
# XP defaults
DEFAULT_XP_ENABLED = _env_bool("DEFAULT_XP_ENABLED", XP_ENABLED)
DEFAULT_XP_MESSAGE_POINTS = _env_int("DEFAULT_XP_MESSAGE_POINTS", XP_MESSAGE_POINTS)
DEFAULT_XP_MESSAGE_BATCH_SIZE = _env_int(
    "DEFAULT_XP_MESSAGE_BATCH_SIZE", XP_MESSAGE_BATCH_SIZE
)
DEFAULT_XP_MESSAGE_BATCH_POINTS = _env_int(
    "DEFAULT_XP_MESSAGE_BATCH_POINTS", XP_MESSAGE_BATCH_POINTS
)
DEFAULT_XP_MESSAGE_COOLDOWN_SECONDS = _env_int(
    "DEFAULT_XP_MESSAGE_COOLDOWN_SECONDS", XP_MESSAGE_COOLDOWN_SECONDS
)
DEFAULT_XP_VOICE_POINTS_PER_HOUR = _env_int(
    "DEFAULT_XP_VOICE_POINTS_PER_HOUR", XP_VOICE_POINTS_PER_HOUR
)
# Voice chat cleanup defaults
DEFAULT_VOICE_CHAT_CLEANUP_ENABLED = _env_bool(
    "DEFAULT_VOICE_CHAT_CLEANUP_ENABLED", VOICE_CHAT_CLEANUP_ENABLED
)
DEFAULT_VOICE_CHAT_CLEANUP_TIME = os.getenv(
    "DEFAULT_VOICE_CHAT_CLEANUP_TIME", VOICE_CHAT_CLEANUP_TIME
)
DEFAULT_VOICE_CHAT_CLEANUP_TIMEZONE = os.getenv(
    "DEFAULT_VOICE_CHAT_CLEANUP_TIMEZONE", VOICE_CHAT_CLEANUP_TIMEZONE
)
# Comandos slash ativos no servidor (demais ficam apenas no prefixo).
DEFAULT_SLASH_ENABLED_COMMANDS = _env_csv_strings(
    "DEFAULT_SLASH_ENABLED_COMMANDS",
    ["perfil", "tempo-call", "top-xp"],
)
# Controle de cargos por comando (nome -> lista de role IDs)
DEFAULT_COMMAND_ROLE_IDS: dict[str, list[int]] = {}
