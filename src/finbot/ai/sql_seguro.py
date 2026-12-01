"""SQL gerado pela IA, executado com segurança.

Duas camadas independentes:
- validar(): pelo parser (sqlglot), só um SELECT, só nas views de leitura, sem funções fora da
  lista, e com LIMIT. Roda o TEXTO ORIGINAL validado (embrulhado num SELECT externo com LIMIT),
  não uma versão regenerada, para o significado da consulta não mudar.
- executar_somente_leitura(): o próprio banco recusa escrita (PRAGMA query_only no SQLite,
  transação READ ONLY no PostgreSQL) e interrompe consultas que passem do tempo máximo.
"""

import sqlite3
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import sqlglot
from sqlalchemy import Engine
from sqlglot import exp

from finbot.db.views import VIEWS

LIMITE_LINHAS = 200
TIMEOUT_MS = 2000
VIEWS_PERMITIDAS = set(VIEWS)
# Funções que o sqlglot não reconhece (viram "Anonymous") e mesmo assim são inofensivas.
FUNCOES_LIVRES = {"strftime", "date", "ifnull", "printf", "date_trunc", "to_char"}


class SqlRecusado(Exception):
    """A consulta não é permitida (ou o banco recusou). A mensagem vai de volta para a IA."""


class SqlTempoEsgotado(SqlRecusado):
    """A consulta passou do tempo máximo e foi interrompida."""


def validar(sql: str, dialeto: str) -> str:
    texto = sql.strip().rstrip(";").strip()
    if not texto:
        raise SqlRecusado("SQL vazio")
    leitura = "postgres" if dialeto.startswith("postgres") else "sqlite"
    try:
        comandos = [c for c in sqlglot.parse(texto, read=leitura) if c is not None]
    except sqlglot.errors.ParseError as e:
        raise SqlRecusado("não é um SQL válido") from e
    if len(comandos) != 1:
        raise SqlRecusado("só é permitido um comando por vez")
    raiz = comandos[0]
    if not isinstance(raiz, exp.Query):
        raise SqlRecusado("só consultas SELECT são permitidas")
    proibidos = (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Drop,
        exp.Create,
        exp.Alter,
        exp.Command,
        exp.Pragma,
        exp.Attach,
        exp.Merge,
        exp.Copy,
        exp.Set,
    )
    if any(isinstance(n, proibidos) for n in raiz.walk()):
        raise SqlRecusado("só consultas SELECT são permitidas")

    ctes = {c.alias_or_name.lower() for c in raiz.find_all(exp.CTE)}
    for tabela in raiz.find_all(exp.Table):
        nome = tabela.name.lower()
        if tabela.db or tabela.catalog or nome not in VIEWS_PERMITIDAS | ctes:
            raise SqlRecusado(
                f"tabela não permitida: {tabela.sql()}. Use só {sorted(VIEWS_PERMITIDAS)}"
            )
    for funcao in raiz.find_all(exp.Anonymous):
        if funcao.name.lower() not in FUNCOES_LIVRES:
            raise SqlRecusado(f"função não permitida: {funcao.name}")
    # nosec B608: o texto já passou pelo validador acima, e a execução é só leitura (ADR 0004).
    return f"SELECT * FROM ({texto}) AS consulta LIMIT {LIMITE_LINHAS}"  # nosec B608


def _valor(v: Any) -> Any:
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def _linhas(cursor: Any) -> list[dict[str, Any]]:
    colunas = [c[0] for c in cursor.description or []]
    return [
        {c: _valor(v) for c, v in zip(colunas, linha, strict=True)}
        for linha in cursor.fetchmany(LIMITE_LINHAS)
    ]


def _sqlite(raw: sqlite3.Connection, sql: str, timeout_ms: int) -> list[dict[str, Any]]:
    limite = time.monotonic() + timeout_ms / 1000
    raw.set_progress_handler(lambda: int(time.monotonic() > limite), 1000)
    cur = raw.cursor()
    try:
        cur.execute("PRAGMA query_only = ON")
        cur.execute(sql)
        return _linhas(cur)
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e):
            raise SqlTempoEsgotado("a consulta demorou demais e foi interrompida") from e
        raise SqlRecusado(f"o banco recusou a consulta: {type(e).__name__}") from e
    except sqlite3.Error as e:
        raise SqlRecusado(f"o banco recusou a consulta: {type(e).__name__}") from e
    finally:
        cur.execute("PRAGMA query_only = OFF")
        cur.close()
        raw.set_progress_handler(None, 0)


def _postgres(raw: Any, sql: str, timeout_ms: int) -> list[dict[str, Any]]:
    import psycopg

    try:
        with raw.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
            cur.execute(sql)
            return _linhas(cur)
    except psycopg.errors.QueryCanceled as e:
        raise SqlTempoEsgotado("a consulta demorou demais e foi interrompida") from e
    except psycopg.Error as e:
        raise SqlRecusado(f"o banco recusou a consulta: {type(e).__name__}") from e
    finally:
        raw.rollback()


def executar_somente_leitura(
    engine: Engine, sql: str, timeout_ms: int = TIMEOUT_MS
) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        raw = conn.connection.driver_connection
        if engine.dialect.name == "sqlite":
            return _sqlite(raw, sql, timeout_ms)  # type: ignore[arg-type]
        return _postgres(raw, sql, timeout_ms)
