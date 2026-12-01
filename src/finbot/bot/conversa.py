"""Liga a camada de IA ao bot: perguntas livres e redação dos resumos."""

from telegram import Update
from telegram.ext import Application, ContextTypes

from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.conversa import responder
from finbot.ai.redacao import redigir
from finbot.bot.tg import mensagem, texto
from finbot.relogio import hoje


def ligar_ia(app: Application, cadeia: CadeiaLLM) -> None:
    """Sem provedor configurado, o bot segue só com comandos e o template fixo."""
    if not cadeia.provedores:
        return
    app.bot_data["cadeia"] = cadeia

    async def _conversa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        with context.bot_data["db"]() as s:
            resposta = await responder(s, cadeia, texto(update), hoje())
        await mensagem(update).reply_text(resposta)  # texto puro: sem HTML vindo da IA

    async def _redigir(resumo: dict) -> str:
        return await redigir(cadeia, resumo)

    app.bot_data["conversa"] = _conversa
    app.bot_data["redigir"] = _redigir
