"""
Módulo principal do Discord Bot.

Gerencia a inicialização, lock de processo, logging e execução do bot.
"""

import atexit
import ctypes
import logging
import os
import sys
from pathlib import Path

import config
from db import migrations
from app.bot_instance import bot
from utils.logger import get_logger

import app.commands  # noqa: F401
import app.events  # noqa: F401

# Constantes
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
BOT_LOCK_FILENAME = "bot.lock"
DISCORD_LOG_FILENAME = "discord_http.log"
DISCORD_HTTP_LOGGER_NAME = "discord.http"
DATA_DIR_NAME = "data"

logger = get_logger(__name__)


def _is_process_running(pid: int) -> bool:
    """
    Verifica se um processo está em execução.
    
    Args:
        pid: ID do processo a verificar.
    
    Returns:
        True se o processo está em execução, False caso contrário.
    """
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    
    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return False
    ctypes.windll.kernel32.CloseHandle(handle)
    return True


def _configure_logging() -> None:
    """
    Configura logging para requisições HTTP do Discord.
    
    Define handlers para arquivo de log e console (apenas erros).
    """
    logger_discord = logging.getLogger(DISCORD_HTTP_LOGGER_NAME)
    logger_discord.setLevel(logging.WARNING)
    logger_discord.propagate = False
    
    log_dir = Path(__file__).parent / DATA_DIR_NAME
    try:
        log_dir.mkdir(exist_ok=True)
    except OSError as exc:
        logger.error(f"Falha ao criar diretório de logs: {exc}")
        logger_discord.setLevel(logging.ERROR)
        return
    
    log_path = log_dir / DISCORD_LOG_FILENAME
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    logger_discord.handlers.clear()
    
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.WARNING)
    file_handler.setFormatter(formatter)
    logger_discord.addHandler(file_handler)
    
    error_handler = logging.StreamHandler()
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    logger_discord.addHandler(error_handler)


def _read_pid_from_lock(path: str) -> int | None:
    """
    Lê o PID armazenado no arquivo de lock.
    
    Args:
        path: Caminho do arquivo de lock.
    
    Returns:
        O PID se o arquivo existe e é válido, None caso contrário.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
    except OSError:
        return None
    return int(content) if content.isdigit() else None


def _acquire_lock(lock_path: str) -> None:
    """
    Adquire lock de processo para evitar múltiplas instâncias.
    
    Args:
        lock_path: Caminho completo do arquivo de lock.
    
    Raises:
        SystemExit: Se já há outra instância em execução ou falha ao limpar lock anterior.
    """
    lock_hint = Path(lock_path).relative_to(Path(lock_path).anchor)
    lock_message = (
        f"Bot já está em execução. "
        f"Se tiver certeza, apague {lock_hint} e tente de novo."
    )
    
    try:
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        
        if os.path.exists(lock_path):
            existing_pid = _read_pid_from_lock(lock_path)
            # Em ambientes containerizados, o processo pode subir como PID 1 em cada boot.
            # Se o lock antigo tiver o mesmo PID do processo atual, tratamos como lock stale.
            if existing_pid and existing_pid == os.getpid():
                try:
                    os.remove(lock_path)
                    existing_pid = None
                except OSError as exc:
                    logger.error(f"Falha ao remover lock do mesmo PID: {exc}")
                    print(f"Não foi possível limpar o lock antigo. Apague {lock_hint} e tente de novo.")
                    sys.exit(1)
            if existing_pid and _is_process_running(existing_pid):
                logger.warning(f"Tentativa de iniciar bot enquanto outro está rodando (PID: {existing_pid})")
                print(lock_message)
                sys.exit(1)
            
            if os.path.exists(lock_path):
                try:
                    os.remove(lock_path)
                except OSError as exc:
                    logger.error(f"Falha ao remover lock antigo: {exc}")
                    print(f"Não foi possível limpar o lock antigo. Apague {lock_hint} e tente de novo.")
                    sys.exit(1)
        
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        
    except FileExistsError:
        logger.warning("Lock já existe (race condition detectada)")
        print(lock_message)
        sys.exit(1)
    
    with os.fdopen(lock_fd, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))


def _load_panel() -> None:
    """
    Tenta carregar e iniciar o painel web.
    
    Registra avisos se dependências estiverem faltando ou se houver erros.
    """
    try:
        from panel.app import start_panel
    except ModuleNotFoundError as exc:
        logger.warning(
            f"Painel desativado: dependência ausente ({exc.name}). "
            "Instale requirements.txt."
        )
        print(
            "Painel desativado: dependência ausente. "
            f"Instale requirements.txt (faltando: {exc.name})."
        )
    except ImportError as exc:
        logger.warning(f"Painel desativado: erro de importação ({exc})")
        print(f"Painel desativado: falha ao carregar ({exc}).")
    except Exception as exc:
        logger.error(f"Painel desativado: erro inesperado ({exc})", exc_info=True)
        print(f"Painel desativado: falha ao carregar ({exc}).")
    else:
        try:
            start_panel()
        except Exception as exc:
            logger.error(f"Falha ao iniciar painel: {exc}", exc_info=True)
            print(f"Falha ao iniciar painel: {exc}")


def main() -> None:
    """
    Inicializa e executa o bot Discord.
    
    Responsável por:
    - Validar TOKEN
    - Adquirir lock de processo
    - Inicializar banco de dados
    - Configurar logging
    - Carregar painel (opcional)
    - Executar bot
    """
    # Validar configuração crítica
    if not config.TOKEN:
        logger.critical("TOKEN do Discord não configurado")
        raise RuntimeError("DISCORD_TOKEN não definido em config")
    
    # Configurar administração de lock
    lock_path = Path(__file__).parent / DATA_DIR_NAME / BOT_LOCK_FILENAME
    lock_path_str = str(lock_path)
    
    if config.DISABLE_LOCK:
        try:
            if lock_path.exists():
                lock_path.unlink()
                logger.debug("Lock desabilitado, arquivo removido")
        except OSError as exc:
            logger.warning(f"Falha ao limpar lock: {exc}")
    else:
        _acquire_lock(lock_path_str)
        
        def _release_lock() -> None:
            """Release lock ao encerrar."""
            try:
                lock_path.unlink()
            except OSError:
                pass
        
        atexit.register(_release_lock)
    
    # Inicializar componentes críticos
    logger.info("Inicializando banco de dados...")
    migrations.init_db()
    
    logger.info("Configurando logging...")
    _configure_logging()
    
    # Carregar painel web (opcional)
    _load_panel()
    
    # Debug: listar comandos carregados
    if config.DEBUG:
        pre_commands = sorted(cmd.name for cmd in bot.tree.get_commands())
        commands_str = ", ".join(pre_commands) or "nenhum"
        print(f"Comandos carregados (pre-sync): {commands_str}")
        logger.debug(f"Comandos carregados: {commands_str}")
    
    # Executar bot
    logger.info("Iniciando bot Discord...")
    bot.run(config.TOKEN)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Bot interrompido pelo usuário")
        print("\nBot encerrado.")
    except Exception as exc:
        logger.critical(f"Erro crítico não tratado: {exc}", exc_info=True)
        raise
