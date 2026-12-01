"""Acesso tipado aos objetos do Telegram.

O python-telegram-bot declara quase tudo como opcional (`update.message`, `callback_query`,
`job_queue`...), porque um Update genérico pode não ter nada disso. Nos nossos handlers os
filtros garantem que existe; estas funções dizem isso ao verificador de tipos num lugar só
e falham com uma mensagem clara se um dia não for verdade.
"""

from typing import Any

from telegram import CallbackQuery, Message, Update
from telegram.ext import Application, ContextTypes, JobQueue


def mensagem(update: Update) -> Message:
    m = update.effective_message
    if m is None:
        raise RuntimeError("update sem mensagem")
    return m


def texto(update: Update) -> str:
    return mensagem(update).text or ""


def callback(update: Update) -> CallbackQuery:
    q = update.callback_query
    if q is None:
        raise RuntimeError("update sem callback")
    return q


def dados_callback(q: CallbackQuery) -> str:
    return q.data or ""


def fila(app: Application) -> JobQueue:
    if app.job_queue is None:
        raise RuntimeError("JobQueue ausente: instale python-telegram-bot[job-queue]")
    return app.job_queue


def dados_usuario(context: ContextTypes.DEFAULT_TYPE) -> dict[str, Any]:
    if context.user_data is None:
        raise RuntimeError("contexto sem user_data")
    return context.user_data


def dados_do_job(context: ContextTypes.DEFAULT_TYPE) -> Any:
    if context.job is None:
        raise RuntimeError("contexto sem job")
    return context.job.data
