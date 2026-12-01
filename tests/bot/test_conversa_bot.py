import pytest
import time_machine

from finbot.ai.cadeia import CadeiaLLM
from finbot.bot.conversa import ligar_ia
from tests.ai.test_conversa import Roteiro, chamada, texto
from tests.bot.conftest import clique, msg


@pytest.fixture(autouse=True)
def _relogio():
    with time_machine.travel("2026-11-25 12:00 -03:00", tick=False):
        yield


def _envios(app):
    return [d for e, d in app.fake.chamadas if e == "sendMessage"]


def rota(nome):
    return chamada("escolher_rota", rota=nome)


async def test_texto_livre_vai_para_a_ia(bot_app):
    p = Roteiro(
        rota("gastos"),
        chamada("gasto_total", periodo_id="mes_atual"),
        texto("Você gastou R$ 32,00."),
    )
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


async def _categoria_mercado(bot_app):
    await bot_app.process_update(msg(bot_app, "/categoria nova Mercado"))


async def test_proposta_mostra_botoes_e_so_muda_ao_confirmar(bot_app, engine):
    from sqlalchemy import select

    from finbot.db.models import Categoria
    from finbot.db.session import sessionmaker_para

    await _categoria_mercado(bot_app)
    p = Roteiro(chamada("propor_limite", categoria="Mercado", valor_reais=900))
    ligar_ia(bot_app, CadeiaLLM([p]))
    await bot_app.process_update(msg(bot_app, "coloca o limite de mercado em 900"))
    resposta = _envios(bot_app)[-1]
    assert resposta["text"].startswith("Preparei: definir o limite mensal de Mercado em R$ 900,00")
    botoes = bot_app.fake.botoes_de(resposta)
    assert [t for t, _ in botoes] == ["Confirmar", "Cancelar"]

    def limite():
        with sessionmaker_para(engine)() as s:
            return s.scalar(select(Categoria.limite_mensal).where(Categoria.nome == "Mercado"))

    assert limite() is None
    await bot_app.process_update(clique(bot_app, botoes[0][1]))
    assert limite() == 90000
    assert bot_app.fake.textos()[-1] == "Feito: limite mensal de Mercado agora é R$ 900,00."


async def test_cancelar_nao_muda_nada(bot_app):
    await _categoria_mercado(bot_app)
    p = Roteiro(chamada("propor_limite", categoria="Mercado", valor_reais=900))
    ligar_ia(bot_app, CadeiaLLM([p]))
    await bot_app.process_update(msg(bot_app, "coloca o limite de mercado em 900"))
    cancelar = bot_app.fake.botoes_de(_envios(bot_app)[-1])[1][1]
    await bot_app.process_update(clique(bot_app, cancelar))
    assert bot_app.fake.textos()[-1] == "Ok, não fiz nada."


async def test_clique_de_outro_chat_e_ignorado(bot_app):
    await _categoria_mercado(bot_app)
    p = Roteiro(chamada("propor_limite", categoria="Mercado", valor_reais=900))
    ligar_ia(bot_app, CadeiaLLM([p]))
    await bot_app.process_update(msg(bot_app, "coloca o limite de mercado em 900"))
    confirmar = bot_app.fake.botoes_de(_envios(bot_app)[-1])[0][1]
    antes = len(bot_app.fake.chamadas)
    await bot_app.process_update(clique(bot_app, confirmar, chat_id=666))
    assert not [e for e, _ in bot_app.fake.chamadas[antes:] if e == "editMessageText"]


async def test_pedido_de_mudanca_com_numero_nao_vira_lancamento(bot_app, engine):
    from sqlalchemy import func, select

    from finbot.db.models import Transacao
    from finbot.db.session import sessionmaker_para

    await _categoria_mercado(bot_app)
    p = Roteiro(chamada("propor_limite", categoria="Mercado", valor_reais=900))
    ligar_ia(bot_app, CadeiaLLM([p]))
    await bot_app.process_update(msg(bot_app, "coloca o limite de mercado em 900"))
    with sessionmaker_para(engine)() as s:
        assert s.scalar(select(func.count()).select_from(Transacao)) == 0


async def test_acoes_lista_pendentes_com_botoes(bot_app, engine):
    from finbot.acoes import propor_limite
    from finbot.db.session import sessionmaker_para

    await bot_app.process_update(msg(bot_app, "/acoes"))
    assert _envios(bot_app)[-1]["text"] == "Nenhuma ação esperando confirmação."
    await _categoria_mercado(bot_app)
    with sessionmaker_para(engine)() as s:
        propor_limite(s, "Mercado", 90000, origem="mcp")
    await bot_app.process_update(msg(bot_app, "/acoes"))
    ultima = _envios(bot_app)[-1]
    assert ultima["text"].startswith("Proposta (mcp): definir o limite mensal de Mercado")
    assert [t for t, _ in bot_app.fake.botoes_de(ultima)] == ["Confirmar", "Cancelar"]


async def test_gasto_com_verbo_de_mudanca_continua_sendo_lancamento(bot_app):
    p = Roteiro()
    ligar_ia(bot_app, CadeiaLLM([p]))
    await bot_app.process_update(msg(bot_app, "troca de óleo 150"))
    assert "Anotado: troca de óleo R$ 150,00" in _envios(bot_app)[0]["text"]
    assert p.recebido == []
