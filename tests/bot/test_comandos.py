from datetime import date

import pytest
import time_machine
from sqlalchemy import select

from finbot.db.models import Categoria, Meta, Transacao
from finbot.db.session import sessionmaker_para
from finbot.dinheiro import formatar
from tests.bot.conftest import msg


@pytest.fixture(autouse=True)
def _relogio():
    with time_machine.travel("2026-11-25 12:00 -03:00", tick=False):
        yield


@pytest.fixture
def db(engine):
    return sessionmaker_para(engine)


async def enviar(app, *textos):
    for t in textos:
        await app.process_update(msg(app, t))


async def test_categoria_nova_e_listagem(bot_app, db):
    await enviar(bot_app, "/categoria nova Mercado", "/categoria nova mercado", "/categorias")
    textos = bot_app.fake.textos()
    assert "Categoria criada: Mercado" in textos[0]
    assert "já existe" in textos[1]
    assert "Mercado" in textos[2]
    with db() as s:
        assert s.scalars(select(Categoria.nome)).all() == ["Mercado"]


async def test_limite_define_e_remove(bot_app, db):
    await enviar(bot_app, "/categoria nova Feira Livre", "/limite feira livre 800,50")
    with db() as s:
        assert s.scalar(select(Categoria.limite_mensal)) == 80050
    await enviar(bot_app, "/limite Feira Livre remover")
    with db() as s:
        assert s.scalar(select(Categoria.limite_mensal)) is None


async def test_limite_em_categoria_inexistente_lista_existentes(bot_app):
    await enviar(bot_app, "/categoria nova Mercado", "/limite Lazer 100")
    assert "Lazer não existe" in bot_app.fake.textos()[-1]
    assert "Mercado" in bot_app.fake.textos()[-1]


async def test_metas(bot_app, db):
    await enviar(
        bot_app, "/categoria nova Delivery", "/meta gasto Delivery 300", "/meta economia 500"
    )
    with db() as s:
        metas = s.scalars(select(Meta).order_by(Meta.id)).all()
        assert [(m.tipo, m.valor, m.categoria_id is not None) for m in metas] == [
            ("gasto_maximo", 30000, True),
            ("economia", 50000, False),
        ]
    await enviar(bot_app, "/metas")
    assert "guardar R$ 500,00" in bot_app.fake.textos()[-1]


async def test_comando_com_uso_errado_explica(bot_app):
    await enviar(bot_app, "/limite", "/meta qualquer", "/categoria")
    assert all("Uso:" in t for t in bot_app.fake.textos())


async def test_lancamento_simples(bot_app, db):
    await enviar(bot_app, "almoço 32")
    assert "Anotado: almoço R$ 32,00 em 25/11" in bot_app.fake.textos()[0]
    with db() as s:
        t = s.scalars(select(Transacao)).one()
        assert (t.valor, t.data, t.fonte) == (-3200, date(2026, 11, 25), "manual")


async def test_lancamento_parcelado_confirma_12_parcelas(bot_app, db):
    await enviar(bot_app, "tv 1200 em 12x")
    assert "12x de R$ 100,00" in bot_app.fake.textos()[0]
    with db() as s:
        assert len(s.scalars(select(Transacao)).all()) == 12


async def test_lancamento_sem_categoria_pergunta_uma_vez(bot_app):
    await enviar(bot_app, "/categoria nova Lazer")
    bot_app.fake.limpar()
    await enviar(bot_app, "cinema 40 em 2x")
    perguntas = [t for t in bot_app.fake.textos() if "Qual a categoria" in t]
    assert len(perguntas) == 1


async def test_texto_que_nao_e_lancamento_mostra_ajuda(bot_app):
    await enviar(bot_app, "oi tudo bem")
    assert "O que eu faço" in bot_app.fake.textos()[0]


async def test_resumo_mes_atual(bot_app):
    await enviar(bot_app, "almoço 32", "/resumo mes")
    ultimo = bot_app.fake.ultimo()
    assert "Resumo do mês" in ultimo["text"] and "R$ 32,00" in ultimo["text"]
    assert ultimo["parse_mode"] == "HTML"


async def test_resumo_parametro_invalido(bot_app):
    await enviar(bot_app, "/resumo ano")
    assert "Uso:" in bot_app.fake.textos()[0]


async def test_desfazer_apaga_o_ultimo_lancamento_inteiro(bot_app, db):
    await enviar(bot_app, "almoço 32", "tv 1200 em 12x", "/desfazer")
    assert "Desfeito: tv" in bot_app.fake.textos()[-1]
    with db() as s:
        assert [t.descricao for t in s.scalars(select(Transacao))] == ["almoço"]


async def test_desfazer_sem_lancamento(bot_app):
    await enviar(bot_app, "/desfazer")
    assert "Nenhum lançamento manual" in bot_app.fake.textos()[-1]


async def test_desfazer_nao_apaga_importados(bot_app, db):
    from finbot.ingest.pipeline import ingerir
    from finbot.sources.base import TransacaoNormalizada

    with db() as s:
        ingerir(s, [TransacaoNormalizada("ofx", "F1", date(2026, 11, 20), -100, "X", "c")])
    await enviar(bot_app, "/desfazer")
    with db() as s:
        assert len(s.scalars(select(Transacao)).all()) == 1


async def test_texto_puro_nao_mostra_entidade_html(bot_app):
    await enviar(bot_app, "pão & café 12")
    assert "Anotado: pão & café R$ 12,00" in bot_app.fake.textos()[0]


async def test_ajuda_lista_todos_os_comandos(bot_app):
    await enviar(bot_app, "/ajuda")
    texto = bot_app.fake.textos()[-1]
    for cmd in ("/desfazer", "/pendentes", "/sincronizar", "/resumo", "/importar", "/config"):
        assert cmd in texto


async def test_previsao_sem_historico(bot_app):
    await enviar(bot_app, "/previsao")
    assert "Ainda não há meses anteriores" in bot_app.fake.textos()[0]


async def test_previsao_com_historico(bot_app, db):
    from finbot.ml.previsao import prever_saldo
    from finbot.seed import popular

    with db() as s:
        popular(s, date(2026, 11, 25))
        p = prever_saldo(s, date(2026, 11, 25))
    await enviar(bot_app, "/previsao")
    texto = bot_app.fake.textos()[0]
    assert "Previsão para o fim do mês" in texto
    assert formatar(p["previsto"]) in texto and formatar(p["erro_medio"]) in texto
    assert "11 meses" in texto
