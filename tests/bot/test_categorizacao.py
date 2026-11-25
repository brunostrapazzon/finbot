from datetime import date

import pytest
import time_machine
from sqlalchemy import select

from finbot.db.models import Categoria, RegraCategorizacao, Transacao
from finbot.db.session import sessionmaker_para
from finbot.ingest.pipeline import ingerir
from finbot.sources.base import TransacaoNormalizada
from tests.bot.conftest import clique, msg


@pytest.fixture(autouse=True)
def _relogio():
    with time_machine.travel("2026-11-25 12:00 -03:00", tick=False):
        yield


@pytest.fixture
def db(engine):
    return sessionmaker_para(engine)


def tn(desc, valor, fonte="ofx", dia=10, **kw):
    return TransacaoNormalizada(
        fonte, f"{fonte}-{desc}-{dia}-{valor}", date(2026, 11, dia), valor, desc, "corrente", **kw
    )


async def _processar(app, db, itens):
    from finbot.bot.categorizacao import processar_resultado

    with db() as s:
        res = ingerir(s, itens)
    await processar_resultado(app, res)
    return res


def _categoria(db, nome):
    with db() as s:
        s.add(Categoria(nome=nome))
        s.commit()


async def test_pergunta_agrupa_por_estabelecimento(bot_app, db):
    _categoria(db, "Mercado")
    await _processar(
        bot_app,
        db,
        [
            tn("MERCADO BOM", -100, dia=1),
            tn("MERCADO BOM", -200, dia=2),
            tn("PADARIA", -50, dica_categoria="Food"),
        ],
    )
    perguntas = [t for t in bot_app.fake.textos() if "Qual a categoria" in t]
    assert len(perguntas) == 2
    assert "sugestão: Food" in perguntas[1]


async def test_escolher_categoria_cria_regra_e_aplica_nas_irmas(bot_app, db):
    _categoria(db, "Mercado")
    res = await _processar(
        bot_app, db, [tn("MERCADO BOM", -100, dia=1), tn("MERCADO BOM", -200, dia=2)]
    )
    await bot_app.process_update(clique(bot_app, dict(bot_app.fake.botoes())["Mercado"]))
    with db() as s:
        assert s.scalar(select(RegraCategorizacao.padrao)) == "MERCADO BOM"
        cats = s.scalars(select(Transacao.categoria_id).where(Transacao.id.in_(res.novas))).all()
        assert all(c is not None for c in cats)
    assert "2 transações" in bot_app.fake.textos()[-1]
    with db() as s:
        assert ingerir(s, [tn("MERCADO BOM", -300, dia=3)]).sem_categoria == []


async def test_nova_categoria_pelo_botao(bot_app, db):
    await _processar(bot_app, db, [tn("ACADEMIA X", -9900)])
    await bot_app.process_update(clique(bot_app, dict(bot_app.fake.botoes())["+ Nova"]))
    await bot_app.process_update(msg(bot_app, "Saúde"))
    with db() as s:
        cat = s.scalar(select(Categoria).where(Categoria.nome == "Saúde"))
        assert cat is not None
        assert s.scalar(select(Transacao.categoria_id)) == cat.id


async def test_transferencia_minha_pelo_botao(bot_app, db):
    await _processar(bot_app, db, [tn("PIX ENVIADO FULANO DA SILVA", -50000)])
    botao = dict(bot_app.fake.botoes())["Transferência minha"]
    await bot_app.process_update(clique(bot_app, botao))
    with db() as s:
        assert s.scalar(select(Transacao.tipo)) == "transferencia_interna"
        assert s.scalar(select(RegraCategorizacao.tipo)) == "transferencia_interna"


async def test_pular_deixa_sem_categoria(bot_app, db):
    await _processar(bot_app, db, [tn("LOJA", -100)])
    await bot_app.process_update(clique(bot_app, dict(bot_app.fake.botoes())["Pular"]))
    with db() as s:
        assert s.scalar(select(Transacao.categoria_id)) is None
        assert s.scalar(select(RegraCategorizacao)) is None


async def test_suspeita_mesma_remove_a_manual(bot_app, db):
    await _processar(bot_app, db, [tn("ALMOCO RESTAURANTE X", -3200, fonte="manual")])
    res = await _processar(bot_app, db, [tn("RESTAURANTE X", -3200, fonte="pluggy")])
    pergunta = bot_app.fake.mensagem_com("duplicado")
    assert (
        "É a mesma (manter só uma)",
        f"dup:{res.suspeitas[0]}:mesma",
    ) in bot_app.fake.botoes_de(pergunta)
    await bot_app.process_update(clique(bot_app, f"dup:{res.suspeitas[0]}:mesma"))
    with db() as s:
        restantes = s.scalars(select(Transacao)).all()
        assert [(t.fonte, t.suspeita_de) for t in restantes] == [("pluggy", None)]


