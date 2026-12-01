"""Backup diário do SQLite: cópia consistente com data, mantendo as últimas N."""

import logging
import sqlite3
from contextlib import closing
from datetime import date, time
from pathlib import Path

from telegram.ext import Application, ContextTypes

from finbot.bot.tg import fila
from finbot.relogio import TZ, hoje

log = logging.getLogger("finbot.backup")
PREFIXO = "finbot-"
HORA_BACKUP = time(3, 0, tzinfo=TZ)


def fazer_backup(db_path: Path, destino: Path, manter: int, hoje: date) -> Path:
    destino.mkdir(parents=True, exist_ok=True)
    alvo = destino / f"{PREFIXO}{hoje.isoformat()}.db"
    # API de backup do SQLite: cópia consistente mesmo com o bot escrevendo.
    with closing(sqlite3.connect(db_path)) as origem, closing(sqlite3.connect(alvo)) as copia:
        origem.backup(copia)
    backups = sorted(destino.glob(f"{PREFIXO}????-??-??.db"))
    for velho in backups[: max(0, len(backups) - manter)]:
        velho.unlink()
    return alvo


def _caminho_db(url: str) -> Path | None:
    if url.startswith("sqlite:///") and ":memory:" not in url:
        return Path(url.removeprefix("sqlite:///"))
    return None


async def job_backup(context: ContextTypes.DEFAULT_TYPE) -> None:
    s = context.application.bot_data["settings"]
    db = _caminho_db(s.database_url)
    if db is None or not db.exists():
        return
    try:
        alvo = fazer_backup(db, Path(s.backup_dir), s.backup_manter, hoje())
        log.info("backup feito: %s", alvo.name)
    except (OSError, sqlite3.Error) as e:
        log.error("backup falhou: %s", type(e).__name__)


def agendar_backup(app: Application) -> None:
    if not fila(app).get_jobs_by_name("backup"):
        fila(app).run_daily(job_backup, HORA_BACKUP, name="backup")
