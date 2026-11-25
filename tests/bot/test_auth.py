import logging

from tests.bot.conftest import clique, msg


async def test_chat_autorizado_recebe_resposta(bot_app):
    await bot_app.process_update(msg(bot_app, "/ajuda"))
    assert bot_app.fake.textos()


async def test_mensagem_de_outro_chat_e_ignorada_e_logada_sem_texto(bot_app, caplog):
    caplog.set_level(logging.INFO)
    await bot_app.process_update(msg(bot_app, "/start segredo", chat_id=999))
    assert bot_app.fake.textos() == []
    assert "999" in caplog.text
    assert "segredo" not in caplog.text


async def test_callback_de_outro_chat_e_ignorado(bot_app):
    await bot_app.process_update(clique(bot_app, "ciclo:calendario", chat_id=999))
    assert [e for e, _ in bot_app.fake.chamadas if e != "getMe"] == []


async def test_grupo_e_ignorado_mesmo_com_id_igual(bot_app):
    await bot_app.process_update(msg(bot_app, "/ajuda", tipo="group"))
    assert bot_app.fake.textos() == []
