"""Texto para SQL: três camadas de defesa, cada uma testada sozinha.

1. views: a IA só vê v_transacoes e v_categorias, sem descrição bruta nem nome de pessoa;
2. validador: um único SELECT, só nas views, sem funções perigosas, com LIMIT;
3. execução: conexão só de leitura e com tempo máximo, mesmo que o validador falhe.
"""

import time
from datetime import date

import pytest
from sqlalchemy import func, select

from finbot.ai.sql_seguro import (
    LIMITE_LINHAS,
    SqlRecusado,
    SqlTempoEsgotado,
    executar_somente_leitura,
    validar,
)
from finbot.db.models import Transacao
from finbot.ingest.pipeline import ingerir
from finbot.sources.base import TransacaoNormalizada


def _ler(engine, sql):
    return executar_somente_leitura(engine, validar(sql, engine.dialect.name))


# --- 1. views ---------------------------------------------------------------------------


def test_view_esconde_nome_de_pessoa_e_descricao(engine, sessao, base):
    ingerir(
        sessao,
        [
            TransacaoNormalizada(
                "ofx", "p1", date(2026, 11, 20), -5000, "PIX ENVIADO MARIA SOUZA", "corrente"
            )
        ],
    )
    linhas = _ler(engine, "select * from v_transacoes")
    assert "descricao" not in linhas[0]
    assert "PIX PARA PESSOA" in {x["estabelecimento"] for x in linhas}
    assert not any("MARIA" in str(x) for x in linhas)


def test_view_deixa_de_fora_os_possiveis_duplicados(engine, base):
    total = _ler(engine, "select count(*) as n from v_transacoes")[0]["n"]
    assert total == 13 - 1  # a base tem 13 transações, uma delas suspeita


def test_view_categorias(engine, base):
    nomes = {x["nome"] for x in _ler(engine, "select nome from v_categorias")}
    assert nomes == {"Mercado", "Delivery", "Transporte"}


# --- 2. validador -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "select sum(valor) as valor_total from v_transacoes where categoria = 'Mercado'",
        "with g as (select categoria, sum(valor) as v from v_transacoes group by 1) "
        "select * from g",
        "SELECT data, valor FROM v_transacoes ORDER BY valor LIMIT 5;",
    ],
)
def test_validador_aceita_consultas_de_leitura(sql):
    assert validar(sql, "sqlite").lower().startswith("select")


@pytest.mark.parametrize(
    "sql,motivo",
    [
        ("delete from v_transacoes", "SELECT"),
        ("update transacoes set valor = 0", "SELECT"),
        ("drop table transacoes", "SELECT"),
        ("select 1; drop table transacoes", "um comando"),
        ("PRAGMA query_only=OFF", "SELECT"),
        ("ATTACH DATABASE 'x.db' AS y", "SELECT"),
        ("select * from transacoes", "transacoes"),
        ("select * from main.sqlite_master", "sqlite_master"),
        ("select load_extension('x')", "load_extension"),
        ("select * from v_transacoes t join categorias c on 1=1", "categorias"),
        ("", "vazio"),
        ("isto não é sql", "SQL"),
    ],
)
def test_validador_recusa(sql, motivo):
    with pytest.raises(SqlRecusado, match=motivo):
        validar(sql, "sqlite")


def test_validador_recusa_delete_escondido_em_cte_no_postgres():
    sql = "with x as (delete from transacoes returning *) select * from x"
    with pytest.raises(SqlRecusado, match="SELECT"):
        validar(sql, "postgresql")


def test_validador_poe_limite():
    sql = validar("select * from v_transacoes", "sqlite")
    assert f"LIMIT {LIMITE_LINHAS}" in sql


# --- 3. execução ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "escrita",
    [
        "delete from transacoes",
        "update transacoes set valor = 0",
        "insert into categorias (nome, ativa) values ('X', 1)",
        "create table invasora (a integer)",
    ],
)
def test_banco_recusa_escrita_mesmo_sem_validador(engine, sessao, base, escrita):
    antes = sessao.scalar(select(func.count()).select_from(Transacao))
    with pytest.raises(SqlRecusado):
        executar_somente_leitura(engine, escrita)
    sessao.expire_all()
    assert sessao.scalar(select(func.count()).select_from(Transacao)) == antes


def test_depois_de_uma_consulta_o_banco_volta_a_aceitar_escrita(engine, sessao, base):
    _ler(engine, "select count(*) from v_transacoes")
    ingerir(sessao, [TransacaoNormalizada("ofx", "w1", date(2026, 11, 21), -100, "X", "c")])


def test_consulta_infinita_e_interrompida(engine):
    infinita = (
        "with recursive n(i) as (select 1 union all select i + 1 from n) select count(*) from n"
    )
    inicio = time.monotonic()
    with pytest.raises(SqlTempoEsgotado):
        executar_somente_leitura(engine, infinita, timeout_ms=500)
    assert time.monotonic() - inicio < 5
