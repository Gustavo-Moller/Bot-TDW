import atexit
import os
import sys
import ctypes

import config
from app import db
from app.bot_instance import bot

import app.commands  # noqa: F401
import app.events  # noqa: F401


def _env_truthy(name: str) -> bool:
    value = os.getenv(name, "").strip().lower()
    return value in {"1", "true", "yes", "on"}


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


def _is_expected_process(pid: int) -> bool:
    if os.name == "nt":
        return True
    cmdline_path = f"/proc/{pid}/cmdline"
    try:
        with open(cmdline_path, "rb") as f:
            cmdline = f.read().decode("utf-8", "ignore")
    except OSError:
        return True
    if not cmdline:
        return True
    return "main.py" in cmdline or "vertra_upload" in cmdline


def _read_lock_pid(lock_path: str) -> int | None:
    try:
        with open(lock_path, "r", encoding="utf-8") as f:
            content = f.read().strip().splitlines()
        if not content:
            return None
        pid_str = content[0].strip()
        if pid_str.isdigit():
            return int(pid_str)
    except OSError:
        return None
    return None


if __name__ == "__main__":
    lock_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "bot.lock")
    lock_disabled = _env_truthy("DISABLE_LOCK") or _env_truthy("BOT_LOCK_DISABLED")
    lock_fd = None
    if not lock_disabled:
        try:
            os.makedirs(os.path.dirname(lock_path), exist_ok=True)
            if os.path.exists(lock_path):
                existing_pid = _read_lock_pid(lock_path)
                if existing_pid and _is_process_running(existing_pid):
                    if _is_expected_process(existing_pid):
                        print("Bot ja esta em execucao. Se tiver certeza, apague data/bot.lock e tente de novo.")
                        sys.exit(1)
                try:
                    os.remove(lock_path)
                except OSError:
                    print("Nao foi possivel limpar o lock antigo. Apague data/bot.lock e tente de novo.")
                    sys.exit(1)
            lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            print("Bot ja esta em execucao. Se tiver certeza, apague data/bot.lock e tente de novo.")
            sys.exit(1)

    if lock_fd is not None:
        with os.fdopen(lock_fd, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n{os.path.abspath(__file__)}")

        def _release_lock():
            try:
                os.remove(lock_path)
            except OSError:
                pass

        atexit.register(_release_lock)
    db.init_db()
    if not config.TOKEN:
        raise RuntimeError("DISCORD_TOKEN not set")
    if config.DEBUG:
        pre_commands = sorted(cmd.name for cmd in bot.tree.get_commands())
        print(f"Comandos carregados (pre-sync): {', '.join(pre_commands) or 'nenhum'}")
    bot.run(config.TOKEN)
