"""Sync diário com o Meu Pluggy e aviso de reconexão."""

import logging
from datetime import time

import httpx
from telegram import Update
from telegram.ext import Application, ContextTypes

from finbot.bot.categorizacao import processar_resultado
from finbot.bot.tg import fila, mensagem
from finbot.ingest.pipeline import ResultadoIngestao
from finbot.relogio import TZ, hoje
from finbot.sources.pluggy import ClientePluggy, ConexaoExpirada, sincronizar

log = logging.getLogger("finbot.sync")
HORA_SYNC = time(6, 0, tzinfo=TZ)
AVISO_RECONECTAR = (
    "A conexão com o banco no Meu Pluggy expirou ou foi revogada. "
    "Entre em https://meu.pluggy.ai e reconecte o Inter. "
    "Enquanto isso, dá para importar o extrato em OFX com /importar."
)


def _configurado(app: Application) -> bool:
    s = app.bot_data["settings"]
    return bool(s.pluggy_client_id and s.pluggy_client_secret and s.pluggy_item_id)


def _segredo(v) -> str:
    return v.get_secret_value() if hasattr(v, "get_secret_value") else str(v)


async def executar_sync(app: Application) -> ResultadoIngestao | None:
    if not _configurado(app):
        return None
    s = app.bot_data["settings"]
    dia = hoje()
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            cliente = ClientePluggy(
                _segredo(s.pluggy_client_id), _segredo(s.pluggy_client_secret), http
            )
            with app.bot_data["db"]() as sessao:
                res = await sincronizar(sessao, cliente, s.pluggy_item_id, dia)
    except ConexaoExpirada:
        if app.bot_data.get("aviso_reconexao") != dia:
            app.bot_data["aviso_reconexao"] = dia
            await app.bot.send_message(s.telegram_chat_id, AVISO_RECONECTAR)
        log.warning("sync pluggy: conexão expirada")
        return None
    except httpx.HTTPError as e:
        log.warning("sync pluggy falhou: %s", type(e).__name__)
        return None
    await processar_resultado(app, res)
    return res


async def job_sync(context: ContextTypes.DEFAULT_TYPE) -> None:
    await executar_sync(context.application)


def agendar_sync(app: Application) -> None:
    if fila(app).get_jobs_by_name("sync:pluggy"):
        return
    fila(app).run_daily(job_sync, HORA_SYNC, name="sync:pluggy")


async def comando_sincronizar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _configurado(context.application):
        await mensagem(update).reply_text(
            "O Pluggy não está configurado (PLUGGY_* no .env). Use /importar com um OFX."
        )
        return
    res = await executar_sync(context.application)
    if res is not None:
        await mensagem(update).reply_text(
            f"Sincronizado: {len(res.novas)} novas, {res.repetidas} repetidas."
        )
