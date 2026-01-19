import os
import sqlite3
import threading

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "bot.db")

_db_conn = None
_db_lock = threading.Lock()


def _get_db():
    global _db_conn
    if _db_conn is None:
        os.makedirs(DATA_DIR, exist_ok=True)
        _db_conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None, check_same_thread=False)
        _db_conn.execute("PRAGMA journal_mode=WAL")
        _db_conn.execute("PRAGMA synchronous=NORMAL")
    return _db_conn


def execute(query: str, params: tuple = ()):
    conn = _get_db()
    with _db_lock:
        conn.execute(query, params)


def fetchone(query: str, params: tuple = ()):
    conn = _get_db()
    with _db_lock:
        cur = conn.execute(query, params)
        return cur.fetchone()


def fetchall(query: str, params: tuple = ()):
    conn = _get_db()
    with _db_lock:
        cur = conn.execute(query, params)
        return cur.fetchall()
