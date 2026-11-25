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
        self.arquivos: dict[str, bytes] = {}

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    @property
    def read_timeout(self):
        return 5

    async def do_request(self, url, method, request_data=None, *args, **kwargs):
        for caminho, conteudo in self.arquivos.items():
            if url.endswith(caminho):
                return 200, conteudo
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
        elif endpoint == "getFile":
            fid = dados["file_id"]
            res = {"file_id": fid, "file_unique_id": fid, "file_path": f"documents/{fid}"}
        else:
            res = True
        return 200, json.dumps({"ok": True, "result": res}).encode()

    def textos(self) -> list[str]:
        return [d["text"] for e, d in self.chamadas if e in ("sendMessage", "editMessageText")]

    def ultimo(self, endpoint="sendMessage") -> dict:
        return [d for e, d in self.chamadas if e == endpoint][-1]

    def botoes_de(self, dados: dict) -> list[tuple[str, str]]:
        markup = dados.get("reply_markup")
        if isinstance(markup, str):
            markup = json.loads(markup)
        if not markup:
            return []
        return [(b["text"], b["callback_data"]) for ln in markup["inline_keyboard"] for b in ln]

    def botoes(self, endpoint="sendMessage") -> list[tuple[str, str]]:
        """(texto, callback_data) dos botões da última mensagem."""
        return self.botoes_de(self.ultimo(endpoint))

    def mensagem_com(self, trecho: str) -> dict:
        return next(d for e, d in self.chamadas if e == "sendMessage" and trecho in d["text"])

    def limpar(self):
        self.chamadas.clear()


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


def _de(chat_id):
    return {"id": chat_id, "is_bot": False, "first_name": "B"}


def msg(app, texto, chat_id=CHAT_OK, tipo="private"):
    m = {
        "message_id": next(_ids),
        "date": 0,
        "chat": _chat(chat_id, tipo),
        "from": _de(chat_id),
        "text": texto,
    }
    if texto.startswith("/"):
        m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto.split()[0])}]
    return Update.de_json({"update_id": next(_ids), "message": m}, app.bot)


def documento(app, nome, conteudo: bytes, chat_id=CHAT_OK):
    fid = f"f{next(_ids)}"
    app.fake.arquivos[f"documents/{fid}"] = conteudo
    m = {
        "message_id": next(_ids),
        "date": 0,
        "chat": _chat(chat_id),
        "from": _de(chat_id),
        "document": {"file_id": fid, "file_unique_id": fid, "file_name": nome},
    }
    return Update.de_json({"update_id": next(_ids), "message": m}, app.bot)


def clique(app, dados, chat_id=CHAT_OK):
    return Update.de_json(
        {
            "update_id": next(_ids),
            "callback_query": {
                "id": str(next(_ids)),
                "chat_instance": "x",
                "from": _de(chat_id),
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
