import os

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Caminho local para ler o token salvo em arquivo (token_local.txt).
_LOCAL_TOKEN_PATH = os.path.join(_BASE_DIR, "token_local.txt")

def _read_local_token(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


# Token precedence: env DISCORD_TOKEN, then config_local.TOKEN, then token_local.txt.
TOKEN = os.getenv("DISCORD_TOKEN", "")

# Canal de boas-vindas onde o bot envia a mensagem de entrada.
# Use 0 para o bot escolher automaticamente (canal do sistema ou primeiro canal permitido).
WELCOME_CHANNEL_ID = 1407381191535100027

# Canal principal para comandos de moderacao.
# Se o comando for usado em outro canal, o bot avisa e nao executa (exceto /limpar).
# Use o ID ou o nome do canal (sem #). Se ambos estiverem vazios, libera em qualquer canal.
COMMANDS_CHANNEL_ID = 0
# Nome do canal de comandos (sem #). Usado quando COMMANDS_CHANNEL_ID = 0.
COMMANDS_CHANNEL_NAME = "🖥️┃comandos"

# Categoria onde os canais de logs serao criados automaticamente (ex.: logs-entrada, logs-saida).
# O bot precisa de permissao para criar canais dentro dessa categoria.
LOG_CATEGORY_ID = 1421516677929242818

# Canais de feed do Instagram (reacoes automaticas em fotos).
INSTA_BOYS_CHANNEL_ID = 1418321388749721680
INSTA_GIRLS_CHANNEL_ID = 1418321446111019059
# Emojis para reagir em fotos nesses canais (IDs de emoji).
INSTA_REACTION_EMOJI_IDS = (1419103087183790190, 1424419233961607248)
# Tempo entre o post e a reacao automatica.
INSTA_REACTION_DELAY_SECONDS = 0.4
# Intervalo minimo entre reacoes no mesmo canal.
INSTA_REACTION_MIN_INTERVAL_SECONDS = 10
# Cache maximo para evitar reagir repetido.
INSTA_REACTION_CACHE_MAX = 2000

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

# Opcional: sincroniza comandos apenas neste servidor.
# Isso faz os comandos aparecerem instantaneamente (sync de guild).
GUILD_ID = 1407363296327237702
# Modo debug (liga logs/avisos extras).
DEBUG = True
# Se true, remove comandos globais ao sincronizar.
CLEAR_GLOBAL_COMMANDS = False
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

# Cargos de castigo (sem escrever nem falar) e de mute (apenas sem falar).
# Se o ID estiver errado, o bot tenta encontrar pelo nome.
CASTIGO_ROLE_ID = 1460778864308392030
# Cargo de mute (apenas sem falar).
MUTADO_ROLE_ID = 1428512295775895622
# Nomes usados para fallback quando o ID nao existe.
CASTIGO_ROLE_NAME = "Castigo"
MUTADO_ROLE_NAME = "mutadokkkj"

try:
    import config_local as _config_local
except ImportError:
    _config_local = None

if _config_local:
    _local_token = getattr(_config_local, "TOKEN", "")
    if not TOKEN and _local_token:
        TOKEN = _local_token
    for _name in dir(_config_local):
        if _name.isupper() and _name != "TOKEN":
            globals()[_name] = getattr(_config_local, _name)

if not TOKEN and os.path.exists(_LOCAL_TOKEN_PATH):
    TOKEN = _read_local_token(_LOCAL_TOKEN_PATH)
