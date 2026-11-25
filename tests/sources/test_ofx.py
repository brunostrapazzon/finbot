from datetime import date
from pathlib import Path

import pytest

from finbot.ingest.pipeline import ingerir
from finbot.sources.ofx import ler_ofx

FIXTURE = Path(__file__).parent.parent / "fixtures" / "inter_exemplo.ofx"


@pytest.fixture
def itens():
    return ler_ofx(FIXTURE.read_bytes(), conta="inter-corrente")


def test_le_quatro_transacoes(itens):
    assert [t.id_externo for t in itens] == ["FIC0001", "FIC0002", "FIC0003", "FIC0004"]
    assert all(t.fonte == "ofx" and t.conta == "inter-corrente" for t in itens)


def test_valores_em_centavos_exatos(itens):
    assert [t.valor for t in itens] == [-4590, 350000, -123456, -1800]


def test_data_local(itens):
    assert itens[0].data == date(2026, 11, 3)


def test_data_a_noite_continua_no_dia_local(itens):
    # 22:30 em Brasília = 01:30 UTC do dia seguinte
    assert itens[3].data == date(2026, 11, 12)


def test_acento_em_cp1252(itens):
    assert "Açougue Fictício" in itens[3].descricao


def test_ofx_duas_vezes_nao_duplica(sessao, itens):
    ingerir(sessao, itens)
    r = ingerir(sessao, ler_ofx(FIXTURE.read_bytes(), conta="inter-corrente"))
    assert r.novas == [] and r.repetidas == 4


def test_fatura_do_ofx_classificada(sessao, itens):
    from finbot.db.models import Transacao

    r = ingerir(sessao, itens)
    assert sessao.get(Transacao, r.novas[2]).tipo == "pagamento_fatura"


def test_arquivo_invalido_levanta_valueerror():
    with pytest.raises(ValueError):
        ler_ofx(b"isto nao e um ofx", conta="x")
