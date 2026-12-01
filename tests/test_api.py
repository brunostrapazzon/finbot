from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from finbot.acoes import propor_limite
from finbot.ai.cadeia import CadeiaLLM
from finbot.api import criar_api
from finbot.db.models import Auditoria, Categoria
from finbot.db.session import criar_engine, init_db, sessionmaker_para
from tests.ai.test_conversa import Roteiro, chamada, texto
from tests.conftest import URL_TESTE

# Montado em tempo de execução: um literal longo e variado parece chave para o gitleaks.
TOKEN = "t" * 40
HOJE = date(2026, 11, 22)


@pytest.fixture
def engine(engine, tmp_path):
    # O TestClient roda a API em outra thread: SQLite em memória seria um banco vazio lá.
    if URL_TESTE:
        return engine
    arquivo = criar_engine(f"sqlite:///{(tmp_path / 'api.db').as_posix()}")
    init_db(arquivo)
    return arquivo


@pytest.fixture
def fabrica(engine, base, sessao):
    sessao.commit()
    return sessionmaker_para(engine)


def _cliente(fabrica, cadeia=None) -> TestClient:
    api = criar_api(fabrica, TOKEN, cadeia=cadeia, hoje=lambda: HOJE)
    return TestClient(api, headers={"Authorization": f"Bearer {TOKEN}"})


@pytest.mark.parametrize("token", ["", "curto-demais", "x" * 31])
def test_sem_token_forte_nao_sobe(fabrica, token):
    with pytest.raises(ValueError, match="API_TOKEN"):
        criar_api(fabrica, token, cadeia=None)


@pytest.mark.parametrize(
    "cabecalho", [{}, {"Authorization": "Bearer errado"}, {"Authorization": TOKEN}]
)
def test_token_errado_ou_ausente_e_recusado(fabrica, cabecalho):
    api = criar_api(fabrica, TOKEN, cadeia=None, hoje=lambda: HOJE)
    r = TestClient(api).get("/previsao", headers=cabecalho)
    assert r.status_code == 401


def test_saude_nao_pede_token(fabrica):
    api = criar_api(fabrica, TOKEN, cadeia=None)
    assert TestClient(api).get("/saude").json() == {"ok": True}


def test_resumo_e_previsao(fabrica):
    c = _cliente(fabrica)
    r = c.get("/resumo/mes")
    assert r.status_code == 200 and r.json()["total"]["total"] == 71290
    assert c.get("/resumo/ano").status_code == 422
    assert c.get("/previsao").json()["periodo"]["id"] == "mes:2026-11"


def test_pergunta_sem_ia_configurada(fabrica):
    r = _cliente(fabrica).post("/perguntas", json={"texto": "quanto gastei?"})
    assert r.status_code == 503


def test_pergunta_com_ia(fabrica):
    p = Roteiro(
        chamada("escolher_rota", rota="gastos"),
        chamada("gasto_total", periodo_id="mes_atual", categoria="Mercado"),
        texto("Você gastou R$ 640,00 com Mercado."),
    )
    r = _cliente(fabrica, CadeiaLLM([p])).post("/perguntas", json={"texto": "e o mercado?"})
    assert r.json() == {"texto": "Você gastou R$ 640,00 com Mercado.", "acoes": []}


def test_pergunta_longa_demais(fabrica):
    r = _cliente(fabrica).post("/perguntas", json={"texto": "x" * 501})
    assert r.status_code == 422


def test_fila_de_aprovacao_pela_api(fabrica):
    with fabrica() as s:
        acao_id = propor_limite(s, "Mercado", 90000, origem="ia").id
    c = _cliente(fabrica)
    pendentes = c.get("/acoes").json()
    assert [a["id"] for a in pendentes] == [acao_id]
    assert pendentes[0]["descricao"].startswith("definir o limite mensal de Mercado")
    r = c.post(f"/acoes/{acao_id}/aprovar")
    assert r.json() == {"resultado": "Feito: limite mensal de Mercado agora é R$ 900,00."}
    assert c.get("/acoes").json() == []
    with fabrica() as s:
        assert s.scalar(select(Categoria.limite_mensal).where(Categoria.nome == "Mercado")) == 90000
        quem = s.scalars(select(Auditoria.quem).order_by(Auditoria.id)).all()
    assert quem == ["ia", "api"]
    auditoria = c.get("/auditoria").json()
    assert [a["acao"] for a in auditoria] == ["aprovada", "proposta"]  # mais recente primeiro


def test_recusar_pela_api(fabrica):
    with fabrica() as s:
        acao_id = propor_limite(s, "Mercado", 90000, origem="ia").id
    r = _cliente(fabrica).post(f"/acoes/{acao_id}/recusar")
    assert r.json() == {"resultado": "Ok, não fiz nada."}


def test_acao_inexistente_da_404(fabrica):
    assert _cliente(fabrica).post("/acoes/999/aprovar").status_code == 404
