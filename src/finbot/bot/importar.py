"""Importação de extrato OFX mandado como arquivo no chat (plano B do Pluggy)."""

from telegram import Update
from telegram.ext import ContextTypes

from finbot.bot.categorizacao import processar_resultado
from finbot.bot.tg import mensagem
from finbot.ingest.pipeline import ingerir
from finbot.sources.ofx import ler_ofx

TAMANHO_MAX = 5 * 1024 * 1024
CONTA_OFX = "inter"


async def importar(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await mensagem(update).reply_text(
        "Mande aqui o arquivo .ofx exportado do app do banco (extrato → exportar → OFX)."
    )


async def receber_documento(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    doc = mensagem(update).document
    if doc is None:
        return
    if not (doc.file_name or "").lower().endswith(".ofx"):
        await mensagem(update).reply_text("Só leio arquivos .ofx.")
        return
    if doc.file_size and doc.file_size > TAMANHO_MAX:
        await mensagem(update).reply_text("Arquivo grande demais (máximo 5 MB).")
        return
    arquivo = await context.bot.get_file(doc.file_id)
    conteudo = bytes(await arquivo.download_as_bytearray())
    try:
        itens = ler_ofx(conteudo, conta=CONTA_OFX)
    except ValueError:
        await mensagem(update).reply_text("Não consegui ler esse arquivo como OFX.")
        return
    with context.bot_data["db"]() as s:
        res = ingerir(s, itens)
    revisar = len(set(res.suspeitas) | set(res.sem_categoria))
    await mensagem(update).reply_text(
        f"Importado: {len(res.novas)} novas, {res.repetidas} repetidas, {revisar} para revisar."
    )
    await processar_resultado(context.application, res)
