"""Allowlist: o bot só conversa com o chat privado do dono."""

import logging

from telegram import Update
from telegram.ext import ApplicationHandlerStop, ContextTypes, TypeHandler

log = logging.getLogger("finbot.auth")


def autorizado(update: Update, chat_id: int) -> bool:
    chat = update.effective_chat
    return chat is not None and chat.type == "private" and chat.id == chat_id


def handler_allowlist(chat_id: int) -> TypeHandler:
    async def _checar(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
        if autorizado(update, chat_id):
            return
        chat = update.effective_chat
        tipo = next((k for k in update.to_dict() if k != "update_id"), "desconhecido")
        # Sem texto nem nome: só o id e o tipo do update.
        log.warning(
            "update ignorado: chat_id=%s chat_type=%s update=%s",
            chat.id if chat else None,
            chat.type if chat else None,
            tipo,
        )
        raise ApplicationHandlerStop

    return TypeHandler(Update, _checar)
