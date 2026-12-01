from datetime import date, datetime

import pytest
from sqlalchemy import func, select

from finbot.bot.agenda import (
    agendar,
    alertar,
    checar_alertas,
    dia_ptb,
    enviar_pendentes,
    enviar_resumo,
    slot_mais_recente,
)
from finbot.db.models import Categoria, ResumoEnviado, Transacao
from finbot.db.session import get_config, sessionmaker_para
from finbot.relogio import TZ


@pytest.fixture
def db(engine):
    return sessionmaker_para(engine)


def _config(db, **campos):
    with db() as s:
        cfg = get_config(s)
        for k, v in campos.items():
            setattr(cfg, k, v)
        s.commit()


def _gasto(db, dia, valor, cat_id=None, mes=11):
    with db() as s:
        s.add(
            Transacao(
                fonte="ofx",
                id_externo=f"{mes}-{dia}-{valor}",
                data=date(2026, mes, dia),
                valor=-valor,
                descricao="LOJA",
                estabelecimento="LOJA",
                tipo="gasto",
                conta="c",
                categoria_id=cat_id,
            )
        )
        s.commit()


def _categoria(db, nome, limite):
    with db() as s:
        c = Categoria(nome=nome, limite_mensal=limite)
        s.add(c)
        s.commit()
        return c.id


def _envios(app):
    return [d["text"] for e, d in app.fake.chamadas if e == "sendMessage"]


async def test_resumo_nao_e_enviado_duas_vezes(bot_app, db):
    _gasto(db, 24, 3200)
    assert await enviar_resumo(bot_app, "diario", date(2026, 11, 25)) is True
    assert await enviar_resumo(bot_app, "diario", date(2026, 11, 25)) is False
    assert len(_envios(bot_app)) == 1
    assert "R$ 32,00" in _envios(bot_app)[0]
    with db() as s:
        assert s.scalar(select(ResumoEnviado.periodo_id)) == "dia:2026-11-24"


async def test_pendente_apos_reinicio_e_enviado(bot_app, db):
    _config(db, resumo_diario="08:00")
    # 07:00: o último horário vencido foi ontem 08:00 (resumo de 23/11), ainda não enviado
    assert await enviar_pendentes(bot_app, datetime(2026, 11, 25, 7, 0, tzinfo=TZ)) == ["diario"]
    assert await enviar_pendentes(bot_app, datetime(2026, 11, 25, 7, 30, tzinfo=TZ)) == []
    # 10:00: venceu o de hoje (resumo de 24/11)
    assert await enviar_pendentes(bot_app, datetime(2026, 11, 25, 10, 0, tzinfo=TZ)) == ["diario"]
    assert await enviar_pendentes(bot_app, datetime(2026, 11, 25, 11, 0, tzinfo=TZ)) == []
    with db() as s:
        assert sorted(s.scalars(select(ResumoEnviado.periodo_id))) == [
            "dia:2026-11-23",
            "dia:2026-11-24",
        ]


async def test_pendente_semanal_usa_o_ultimo_dia_de_inicio(bot_app, db):
    _config(db, resumo_semanal="09:00", semana_inicio=0)  # segunda
    # quarta 25/11: o último envio era segunda 23/11, cobrindo 16 a 22/11
    assert await enviar_pendentes(bot_app, datetime(2026, 11, 25, 8, 0, tzinfo=TZ)) == ["semanal"]
    with db() as s:
        assert s.scalar(select(ResumoEnviado.periodo_id)) == "semana:2026-11-16"


def test_slot_mais_recente():
    # diário 08:00: às 07:00 o último horário foi ontem
    assert slot_mais_recente(
        "diario", "08:00", datetime(2026, 11, 25, 7, 0, tzinfo=TZ), 0, date(2026, 11, 1)
    ) == date(2026, 11, 24)
    assert slot_mais_recente(
        "diario", "08:00", datetime(2026, 11, 25, 8, 0, tzinfo=TZ), 0, date(2026, 11, 1)
    ) == date(2026, 11, 25)
    # mensal com ciclo começando em 01/11, consultado em 01/11 antes da hora
    assert slot_mais_recente(
        "mensal",
        "09:00",
        datetime(2026, 11, 1, 8, 0, tzinfo=TZ),
        0,
        date(2026, 11, 1),
        date(2026, 10, 1),
    ) == date(2026, 10, 1)


