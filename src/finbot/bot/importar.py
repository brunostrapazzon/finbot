"""Importação de extrato (OFX ou CSV) mandado como arquivo no chat (plano B do Pluggy)."""

from collections.abc import Callable

from telegram import Update
from telegram.ext import ContextTypes

from finbot.bot.categorizacao import processar_resultado
from finbot.bot.tg import mensagem
from finbot.ingest.pipeline import ingerir
from finbot.sources.base import TransacaoNormalizada
from finbot.sources.csv_extrato import ler_csv
from finbot.sources.ofx import ler_ofx

TAMANHO_MAX = 5 * 1024 * 1024
CONTA_EXTRATO = "inter"
LEITORES: dict[str, Callable[[bytes, str], list[TransacaoNormalizada]]] = {
    "ofx": ler_ofx,
    "csv": ler_csv,
}


async def importar(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await mensagem(update).reply_text(
        "Mande aqui o extrato exportado do app do banco, em .ofx ou .csv."
    )


async def receber_documento(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    doc = mensagem(update).document
    if doc is None:
        return
    nome = (doc.file_name or "").lower()
    leitor = LEITORES.get(nome.rsplit(".", 1)[-1]) if "." in nome else None
    if leitor is None:
        await mensagem(update).reply_text("Só leio extratos .ofx ou .csv.")
        return
    if doc.file_size and doc.file_size > TAMANHO_MAX:
        await mensagem(update).reply_text("Arquivo grande demais (máximo 5 MB).")
        return
    arquivo = await context.bot.get_file(doc.file_id)
    conteudo = bytes(await arquivo.download_as_bytearray())
    try:
        itens = leitor(conteudo, CONTA_EXTRATO)
    except ValueError:
        await mensagem(update).reply_text("Não consegui ler esse arquivo como extrato.")
        return
    with context.bot_data["db"]() as s:
        res = ingerir(s, itens)
    revisar = len(set(res.suspeitas) | set(res.sem_categoria))
    await mensagem(update).reply_text(
        f"Importado: {len(res.novas)} novas, {res.repetidas} repetidas, {revisar} para revisar."
    )
    await processar_resultado(context.application, res)
