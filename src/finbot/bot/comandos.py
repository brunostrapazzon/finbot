from telegram import Update
from telegram.ext import ContextTypes

TEXTO_AJUDA = (
    "O que eu faço:\n"
    "• Registro gastos: mande 'almoço 32', 'uber 18,90 ontem' ou 'tv 1200 em 12x'\n"
    "• /resumo dia|semana|mes: resumo do período\n"
    "• /categoria nova Nome · /categorias\n"
    "• /limite Categoria 800 · /limite Categoria remover\n"
    "• /meta gasto Categoria 300 · /meta economia 500 · /metas\n"
    "• /importar: mande um arquivo .ofx do banco\n"
    "• /config: ciclo do mês, horários e % de alerta\n"
    "• Perguntas: 'quanto gastei com mercado esse mês?'\n"
    "Não dou conselho financeiro: só mostro os números e as regras que você definiu."
)


async def ajuda(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(TEXTO_AJUDA)