async def test_alerta_uma_vez_por_periodo(db):
    cid = _categoria(db, "Lazer", 10000)
    _gasto(db, 10, 9000, cid)
    with db() as s:
        assert checar_alertas(s, date(2026, 11, 25)) == [
            "Lazer: R$ 90,00 de R$ 100,00 (90%) com 6 dias para acabar o mês."
        ]
        assert checar_alertas(s, date(2026, 11, 26)) == []
    _gasto(db, 2, 9500, cid, mes=12)
    with db() as s:
        assert len(checar_alertas(s, date(2026, 12, 3))) == 1


async def test_alerta_abaixo_do_pct_nao_dispara(db):
    cid = _categoria(db, "Lazer", 10000)
    _gasto(db, 10, 7900, cid)
    with db() as s:
        assert checar_alertas(s, date(2026, 11, 25)) == []


async def test_alertar_manda_mensagem(bot_app, db):
    import time_machine

    cid = _categoria(db, "Lazer", 10000)
    _gasto(db, 10, 9000, cid)  # 10/11/2026
    # alertar() usa o relógio real: sem congelar, o teste quebra quando o mês vira
    with time_machine.travel("2026-11-25 12:00 -03:00", tick=False):
        await alertar(bot_app)
    assert any("Lazer" in t and "90%" in t for t in _envios(bot_app))


async def test_resumo_desligado_nao_agenda(bot_app, db):
    agendar(bot_app)
    assert [j for j in bot_app.job_queue.jobs() if j.name.startswith("resumo:")] == []


async def test_agenda_os_ligados_e_reagenda_sem_duplicar(bot_app, db):
    _config(db, resumo_diario="08:00", resumo_mensal="09:00")
    agendar(bot_app)
    agendar(bot_app)
    nomes = sorted(j.name for j in bot_app.job_queue.jobs() if j.name.startswith("resumo:"))
    assert nomes == ["resumo:diario", "resumo:mensal"]


def test_dia_ptb_converte_segunda_e_domingo():
    assert dia_ptb(0) == 1  # segunda
    assert dia_ptb(6) == 0  # domingo


async def test_mensal_so_envia_no_inicio_do_ciclo(bot_app, db):
    from finbot.bot.agenda import job_resumo

    class Ctx:
        application = bot_app
        job = type("J", (), {"data": "mensal"})()

    _config(db, ciclo_tipo="dia_fixo", ciclo_dia=5)
    import time_machine

    with time_machine.travel("2026-11-04 09:00 -03:00", tick=False):
        await job_resumo(Ctx())
    with time_machine.travel("2026-11-05 09:00 -03:00", tick=False):
        await job_resumo(Ctx())
    with db() as s:
        assert s.scalar(select(func.count()).select_from(ResumoEnviado)) == 1
        assert s.scalar(select(ResumoEnviado.periodo_id)) == "mes:2026-10"


async def test_pendente_que_falha_nao_derruba_o_inicio(bot_app, db, monkeypatch, caplog):
    import finbot.bot.agenda as ag

    async def falha(*a):
        raise RuntimeError("Telegram fora com dado sensivel 640")

    _config(db, resumo_diario="08:00")
    monkeypatch.setattr(ag, "enviar_resumo", falha)
    assert await ag.enviar_pendentes(bot_app, datetime(2026, 11, 25, 10, 0, tzinfo=TZ)) == []
    assert "RuntimeError" in caplog.text and "640" not in caplog.text


async def test_erro_global_loga_so_o_tipo(bot_app, caplog):
    from finbot.bot.app import erro_global

    class Ctx:
        error = ValueError("descricao CAFE CENTRAL R$ 5,00")

    await erro_global(None, Ctx())
    assert "ValueError" in caplog.text and "CAFE" not in caplog.text
    assert erro_global in bot_app.error_handlers
