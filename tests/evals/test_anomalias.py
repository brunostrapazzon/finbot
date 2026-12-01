from datetime import date, timedelta

from evals.anomalias import Base, Contagem, contar, escolher, por_regra
from finbot.ml.anomalias import Gasto

D0 = date(2026, 1, 1)


def _base() -> Base:
    gastos = [Gasto(i, D0 + timedelta(days=i), "BAR", None, 5000) for i in range(10)]
    gastos += [Gasto(100, D0 + timedelta(days=20), "BAR", None, 50000)]  # anomalia
    gastos += [Gasto(101, D0 + timedelta(days=21), "BAR", None, 22000)]  # alto, mas normal
    return Base(gastos, frozenset({100}), desde=D0 + timedelta(days=5))


def test_metricas_da_contagem():
    c = Contagem(vp=3, fp=1, fn=1)
    assert c.precisao == 0.75 and c.recall == 0.75 and c.f1 == 0.75
    assert Contagem().f1 == 0.0


def test_contar_ignora_o_aquecimento_e_separa_acertos_de_alarmes():
    c = contar([_base()], por_regra(4.0))
    assert (c.vp, c.fp, c.fn) == (1, 1, 0)
    assert c.normais == 6  # 5 do BAR depois do aquecimento + o gasto alto normal


def test_escolher_fica_com_o_maior_f1():
    fator, c = escolher([_base()], [2.0, 5.0, 20.0], por_regra)
    assert fator == 5.0 and c.f1 == 1.0
