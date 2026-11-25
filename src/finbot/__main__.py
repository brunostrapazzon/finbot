import logging

from finbot.bot.app import montar_app
from finbot.config import get_settings
from finbot.db.session import criar_engine, init_db, sessionmaker_para


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
    )
    # httpx loga a URL completa, que contém o token do bot.
    for nome in ("httpx", "httpx2"):  # SDKs da IA usam httpx2
        logging.getLogger(nome).setLevel(logging.WARNING)
    settings = get_settings()
    engine = criar_engine(settings.database_url)
    init_db(engine)
    app = montar_app(settings, sessionmaker_para(engine))
    app.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
