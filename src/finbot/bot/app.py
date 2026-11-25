from sqlalchemy.orm import Session, sessionmaker
from telegram.ext import Application, CommandHandler
from telegram.request import BaseRequest

from finbot.bot.auth import handler_allowlist
from finbot.bot.comandos import ajuda
from finbot.bot.onboarding import handler_onboarding
from finbot.config import Settings


def montar_app(
    settings: Settings, db: sessionmaker[Session], request: BaseRequest | None = None
) -> Application:
    builder = Application.builder().token(settings.telegram_token.get_secret_value())
    if request is not None:
        builder = builder.request(request).get_updates_request(request).updater(None)
    app = builder.build()
    app.bot_data["db"] = db
    app.bot_data["settings"] = settings

    app.add_handler(handler_allowlist(settings.telegram_chat_id), group=-1)
    app.add_handler(handler_onboarding())
    app.add_handler(CommandHandler("ajuda", ajuda))
    return app
