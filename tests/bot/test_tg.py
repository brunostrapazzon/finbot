import pytest
from telegram import Update

from finbot.bot.tg import callback, dados_callback, mensagem, texto
from tests.bot.conftest import clique, msg


async def test_mensagem_e_texto(bot_app):
    u = msg(bot_app, "oi")
    assert mensagem(u).text == "oi" and texto(u) == "oi"


async def test_callback_e_dados(bot_app):
    u = clique(bot_app, "cat:1:2")
    assert dados_callback(callback(u)) == "cat:1:2"


def test_update_sem_mensagem_levanta_erro_claro():
    u = Update(update_id=1)
    with pytest.raises(RuntimeError, match="sem mensagem"):
        mensagem(u)
    with pytest.raises(RuntimeError, match="sem callback"):
        callback(u)
