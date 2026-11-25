from datetime import date

import pytest

from finbot.sources.manual import ErroLancamento, parse_lancamento

HOJE = date(2026, 11, 25)


def test_simples():
    [t] = parse_lancamento("almoço 32", HOJE)
    assert (t.descricao, t.valor, t.data, t.fonte, t.conta) == (
        "almoço",
        -3200,
        HOJE,
        "manual",
        "dinheiro",
    )
    assert len(t.id_externo.split("-")[0]) == 32


def test_ontem_com_centavos():
    [t] = parse_lancamento("uber 18,90 ontem", HOJE)
    assert t.valor == -1890 and t.data == date(2026, 11, 24)


def test_data_explicita():
    [t] = parse_lancamento("mercado 250,00 12/11", HOJE)
    assert t.data == date(2026, 11, 12)


def test_data_no_futuro_vai_para_ano_anterior():
    [t] = parse_lancamento("presente 50 20/12", HOJE)
    assert t.data == date(2025, 12, 20)


def test_descricao_com_varias_palavras_e_rs():
    [t] = parse_lancamento("feira do bairro R$ 1.234,56", HOJE)
    assert t.descricao == "feira do bairro" and t.valor == -123456


def test_parcelado_em_12x():
    ts = parse_lancamento("tv 1200 em 12x", HOJE)
    assert len(ts) == 12
    assert all(t.valor == -10000 for t in ts)
    assert [t.parcela for t in ts] == [f"{i}/12" for i in range(1, 13)]
    assert (
        ts[0].data == HOJE and ts[1].data == date(2026, 12, 25) and ts[2].data == date(2027, 1, 25)
    )
    assert len({t.id_externo for t in ts}) == 12


def test_parcelas_com_resto_na_ultima():
    ts = parse_lancamento("curso 100 em 3x", HOJE)
    assert [t.valor for t in ts] == [-3333, -3333, -3334]


def test_parcela_no_dia_31_ajusta_para_o_fim_do_mes():
    ts = parse_lancamento("x 30 em 2x", date(2026, 1, 31))
    assert ts[1].data == date(2026, 2, 28)


@pytest.mark.parametrize("texto", ["32", "almoço", "", "almoço abc", "tv 100 em 0x", "x 10 31/02"])
def test_invalido(texto):
    assert isinstance(parse_lancamento(texto, HOJE), ErroLancamento)


@pytest.mark.parametrize(
    "texto",
    [
        "quanto gastei no dia 15",
        "gastos de 2025",
        "quanto gastei em novembro de 2025",
        "qual meu gasto com uber 30",
        "uber 30?",
        "show 2026",
    ],
)
def test_pergunta_ou_ano_nao_vira_lancamento(texto):
    assert isinstance(parse_lancamento(texto, HOJE), ErroLancamento)


def test_parcelas_compartilham_o_lote():
    ts = parse_lancamento("tv 1200 em 12x", HOJE)
    lotes = {t.id_externo.split("-")[0] for t in ts}
    assert len(lotes) == 1
