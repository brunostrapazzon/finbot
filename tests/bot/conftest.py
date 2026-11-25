"""Application real do python-telegram-bot com a camada HTTP trocada por uma falsa."""

import itertools
import json

import pytest
from telegram import Update
from telegram.request import BaseRequest

from finbot.config import Settings
from finbot.db.session import sessionmaker_para

CHAT_OK = 1000
_ids = itertools.count(1)


class FakeRequest(BaseRequest):
    def __init__(self):
        self.chamadas: list[tuple[str, dict]] = []

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    @property
    def read_timeout(self):
        return 5

    async def do_request(self, url, method, request_data=None, *args, **kwargs):
        endpoint = url.rsplit("/", 1)[-1]
        dados = request_data.parameters if request_data else {}
        self.chamadas.append((endpoint, dados))
        if endpoint == "getMe":
            res = {"id": 1, "is_bot": True, "first_name": "finbot", "username": "finbot"}
        elif endpoint in ("sendMessage", "editMessageText", "sendDocument"):
            res = {
                "message_id": next(_ids),
                "date": 0,
                "chat": {"id": dados.get("chat_id", CHAT_OK), "type": "private"},
                "text": dados.get("text", ""),
            }
        else:
            res = True
        return 200, json.dumps({"ok": True, "result": res}).encode()

    def textos(self) -> list[str]:
        return [d["text"] for e, d in self.chamadas if e in ("sendMessage", "editMessageText")]

    def ultimo(self, endpoint="sendMessage") -> dict:
        return [d for e, d in self.chamadas if e == endpoint][-1]


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "123:ABC")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", str(CHAT_OK))
    return Settings(_env_file=None)


@pytest.fixture
async def bot_app(settings, engine):
    from finbot.bot.app import montar_app

    fake = FakeRequest()
    app = montar_app(settings, sessionmaker_para(engine), request=fake)
    await app.initialize()
    app.fake = fake
    yield app
    await app.shutdown()


def _chat(chat_id, tipo="private"):
    return {"id": chat_id, "type": tipo, "first_name": "B"}


def msg(app, texto, chat_id=CHAT_OK, tipo="private", **extra):
    m = {
        "message_id": next(_ids),
        "date": 0,
        "chat": _chat(chat_id, tipo),
        "from": {"id": chat_id, "is_bot": False, "first_name": "B"},
        "text": texto,
        **extra,
    }
    if texto.startswith("/"):
        m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto.split()[0])}]
    return Update.de_json({"update_id": next(_ids), "message": m}, app.bot)


def clique(app, dados, chat_id=CHAT_OK):
    return Update.de_json(
        {
            "update_id": next(_ids),
            "callback_query": {
                "id": str(next(_ids)),
                "chat_instance": "x",
                "from": {"id": chat_id, "is_bot": False, "first_name": "B"},
                "data": dados,
                "message": {
                    "message_id": next(_ids),
                    "date": 0,
                    "chat": _chat(chat_id),
                    "text": "pergunta",
                },
            },
        },
        app.bot,
    )
