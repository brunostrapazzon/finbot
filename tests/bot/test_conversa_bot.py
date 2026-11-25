import pytest
import time_machine

from finbot.ai.cadeia import CadeiaLLM
from finbot.bot.conversa import ligar_ia
from tests.ai.test_conversa import Roteiro, chamada, texto
from tests.bot.conftest import msg


@pytest.fixture(autouse=True)
def _relogio():
    with time_machine.travel("2026-11-25 12:00 -03:00", tick=False):
        yield


def _envios(app):
    return [d for e, d in app.fake.chamadas if e == "sendMessage"]


async def test_texto_livre_vai_para_a_ia(bot_app):
    p = Roteiro(chamada("gasto_total", periodo_id="mes_atual"), texto("Você gastou R$ 32,00."))
    ligar_ia(bot_app, CadeiaLLM([p]))
    await bot_app.process_update(msg(bot_app, "almoço 32"))
    await bot_app.process_update(msg(bot_app, "quanto gastei esse mês?"))
    ultima = _envios(bot_app)[-1]
    assert ultima["text"] == "Você gastou R$ 32,00."
    assert "parse_mode" not in ultima  # texto da IA vai sem HTML


async def test_resumo_usa_redacao_da_ia(bot_app):
    p = Roteiro(texto("Mês com R$ 32,00 de saídas."))
    ligar_ia(bot_app, CadeiaLLM([p]))
    await bot_app.process_update(msg(bot_app, "almoço 32"))
    await bot_app.process_update(msg(bot_app, "/resumo mes"))
    assert _envios(bot_app)[-1]["text"].startswith("Mês com R$ 32,00")


async def test_sem_provedor_configurado_nao_liga(bot_app):
    ligar_ia(bot_app, CadeiaLLM([]))
    assert "conversa" not in bot_app.bot_data and "redigir" not in bot_app.bot_data
    await bot_app.process_update(msg(bot_app, "quanto gastei?"))
    assert "O que eu faço" in _envios(bot_app)[-1]["text"]
