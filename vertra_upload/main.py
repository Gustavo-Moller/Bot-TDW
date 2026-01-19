import atexit
import ctypes
import logging
import os
import sys

import config
from app import db
from app.bot_instance import bot

import app.commands  # noqa: F401
import app.events  # noqa: F401


def _is_process_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    access = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
    handle = ctypes.windll.kernel32.OpenProcess(access, False, pid)
    if not handle:
        return False
    ctypes.windll.kernel32.CloseHandle(handle)
    return True


def _configure_logging():
    logger = logging.getLogger("discord.http")
    logger.setLevel(logging.WARNING)
    logger.propagate = False
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    try:
        os.makedirs(log_dir, exist_ok=True)
    except OSError:
        logger.setLevel(logging.ERROR)
        return
    log_path = os.path.join(log_dir, "discord_http.log")
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    logger.handlers.clear()
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.WARNING)
    file_handler.setFormatter(formatter)
    error_handler = logging.StreamHandler()
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(error_handler)


def _read_pid_from_lock(path: str) -> int | None:
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
    except OSError:
        return None
    return int(content) if content.isdigit() else None


def _acquire_lock(lock_path: str, lock_hint: str) -> None:
    try:
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        if os.path.exists(lock_path):
            existing_pid = _read_pid_from_lock(lock_path)
            if existing_pid and _is_process_running(existing_pid):
                print(f"Bot ja esta em execucao. Se tiver certeza, apague {lock_hint} e tente de novo.")
                sys.exit(1)
            try:
                os.remove(lock_path)
            except OSError:
                print(f"Nao foi possivel limpar o lock antigo. Apague {lock_hint} e tente de novo.")
                sys.exit(1)
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        print(f"Bot ja esta em execucao. Se tiver certeza, apague {lock_hint} e tente de novo.")
        sys.exit(1)

    with os.fdopen(lock_fd, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))


def main() -> None:
    lock_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "bot.lock")
    lock_hint = os.path.join("data", "bot.lock")
    if config.DISABLE_LOCK:
        try:
            if os.path.exists(lock_path):
                os.remove(lock_path)
        except OSError:
            pass
    else:
        _acquire_lock(lock_path, lock_hint)

        def _release_lock():
            try:
                os.remove(lock_path)
            except OSError:
                pass

        atexit.register(_release_lock)
    db.init_db()
    _configure_logging()
    if not config.TOKEN:
        raise RuntimeError("DISCORD_TOKEN not set")
    try:
        from panel.app import start_panel
    except ModuleNotFoundError as exc:
        print(
            "Painel desativado: dependencia ausente. "
            f"Instale requirements.txt (faltando: {exc.name})."
        )
    except Exception as exc:
        print(f"Painel desativado: falha ao carregar ({exc}).")
    else:
        start_panel()
    if config.DEBUG:
        pre_commands = sorted(cmd.name for cmd in bot.tree.get_commands())
        print(f"Comandos carregados (pre-sync): {', '.join(pre_commands) or 'nenhum'}")
    bot.run(config.TOKEN)


if __name__ == "__main__":
    main()
