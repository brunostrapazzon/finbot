"""Servidor MCP: consultas só de leitura e propostas que esperam aprovação humana."""

from datetime import date

import pytest
from mcp import Client
from sqlalchemy import select

from finbot.acoes import pendentes
from finbot.db.models import Auditoria, Categoria
from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.mcp_servidor import criar_servidor
from tests.ai.test_privacidade import _pix_para_maria
from tests.conftest import URL_TESTE

HOJE = date(2026, 11, 22)
LEITURA = {
    "gasto_total",
    "gasto_por_categoria",
    "comparar_periodos",
    "status_limites",
    "status_metas",
    "maiores_gastos",
    "entradas_saidas",
    "previsao_saldo",
    "gastos_fora_do_padrao",
}
PROPOSTAS = {"propor_limite", "propor_categoria"}


@pytest.fixture
def engine(engine, tmp_path):
    # As ferramentas síncronas podem rodar em outra thread: SQLite em memória ficaria vazio lá.
    if URL_TESTE:
        return engine
    arquivo = criar_engine(f"sqlite:///{(tmp_path / 'mcp.db').as_posix()}")
    init_db(arquivo)
    return arquivo


@pytest.fixture
def fabrica(engine, base, sessao):
    sessao.commit()
    return sessionmaker_para(engine)


def _cliente(fabrica) -> Client:
    # Abrir o cliente dentro do teste: numa fixture assíncrona, o anyio fecha em outra tarefa.
    return Client(criar_servidor(fabrica, hoje=lambda: HOJE), raise_exceptions=True)


async def test_ferramentas_e_marcas_de_leitura(fabrica):
    async with _cliente(fabrica) as cliente:
        ferramentas = {t.name: t for t in (await cliente.list_tools()).tools}
        assert set(ferramentas) == LEITURA | PROPOSTAS
        for nome in LEITURA:
            assert ferramentas[nome].annotations.read_only_hint is True
        for nome in PROPOSTAS:
            assert ferramentas[nome].annotations.read_only_hint is False
            assert "aprov" in ferramentas[nome].description


async def test_consulta_devolve_valores_em_reais(fabrica):
    async with _cliente(fabrica) as cliente:
        r = await cliente.call_tool(
            "gasto_total", {"periodo_id": "mes_atual", "categoria": "Mercado"}
        )
        assert r.structured_content["total"] == "R$ 640,00"
        assert r.structured_content["qtd"] == 2


async def test_periodo_invalido_vira_erro_e_nao_excecao(fabrica):
    async with _cliente(fabrica) as cliente:
        r = await cliente.call_tool("gasto_total", {"periodo_id": "ontem a noite"})
        assert r.structured_content["erro"] == "periodo_invalido"


async def test_nome_de_pessoa_nao_sai_pelo_mcp(fabrica):
    with fabrica() as s:
        _pix_para_maria(s)
        s.commit()
    async with Client(criar_servidor(fabrica, hoje=lambda: HOJE)) as c:
        r = await c.call_tool("maiores_gastos", {"periodo_id": "mes_atual", "n": 10})
    texto = str(r.structured_content)
    assert "MARIA" not in texto and "PESSOA_1" in texto


async def test_proposta_pelo_mcp_fica_esperando_aprovacao(fabrica):
    async with _cliente(fabrica) as cliente:
        r = await cliente.call_tool("propor_limite", {"categoria": "Mercado", "valor_reais": 900})
        assert "confirmar" in r.structured_content["mensagem"]
        with fabrica() as s:
            assert (
                s.scalar(select(Categoria.limite_mensal).where(Categoria.nome == "Mercado"))
                == 80000
            )
            assert len(pendentes(s)) == 1
            assert s.scalars(select(Auditoria.quem)).all() == ["mcp"]


async def test_previsao_e_fora_do_padrao(fabrica):
    async with _cliente(fabrica) as cliente:
        r = await cliente.call_tool("previsao_saldo", {})
        assert r.structured_content["periodo"]["id"] == "mes:2026-11"
        r = await cliente.call_tool("gastos_fora_do_padrao", {"periodo_id": "mes_atual"})
        assert r.structured_content == {"itens": []}


async def test_apelido_de_pessoa_e_estavel_entre_chamadas(fabrica):
    with fabrica() as s:
        _pix_para_maria(s)
        s.commit()
    async with _cliente(fabrica) as c:
        args = {"periodo_id": "mes_atual", "n": 10}
        a = await c.call_tool("maiores_gastos", args)
        b = await c.call_tool("maiores_gastos", args)
    assert str(a.structured_content).count("PESSOA_1") == str(b.structured_content).count(
        "PESSOA_1"
    )
    assert "PESSOA_2" not in str(b.structured_content)
