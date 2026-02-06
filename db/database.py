"""
Módulo de banco de dados SQLite para o bot.

Gerencia conexão, execução de queries e locks thread-safe.
"""

import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Sequence

from utils.logger import get_logger

logger = get_logger(__name__)

# Configuração de diretórios
_BASE_DIR = Path(__file__).parent.parent
_DATA_DIR = _BASE_DIR / "data"
_DB_PATH = _DATA_DIR / "bot.db"

# Gerenciamento de conexão
_db_conn: sqlite3.Connection | None = None
_db_lock = threading.Lock()


def _get_db() -> sqlite3.Connection:
    """
    Obtém ou cria a conexão do banco de dados.
    
    Configurações aplicadas:
    - WAL mode para melhor concorrência
    - NORMAL sync para balanço speed/segurança
    - Timeout 30s para operações
    - Check same thread desabilit ado (para uso thread-safe)
    
    Returns:
        Conexão SQLite ativa.
    """
    global _db_conn
    if _db_conn is None:
        try:
            _DATA_DIR.mkdir(parents=True, exist_ok=True)
            _db_conn = sqlite3.connect(
                str(_DB_PATH),
                timeout=30,
                isolation_level=None,
                check_same_thread=False,
            )
            # Otimizações para performance
            _db_conn.execute("PRAGMA journal_mode=WAL")
            _db_conn.execute("PRAGMA synchronous=NORMAL")
            logger.debug(f"Banco de dados inicializado: {_DB_PATH}")
        except sqlite3.Error as exc:
            logger.error(f"Erro ao conectar ao banco de dados: {exc}")
            raise
    return _db_conn


def execute(query: str, params: tuple[Any, ...] = ()) -> None:
    """
    Executa uma query sem retorno (INSERT, UPDATE, DELETE).
    
    Args:
        query: Comando SQL.
        params: Parâmetros para a query (proteção contra SQL injection).
    
    Raises:
        sqlite3.Error: Se houver erro na execução.
    """
    conn = _get_db()
    with _db_lock:
        try:
            conn.execute(query, params)
        except sqlite3.Error as exc:
            logger.error(f"Erro ao executar query: {exc}\nQuery: {query}")
            raise


def fetchone(query: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
    """
    Executa uma query e retorna uma única linha.
    
    Args:
        query: Comando SQL.
        params: Parâmetros para a query.
    
    Returns:
        Uma tupla com os dados da linha, ou None se não encontrado.
    
    Raises:
        sqlite3.Error: Se houver erro na execução.
    """
    conn = _get_db()
    with _db_lock:
        try:
            cur = conn.execute(query, params)
            return cur.fetchone()
        except sqlite3.Error as exc:
            logger.error(f"Erro ao buscar linha: {exc}\nQuery: {query}")
            raise


def fetchall(query: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """
    Executa uma query e retorna todas as linhas.
    
    Args:
        query: Comando SQL.
        params: Parâmetros para a query.
    
    Returns:
        Lista de tuplas com os dados.
    
    Raises:
        sqlite3.Error: Se houver erro na execução.
    """
    conn = _get_db()
    with _db_lock:
        try:
            cur = conn.execute(query, params)
            return cur.fetchall()
        except sqlite3.Error as exc:
            logger.error(f"Erro ao buscar linhas: {exc}\nQuery: {query}")
            raise


def close() -> None:
    """Fecha a conexão com o banco de dados."""  
    global _db_conn
    if _db_conn is not None:
        try:
            _db_conn.close()
            _db_conn = None
            logger.debug("Conexão do banco de dados fechada")
        except sqlite3.Error as exc:
            logger.error(f"Erro ao fechar banco de dados: {exc}")
