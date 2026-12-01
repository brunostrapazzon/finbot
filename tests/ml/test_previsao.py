from datetime import date

from finbot.engine import consultas
from finbot.ml.previsao import HistMes, ingenua, prever_saldo, regressao, restante_medio
from finbot.seed import popular

HOJE = date(2026, 11, 25)


def test_ingenua_e_a_media_dos_finais():
    hist = [HistMes(0, 1000), HistMes(0, 3000)]
    assert ingenua(hist, parcial=999) == 2000


def test_restante_medio_soma_ao_parcial_o_que_costuma_vir_depois():
    hist = [HistMes(500, 1500), HistMes(700, 1900)]  # depois do dia: +1000 e +1200
    assert restante_medio(hist, parcial=300) == 300 + 1100


def test_regressao_acerta_relacao_linear():
    hist = [HistMes(p, 2 * p + 100) for p in (100, 200, 300, 400)]
    assert regressao(hist, parcial=250) == 600


def test_regressao_com_poucos_meses_usa_o_restante_medio():
    hist = [HistMes(500, 1500), HistMes(700, 1900)]
    assert regressao(hist, parcial=300) == restante_medio(hist, parcial=300)


def test_prever_saldo_na_base_ficticia(sessao):
    popular(sessao, HOJE)
    p = prever_saldo(sessao, HOJE)
    assert p["meses"] == 11
    real = consultas.saldo_intervalo(sessao, date(2026, 11, 1), HOJE)
    assert p["saldo_ate_ontem"] == real
    assert isinstance(p["previsto"], int) and p["erro_medio"] > 0
    assert p["periodo"]["id"] == "mes:2026-11"


def test_sem_historico_nao_preve(sessao):
    p = prever_saldo(sessao, HOJE)
    assert p["previsto"] is None and p["meses"] == 0
