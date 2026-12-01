from datetime import date, timedelta

from finbot.ml.anomalias import (
    Gasto,
    carregar_gastos,
    fora_do_padrao,
    isolation_forest,
    referencias,
    regra,
)
from finbot.seed import ids_anomalias, popular

HOJE = date(2026, 11, 25)
D0 = date(2026, 1, 1)


def _g(i: int, dia: int, estab: str, reais: float, cat: int | None = 1) -> Gasto:
    return Gasto(i, D0 + timedelta(days=dia), estab, cat, int(reais * 100))


def test_referencia_usa_so_o_que_veio_antes_e_o_mesmo_lugar():
    gastos = [_g(1, 0, "UBER", 20), _g(2, 1, "UBER", 30), _g(3, 2, "UBER", 40)]
    gastos += [_g(4, 3, "UBER", 300)]
    refs = referencias(gastos)
    # os três primeiros não têm 3 compras anteriores no mesmo lugar: caem na categoria/geral
    assert refs[0] is None
    assert refs[3] == 3000  # mediana de 20, 30 e 40 reais


def test_referencia_cai_para_a_categoria_e_depois_para_todos():
    gastos = [_g(i, i, "MERCADO", 100, cat=1) for i in range(1, 4)]
    gastos += [_g(10, 10, "MERCADO NOVO", 120, cat=1), _g(11, 11, "LOJA NOVA", 50, cat=None)]
    refs = referencias(gastos)
    assert refs[3] == 10000  # percentil 90 da categoria (100, 100, 100)
    assert refs[4] == 11400  # sem categoria: percentil 90 de todos (100, 100, 100, 120)


def test_lugar_novo_e_comparado_com_o_topo_da_categoria_e_nao_com_a_mediana():
    # Uber barato domina o Transporte: o primeiro abastecimento no posto é comparado com o
    # percentil 90 da categoria (R$ 41,60), e não com a mediana (R$ 32,00).
    gastos = [_g(i, i, "UBER", 20 + i % 25) for i in range(25)] + [_g(99, 31, "POSTO", 150)]
    assert referencias(gastos)[-1] == 4160
    assert regra(gastos, fator=5)[-1] is False


def test_regra_marca_o_que_passa_do_fator():
    gastos = [_g(i, i, "BAR", 50) for i in range(5)] + [_g(9, 9, "BAR", 400)]
    assert regra(gastos, fator=3) == [False] * 5 + [True]


def test_isolation_forest_acha_o_ponto_isolado_e_e_deterministico():
    gastos = [_g(i, i, "UBER", 20 + i % 10) for i in range(60)] + [_g(99, 61, "UBER", 900)]
    a = isolation_forest(gastos, contaminacao=0.02)
    assert a[-1] is True
    assert a == isolation_forest(gastos, contaminacao=0.02)


def test_carregar_gastos_ignora_parcelas_receitas_e_transferencias(sessao):
    popular(sessao, HOJE)
    gastos = carregar_gastos(sessao, ate=HOJE + timedelta(days=1))
    nomes = {g.estabelecimento for g in gastos}
    assert not any("MOVEIS" in n for n in nomes)
    assert not any("SALARIO" in n or "FATURA" in n for n in nomes)
    assert all(g.valor > 0 for g in gastos)


def test_fora_do_padrao_acha_a_anomalia_plantada_no_mes(sessao):
    popular(sessao, HOJE)
    # mês passado tem uma anomalia plantada: POSTO ESTRELA, R$ 900,00 no dia 22
    achados = fora_do_padrao(sessao, date(2026, 10, 1), date(2026, 11, 1))
    plantadas = set(ids_anomalias(sessao))
    assert any(a["id"] in plantadas and a["valor"] == 90000 for a in achados)
    for a in achados:
        assert a["referencia"] > 0 and a["valor"] > a["referencia"]