async def test_suspeita_ofx_e_pluggy_mantem_a_do_pluggy(bot_app, db):
    await _processar(bot_app, db, [tn("RESTAURANTE X", -3200, fonte="pluggy")])
    res = await _processar(bot_app, db, [tn("RESTAURANTE X", -3200, fonte="ofx")])
    await bot_app.process_update(clique(bot_app, f"dup:{res.suspeitas[0]}:mesma"))
    with db() as s:
        assert [t.fonte for t in s.scalars(select(Transacao)).all()] == ["pluggy"]


async def test_suspeita_diferentes_mantem_as_duas(bot_app, db):
    await _processar(bot_app, db, [tn("ALMOCO RESTAURANTE X", -3200, fonte="manual")])
    res = await _processar(bot_app, db, [tn("RESTAURANTE X", -3200, fonte="pluggy")])
    await bot_app.process_update(clique(bot_app, f"dup:{res.suspeitas[0]}:diferentes"))
    with db() as s:
        assert [t.suspeita_de for t in s.scalars(select(Transacao)).all()] == [None, None]


async def test_callback_data_cabe_em_64_bytes(bot_app, db):
    with db() as s:
        s.add_all([Categoria(nome=f"Categoria com nome bem comprido {i}") for i in range(12)])
        s.commit()
    await _processar(bot_app, db, [tn("LOJA", -100)])
    assert all(len(d.encode()) <= 64 for _, d in bot_app.fake.botoes())


async def test_clique_em_transacao_que_nao_existe_mais(bot_app):
    await bot_app.process_update(clique(bot_app, "cat:999999:1"))
    assert "não existe mais" in bot_app.fake.textos()[-1]


async def test_resolver_duplicado_repassa_outras_suspeitas_para_a_mantida(bot_app, db):
    await _processar(bot_app, db, [tn("CAFE", -500, fonte="ofx")])
    res = await _processar(bot_app, db, [tn("CAFE", -500, fonte="pluggy", dia=10)])
    with db() as s:  # outra suspeita apontando para a mesma transação (dado legado)
        orig = s.get(Transacao, res.suspeitas[0]).suspeita_de
        extra = Transacao(
            fonte="manual",
            id_externo="m-extra",
            data=date(2026, 11, 10),
            valor=-500,
            descricao="CAFE",
            estabelecimento="CAFE",
            tipo="gasto",
            conta="dinheiro",
            suspeita_de=orig,
        )
        s.add(extra)
        s.commit()
        extra_id = extra.id
    await bot_app.process_update(clique(bot_app, f"dup:{res.suspeitas[0]}:mesma"))
    with db() as s:
        assert s.get(Transacao, extra_id).suspeita_de == res.suspeitas[0]


async def test_botao_mostra_nome_sem_entidade_html(bot_app, db):
    _categoria(db, "Bares & Lazer")
    await _processar(bot_app, db, [tn("BAR DO ZE", -100)])
    await bot_app.process_update(clique(bot_app, dict(bot_app.fake.botoes())["Bares & Lazer"]))
    assert "BAR DO ZE → Bares & Lazer" in bot_app.fake.textos()[-1]


async def test_nome_de_categoria_vazio_pede_de_novo(bot_app, db):
    await _processar(bot_app, db, [tn("ACADEMIA X", -9900)])
    await bot_app.process_update(clique(bot_app, dict(bot_app.fake.botoes())["+ Nova"]))
    await bot_app.process_update(msg(bot_app, "   ."))
    assert "nome" in bot_app.fake.textos()[-1].lower()
    await bot_app.process_update(msg(bot_app, "Saúde"))
    with db() as s:
        assert s.scalars(select(Categoria.nome)).all() == ["Saúde"]


async def test_muitas_perguntas_vem_em_lotes(bot_app, db):
    from finbot.bot.categorizacao import MAX_PERGUNTAS

    await _processar(bot_app, db, [tn(f"LOJA {chr(65 + i)}", -100 - i) for i in range(15)])
    perguntas = [t for t in bot_app.fake.textos() if "Qual a categoria" in t]
    assert len(perguntas) == MAX_PERGUNTAS
    assert f"Mais {15 - MAX_PERGUNTAS} lugares sem categoria" in bot_app.fake.textos()[-1]
    bot_app.fake.limpar()
    await bot_app.process_update(msg(bot_app, "/pendentes"))
    perguntas = [t for t in bot_app.fake.textos() if "Qual a categoria" in t]
    assert len(perguntas) == MAX_PERGUNTAS  # as mesmas, até serem respondidas


async def test_pendentes_sem_nada(bot_app):
    await bot_app.process_update(msg(bot_app, "/pendentes"))
    assert "Nada sem categoria" in bot_app.fake.textos()[-1]
