from evals.previsao import erros, mae
from finbot.ml.previsao import HistMes


def test_backtest_so_usa_meses_anteriores_e_comeca_no_quarto():
    # Finais 100, 100, 100 e depois 400: a ingênua prevê 100 para o 4º mês e erra 300.
    base = {5: [HistMes(0, 100), HistMes(0, 100), HistMes(0, 100), HistMes(0, 400)]}
    e = erros([base], "ingenua")
    assert e == {5: [300]}
    assert mae(e) == 300


def test_restante_medio_usa_o_parcial_do_mes_previsto():
    base = {10: [HistMes(50, 100)] * 3 + [HistMes(350, 400)]}
    assert erros([base], "restante_medio") == {10: [0]}
