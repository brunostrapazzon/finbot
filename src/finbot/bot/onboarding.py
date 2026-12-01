"""Configuração inicial (/start) e reconfiguração (/config): ciclo, semana, horários, alerta."""

import re
import warnings

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)
from telegram.warnings import PTBUserWarning

from finbot.bot.tg import callback, dados_callback, dados_usuario, mensagem, texto
from finbot.db.session import get_config

# O fluxo mistura botões e texto no mesmo chat de propósito (per_message=False).
warnings.filterwarnings("ignore", message=r".*per_message=False.*", category=PTBUserWarning)

CICLO, DIA, SEMANA, DIARIO, SEMANAL, MENSAL, ALERTA = range(7)
_HORA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_DESLIGADO = {"desligado", "desligar", "nao", "não", "off"}


def _hora(texto: str) -> str | None | bool:
    """'08:00' -> '08:00'; 'desligado' -> None; inválido -> False."""
    t = texto.strip().lower()
    if t in _DESLIGADO:
        return None
    m = _HORA.match(t)
    return f"{int(m[1]):02d}:{m[2]}" if m else False


async def inicio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    dados_usuario(context)["onb"] = {}
    teclado = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Mês do calendário", callback_data="ciclo:calendario")],
            [InlineKeyboardButton("Começa num dia fixo", callback_data="ciclo:dia_fixo")],
        ]
    )
    await mensagem(update).reply_text(
        "Vamos configurar. Como você quer contar o mês?\n"
        "Ex.: se o salário cai no dia 5, o mês pode ir do dia 5 ao dia 4.\n"
        "(/cancelar para sair)",
        reply_markup=teclado,
    )
    return CICLO


async def escolher_ciclo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = callback(update)
    await q.answer()
    tipo = dados_callback(q).split(":", 1)[1]
    dados_usuario(context)["onb"]["ciclo_tipo"] = tipo
    if tipo == "dia_fixo":
        await q.edit_message_text("Em que dia o mês começa? (1 a 31)")
        return DIA
    dados_usuario(context)["onb"]["ciclo_dia"] = 1
    return await _perguntar_semana(update)


async def escolher_dia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    t = texto(update).strip()
    if not t.isdigit() or not 1 <= int(t) <= 31:
        await mensagem(update).reply_text("Manda só o número do dia de 1 a 31.")
        return DIA
    dados_usuario(context)["onb"]["ciclo_dia"] = int(t)
    return await _perguntar_semana(update)


async def _perguntar_semana(update: Update) -> int:
    teclado = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Segunda", callback_data="semana:0"),
                InlineKeyboardButton("Domingo", callback_data="semana:6"),
            ]
        ]
    )
    await mensagem(update).chat.send_message("A semana começa em que dia?", reply_markup=teclado)
    return SEMANA


async def escolher_semana(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = callback(update)
    await q.answer()
    dados_usuario(context)["onb"]["semana_inicio"] = int(dados_callback(q).split(":", 1)[1])
    await q.edit_message_text("Horário do resumo diário? (ex.: 08:00, ou 'desligado')")
    return DIARIO


def _passo_horario(campo: str, proximo: int, pergunta: str):
    async def _h(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        valor = _hora(texto(update))
        if valor is False:
            await mensagem(update).reply_text(
                "Horário inválido. Use HH:MM (ex.: 08:00) ou 'desligado'."
            )
            return proximo - 1
        dados_usuario(context)["onb"][campo] = valor
        await mensagem(update).reply_text(pergunta)
        return proximo

    return _h


async def escolher_alerta(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    t = texto(update).strip().rstrip("%")
    if not t.isdigit() or not 1 <= int(t) <= 100:
        await mensagem(update).reply_text("Manda um número de 1 a 100 (ex.: 80).")
        return ALERTA
    dados = dados_usuario(context).pop("onb")
    with context.bot_data["db"]() as s:
        cfg = get_config(s)
        for k, v in dados.items():
            setattr(cfg, k, v)
        cfg.alerta_pct = int(t)
        cfg.onboarding_ok = True
        s.commit()
    reagendar = context.bot_data.get("reagendar")
    if reagendar:
        reagendar(context.application)
    await mensagem(update).reply_text(
        "Configuração salva. Crie categorias com /categoria nova Nome e veja tudo em /ajuda."
    )
    return ConversationHandler.END


async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    dados_usuario(context).pop("onb", None)
    await mensagem(update).reply_text("Configuração cancelada. Nada foi alterado.")
    return ConversationHandler.END


def handler_onboarding() -> ConversationHandler:
    texto = filters.TEXT & ~filters.COMMAND
    return ConversationHandler(
        entry_points=[CommandHandler(["start", "config"], inicio)],
        states={
            CICLO: [CallbackQueryHandler(escolher_ciclo, pattern=r"^ciclo:")],
            DIA: [MessageHandler(texto, escolher_dia)],
            SEMANA: [CallbackQueryHandler(escolher_semana, pattern=r"^semana:")],
            DIARIO: [
                MessageHandler(
                    texto,
                    _passo_horario("resumo_diario", SEMANAL, "Horário do resumo semanal?"),
                )
            ],
            SEMANAL: [
                MessageHandler(
                    texto,
                    _passo_horario("resumo_semanal", MENSAL, "Horário do resumo mensal?"),
                )
            ],
            MENSAL: [
                MessageHandler(
                    texto,
                    _passo_horario(
                        "resumo_mensal",
                        ALERTA,
                        "Avisar quando uma categoria chegar a quantos % do limite? (ex.: 80)",
                    ),
                )
            ],
            ALERTA: [MessageHandler(texto, escolher_alerta)],
        },
        fallbacks=[CommandHandler("cancelar", cancelar)],
        allow_reentry=True,
        name="onboarding",
    )
