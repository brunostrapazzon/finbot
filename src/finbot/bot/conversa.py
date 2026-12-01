"""Liga a camada de IA ao bot: mensagens livres, botões de aprovação e redação dos resumos."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, ContextTypes

from finbot.acoes import aprovar, pendentes, recusar
from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.conversa import conversar
from finbot.ai.redacao import redigir
from finbot.bot.tg import callback, dados_callback, mensagem, texto
from finbot.relogio import hoje


def botoes_da_acao(acao_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Confirmar", callback_data=f"acao:{acao_id}:sim"),
                InlineKeyboardButton("Cancelar", callback_data=f"acao:{acao_id}:nao"),
            ]
        ]
    )


async def ao_decidir_acao(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Toque em Confirmar/Cancelar. Só o chat autorizado chega aqui (filtro em auth.py)."""
    q = callback(update)
    await q.answer()
    _, acao_id, escolha = dados_callback(q).split(":", 2)
    with context.bot_data["db"]() as s:
        if escolha == "sim":
            resultado = aprovar(s, int(acao_id), quem="usuario")
        else:
            resultado = recusar(s, int(acao_id), quem="usuario")
    await q.edit_message_text(resultado)


async def listar_acoes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/acoes: propostas esperando confirmação, venham do chat, do MCP ou da API."""
    with context.bot_data["db"]() as s:
        fila = [(a.id, a.descricao, a.origem) for a in pendentes(s)]
    if not fila:
        await mensagem(update).reply_text("Nenhuma ação esperando confirmação.")
        return
    for acao_id, descricao, origem in fila:
        await mensagem(update).reply_text(
            f"Proposta ({origem}): {descricao}.", reply_markup=botoes_da_acao(acao_id)
        )


def ligar_ia(app: Application, cadeia: CadeiaLLM) -> None:
    """Sem provedor configurado, o bot segue só com comandos e o template fixo."""
    if not cadeia.provedores:
        return
    app.bot_data["cadeia"] = cadeia

    async def _conversa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        with context.bot_data["db"]() as s:
            resposta = await conversar(s, cadeia, texto(update), hoje())
        # Texto puro: sem HTML vindo da IA. Com uma ação, os botões vão na própria resposta;
        # com várias, cada uma ganha uma mensagem com os seus botões.
        acoes = resposta.acoes
        botoes = botoes_da_acao(acoes[0]) if len(acoes) == 1 else None
        await mensagem(update).reply_text(resposta.texto, reply_markup=botoes)
        if len(acoes) > 1:
            for i, acao_id in enumerate(acoes, start=1):
                await mensagem(update).reply_text(
                    f"Confirma a ação {i}?", reply_markup=botoes_da_acao(acao_id)
                )

    async def _redigir(resumo: dict) -> str:
        return await redigir(cadeia, resumo)

    app.bot_data["conversa"] = _conversa
    app.bot_data["redigir"] = _redigir
