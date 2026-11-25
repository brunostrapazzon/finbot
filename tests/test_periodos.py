from datetime import date

import pytest

from finbot.db.models import Config
from finbot.periodos import Ciclo, anterior, ciclo_de, resolver

CAL = Ciclo("calendario", 1, 0)
D5 = Ciclo("dia_fixo", 5, 0)
D31 = Ciclo("dia_fixo", 31, 0)


def _iv(iv):
    return (iv.inicio, iv.fim)


def test_mes_atual_calendario():
    assert _iv(resolver("mes_atual", date(2026, 11, 25), CAL)) == (
        date(2026, 11, 1),
        date(2026, 12, 1),
    )


def test_mes_atual_dia_fixo_antes_do_dia():
    assert _iv(resolver("mes_atual", date(2026, 11, 3), D5)) == (
        date(2026, 10, 5),
        date(2026, 11, 5),
    )


def test_mes_atual_dia_fixo_no_proprio_dia():
    assert _iv(resolver("mes_atual", date(2026, 11, 5), D5)) == (
        date(2026, 11, 5),
        date(2026, 12, 5),
    )


def test_mes_nomeado_dia_fixo():
    assert _iv(resolver("mes:2026-10", date(2026, 11, 25), D5)) == (
        date(2026, 10, 5),
        date(2026, 11, 5),
    )


def test_dia_31_em_fevereiro_sem_lacuna():
    jan = resolver("mes:2026-01", date(2026, 3, 10), D31)
    fev = resolver("mes:2026-02", date(2026, 3, 10), D31)
    mar = resolver("mes:2026-03", date(2026, 3, 10), D31)
    assert jan.fim == fev.inicio == date(2026, 2, 28)
    assert fev.fim == mar.inicio == date(2026, 3, 31)


def test_dia_31_hoje_em_marco_antes_do_31_cai_no_ciclo_de_fevereiro():
    assert _iv(resolver("mes_atual", date(2026, 3, 10), D31)) == (
        date(2026, 2, 28),
        date(2026, 3, 31),
    )


def test_semana_inicio_segunda():
    iv = resolver("semana_atual", date(2026, 11, 25), CAL)  # quarta
    assert _iv(iv) == (date(2026, 11, 23), date(2026, 11, 30))


def test_semana_inicio_domingo():
    iv = resolver("semana_atual", date(2026, 11, 25), Ciclo("calendario", 1, 6))
    assert _iv(iv) == (date(2026, 11, 22), date(2026, 11, 29))


def test_semana_anterior_e_nomeada():
    assert _iv(resolver("semana_anterior", date(2026, 11, 25), CAL)) == (
        date(2026, 11, 16),
        date(2026, 11, 23),
    )
    assert _iv(resolver("semana:2026-11-18", date(2026, 11, 25), CAL)) == (
        date(2026, 11, 16),
        date(2026, 11, 23),
    )


def test_ontem_e_dia_atual():
    assert _iv(resolver("ontem", date(2026, 1, 1), CAL)) == (date(2025, 12, 31), date(2026, 1, 1))
    assert _iv(resolver("dia_atual", date(2026, 1, 1), CAL)) == (date(2026, 1, 1), date(2026, 1, 2))


def test_anterior_mes_dia_e_semana():
    assert _iv(anterior(resolver("mes_atual", date(2026, 1, 10), CAL), CAL)) == (
        date(2025, 12, 1),
        date(2026, 1, 1),
    )
    assert _iv(anterior(resolver("mes:2026-03", date(2026, 3, 31), D31), D31)) == (
        date(2026, 2, 28),
        date(2026, 3, 31),
    )
    assert _iv(anterior(resolver("ontem", date(2026, 1, 1), CAL), CAL)) == (
        date(2025, 12, 30),
        date(2025, 12, 31),
    )
    assert _iv(anterior(resolver("semana_atual", date(2026, 11, 25), CAL), CAL)) == (
        date(2026, 11, 16),
        date(2026, 11, 23),
    )


def test_mes_anterior_igual_anterior_do_atual():
    hoje = date(2026, 11, 3)
    assert resolver("mes_anterior", hoje, D5) == anterior(resolver("mes_atual", hoje, D5), D5)


def test_periodo_id_canonico():
    assert resolver("mes_atual", date(2026, 11, 3), D5).periodo_id == "mes:2026-10"
    assert resolver("semana_atual", date(2026, 11, 25), CAL).periodo_id == "semana:2026-11-23"
    assert resolver("ontem", date(2026, 11, 25), CAL).periodo_id == "dia:2026-11-24"


@pytest.mark.parametrize("pid", ["ano_passado", "mes:2026-13", "mes:26-1", "semana:ontem", ""])
def test_id_invalido(pid):
    with pytest.raises(ValueError):
        resolver(pid, date(2026, 1, 1), CAL)


def test_ciclo_de_config():
    cfg = Config(ciclo_tipo="dia_fixo", ciclo_dia=5, semana_inicio=6)
    assert ciclo_de(cfg) == Ciclo("dia_fixo", 5, 6)


def test_dias_restantes_conta_hoje():
    from finbot.periodos import dias_restantes

    iv = resolver("mes_atual", date(2026, 11, 22), CAL)
    assert dias_restantes(iv, date(2026, 11, 22)) == 9
    assert dias_restantes(iv, date(2026, 12, 5)) == 0
