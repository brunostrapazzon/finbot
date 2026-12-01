from datetime import date
from pathlib import Path

import pytest

from finbot.ingest.pipeline import ingerir
from finbot.sources.csv_extrato import ler_csv

FIXTURE = Path(__file__).parent.parent / "fixtures" / "extrato_exemplo.csv"


@pytest.fixture
def itens():
    return ler_csv(FIXTURE.read_bytes(), conta="inter-csv")


def test_le_as_linhas_depois_do_cabecalho(itens):
    assert len(itens) == 5
    assert all(t.fonte == "csv" and t.conta == "inter-csv" for t in itens)


def test_datas_valores_e_acentos(itens):
    t = itens[0]
    assert (t.data, t.valor) == (date(2026, 11, 3), -4590)
    assert "Padaria São João" in t.descricao
    assert itens[1].valor == 350000 and itens[2].valor == -123456


def test_historico_e_descricao_sao_juntados(itens):
    assert itens[0].descricao == "Compra no débito Padaria São João"


def test_duas_compras_iguais_no_mesmo_dia_viram_duas(itens):
    cafes = [t for t in itens if "Café" in t.descricao]
    assert len(cafes) == 2 and cafes[0].id_externo != cafes[1].id_externo


def test_reimportar_nao_duplica(sessao, itens):
    ingerir(sessao, itens)
    r = ingerir(sessao, ler_csv(FIXTURE.read_bytes(), conta="inter-csv"))
    assert r.novas == [] and r.repetidas == 5


def test_utf8_com_bom_e_virgula_como_separador():
    conteudo = '﻿Data,Descrição,Valor\n2026-11-03,Mercado Bom,"-120,50"\n'.encode()
    [t] = ler_csv(conteudo, conta="x")
    assert (t.data, t.descricao, t.valor) == (date(2026, 11, 3), "Mercado Bom", -12050)


def test_valor_com_ponto_decimal():
    conteudo = b"data;descricao;valor\n03/11/2026;Uber;-18.90\n"
    assert ler_csv(conteudo, conta="x")[0].valor == -1890


@pytest.mark.parametrize(
    "conteudo",
    [b"", b"nada a ver\n1;2;3\n", b"Data;Descricao\n03/11/2026;sem valor\n"],
)
def test_arquivo_sem_colunas_reconhecidas(conteudo):
    with pytest.raises(ValueError, match="colunas"):
        ler_csv(conteudo, conta="x")


def test_linha_quebrada_e_pulada_sem_derrubar_o_resto():
    conteudo = (
        b"Data;Descricao;Valor\n03/11/2026;Uber;-18,90\n99/99/2026;X;-1,00\n04/11/2026;Ifood;abc\n"
    )
    assert [t.descricao for t in ler_csv(conteudo, conta="x")] == ["Uber"]
