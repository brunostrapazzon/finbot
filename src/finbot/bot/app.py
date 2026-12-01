import logging

from sqlalchemy.orm import Session, sessionmaker
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    filters,
)
from telegram.request import BaseRequest

from finbot.ai.cadeia import montar_cadeia
from finbot.bot import comandos
from finbot.bot.agenda import agendar, alertar, ao_iniciar
from finbot.bot.auth import handler_allowlist
from finbot.bot.categorizacao import ao_escolher_categoria, ao_resolver_duplicado, pendentes
from finbot.bot.conversa import ao_decidir_acao, ligar_ia, listar_acoes
from finbot.bot.importar import importar, receber_documento
from finbot.bot.onboarding import handler_onboarding
from finbot.bot.sync import comando_sincronizar
from finbot.config import Settings

log = logging.getLogger("finbot")


async def erro_global(update: object, context) -> None:
    """Sem traceback nem mensagem: podem conter descrições e valores de transações."""
    log.error("erro num handler: %s", type(context.error).__name__)


def montar_app(
    settings: Settings, db: sessionmaker[Session], request: BaseRequest | None = None
) -> Application:
    builder = (
        Application.builder()
        .token(settings.telegram_token.get_secret_value())
        .post_init(ao_iniciar)
    )
    if request is not None:
        builder = builder.request(request).get_updates_request(request).updater(None)
    app = builder.build()
    app.bot_data["db"] = db
    app.bot_data["settings"] = settings
    app.bot_data["reagendar"] = agendar
    app.bot_data["apos_ingestao"] = alertar
    ligar_ia(app, montar_cadeia(settings))

    app.add_handler(handler_allowlist(settings.telegram_chat_id), group=-1)
    app.add_handler(handler_onboarding())
    for nome, fn in [
        ("ajuda", comandos.ajuda),
        ("categoria", comandos.categoria),
        ("categorias", comandos.categorias),
        ("limite", comandos.limite),
        ("meta", comandos.meta),
        ("metas", comandos.metas),
        ("previsao", comandos.previsao),
        ("acoes", listar_acoes),
        ("resumo", comandos.resumo),
        ("desfazer", comandos.desfazer),
        ("pendentes", pendentes),
        ("importar", importar),
        ("sincronizar", comando_sincronizar),
    ]:
        app.add_handler(CommandHandler(nome, fn))
    app.add_handler(CallbackQueryHandler(ao_escolher_categoria, pattern=r"^cat:"))
    app.add_handler(CallbackQueryHandler(ao_resolver_duplicado, pattern=r"^dup:"))
    app.add_handler(CallbackQueryHandler(ao_decidir_acao, pattern=r"^acao:"))
    app.add_handler(MessageHandler(filters.Document.ALL, receber_documento))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, comandos.texto_livre))
    app.add_error_handler(erro_global)
    return app
