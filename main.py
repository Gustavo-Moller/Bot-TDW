"""
Main entrypoint.

Supports:
- all: bot + panel (legacy behavior)
- bot: only Discord bot
- panel: only FastAPI panel
"""

import atexit
import ctypes
import errno
import logging
import os
import sys
from pathlib import Path

import config
from db import migrations
from utils.logger import get_logger

# Constants
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
BOT_LOCK_FILENAME = "bot.lock"
DISCORD_LOG_FILENAME = "discord_http.log"
DISCORD_HTTP_LOGGER_NAME = "discord.http"
DATA_DIR_NAME = "data"

logger = get_logger(__name__)


def _is_process_running(pid: int) -> bool:
    """Return True when PID appears to be alive."""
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
    """Configure Discord HTTP logging to file + stderr."""
    logger_discord = logging.getLogger(DISCORD_HTTP_LOGGER_NAME)
    logger_discord.setLevel(logging.WARNING)
    logger_discord.propagate = False

    log_dir = Path(__file__).parent / DATA_DIR_NAME
    try:
        log_dir.mkdir(exist_ok=True)
    except OSError as exc:
        logger.error(f"Falha ao criar diretorio de logs: {exc}")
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
    """Read PID stored in lock file."""
    try:
        with open(path, "r", encoding="utf-8") as file_obj:
            content = file_obj.read().strip()
    except OSError:
        return None
    return int(content) if content.isdigit() else None


def _safe_remove_file(path: str) -> bool:
    """Remove file and ignore already-removed races."""
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return True
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            return True
        raise


def _acquire_lock(lock_path: str) -> None:
    """Acquire process lock to prevent duplicate bot instances."""
    lock_hint = Path(lock_path).relative_to(Path(lock_path).anchor)
    lock_message = (
        f"Bot ja esta em execucao. "
        f"Se tiver certeza, apague {lock_hint} e tente de novo."
    )

    try:
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)

        if os.path.exists(lock_path):
            existing_pid = _read_pid_from_lock(lock_path)

            if existing_pid and existing_pid == os.getpid():
                try:
                    _safe_remove_file(lock_path)
                    existing_pid = None
                except OSError as exc:
                    logger.error(f"Falha ao remover lock do mesmo PID: {exc}")
                    print(
                        f"Nao foi possivel limpar o lock antigo. "
                        f"Apague {lock_hint} e tente de novo."
                    )
                    sys.exit(1)

            if existing_pid and _is_process_running(existing_pid):
                logger.warning(
                    "Tentativa de iniciar bot enquanto outro esta rodando "
                    f"(PID: {existing_pid})"
                )
                print(lock_message)
                sys.exit(1)

            if os.path.exists(lock_path):
                try:
                    _safe_remove_file(lock_path)
                except OSError as exc:
                    logger.error(f"Falha ao remover lock antigo: {exc}")
                    print(
                        f"Nao foi possivel limpar o lock antigo. "
                        f"Apague {lock_hint} e tente de novo."
                    )
                    sys.exit(1)

        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)

    except FileExistsError:
        logger.warning("Lock ja existe (race condition detectada)")
        print(lock_message)
        sys.exit(1)

    with os.fdopen(lock_fd, "w", encoding="utf-8") as file_obj:
        file_obj.write(str(os.getpid()))


def _load_panel_threaded() -> None:
    """Try to load and start panel in background thread."""
    try:
        from panel.app import start_panel
    except ModuleNotFoundError as exc:
        logger.warning(
            "Painel desativado: dependencia ausente "
            f"({exc.name}). Instale requirements.txt."
        )
        print(
            "Painel desativado: dependencia ausente. "
            f"Instale requirements.txt (faltando: {exc.name})."
        )
    except ImportError as exc:
        logger.warning(f"Painel desativado: erro de importacao ({exc})")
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


def _normalize_run_mode() -> str:
    mode = str(getattr(config, "APP_RUN_MODE", "all") or "all").strip().lower()
    if mode not in {"all", "bot", "panel"}:
        logger.warning("APP_RUN_MODE invalido '%s'; usando 'all'.", mode)
        return "all"
    return mode


def _run_panel_forever() -> None:
    """Run panel process in foreground (dedicated mode)."""
    try:
        import uvicorn
        from panel.app import app as panel_app
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            f"Painel indisponivel: dependencia ausente ({exc.name}). "
            "Instale requirements.txt."
        ) from exc

    uvicorn.run(
        panel_app,
        host=config.PANEL_HOST,
        port=config.PANEL_PORT,
        log_level="info",
    )


def _run_bot() -> None:
    """Run Discord bot with lock + migrations + optional panel thread."""
    if not config.TOKEN:
        logger.critical("TOKEN do Discord nao configurado")
        raise RuntimeError("DISCORD_TOKEN nao definido em config")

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
            try:
                lock_path.unlink()
            except OSError:
                pass

        atexit.register(_release_lock)

    logger.info("Configurando logging...")
    _configure_logging()

    logger.info("Inicializando banco de dados...")
    migrations.init_db()

    from app.bot_instance import bot
    import app.commands  # noqa: F401
    import app.events  # noqa: F401

    if _normalize_run_mode() == "all":
        _load_panel_threaded()

    if config.DEBUG:
        pre_commands = sorted(cmd.name for cmd in bot.tree.get_commands())
        commands_str = ", ".join(pre_commands) or "nenhum"
        print(f"Comandos carregados (pre-sync): {commands_str}")
        logger.debug(f"Comandos carregados: {commands_str}")

    logger.info("Iniciando bot Discord...")
    bot.run(config.TOKEN)


def _run_panel_only() -> None:
    """Run panel only (without bot)."""
    logger.info("Inicializando banco de dados...")
    migrations.init_db()

    logger.info("Iniciando painel web...")
    _run_panel_forever()


def main() -> None:
    mode = _normalize_run_mode()
    logger.info("APP_RUN_MODE=%s", mode)

    if mode == "panel":
        _run_panel_only()
        return

    _run_bot()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Processo interrompido pelo usuario")
        print("\nProcesso encerrado.")
    except Exception as exc:
        logger.critical(f"Erro critico nao tratado: {exc}", exc_info=True)
        raise
