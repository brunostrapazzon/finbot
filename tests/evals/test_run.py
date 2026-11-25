from datetime import date

import pytest
from sqlalchemy import func, select

from evals.run import Caso, carregar_casos, comparar, metricas, rodar, tabela_markdown
from finbot.ai.provider import ChamadaFerramenta, ErroProvedor, RespostaLLM
from finbot.db.models import Categoria, Transacao
from finbot.seed import popular

HOJE = date(2026, 11, 25)


def C(nome, **args):
    return ChamadaFerramenta("x", nome, args)


def test_comparar_igual():
    esp = {
        "ferramenta": "gasto_total",
        "argumentos": {"periodo_id": "mes_atual", "categoria": "Mercado"},
    }
    assert comparar(esp, C("gasto_total", periodo_id="mes_atual", categoria="mercado"), HOJE) == (
        True,
        True,
    )


def test_comparar_periodo_equivalente():
    esp = {"ferramenta": "gasto_total", "argumentos": {"periodo_id": "mes_atual"}}
    assert comparar(esp, C("gasto_total", periodo_id="mes:2026-11"), HOJE) == (True, True)


def test_comparar_argumento_a_mais_erra_argumentos():
    esp = {"ferramenta": "gasto_total", "argumentos": {"periodo_id": "mes_atual"}}
    assert comparar(esp, C("gasto_total", periodo_id="mes_atual", categoria="Lazer"), HOJE) == (
        True,
        False,
    )


def test_comparar_n_e_opcional():
    esp = {"ferramenta": "maiores_gastos", "argumentos": {"periodo_id": "mes_atual"}}
    assert comparar(esp, C("maiores_gastos", periodo_id="mes_atual", n=5), HOJE) == (True, True)


def test_comparar_ferramenta_errada():
    esp = {"ferramenta": "gasto_total", "argumentos": {"periodo_id": "mes_atual"}}
    assert comparar(esp, C("status_limites", periodo_id="mes_atual"), HOJE) == (False, False)


def test_comparar_nenhuma_chamada_contra_fora_do_escopo():
    esp = {"ferramenta": "fora_do_escopo", "argumentos": {}}
    assert comparar(esp, None, HOJE) == (False, False)
    assert comparar(esp, C("fora_do_escopo", motivo="conselho"), HOJE) == (True, True)


def test_casos_yaml_tem_30_e_recusas_e_ambiguos():
    casos = carregar_casos()
    assert len(casos) >= 30
    ferr = [c.esperado["ferramenta"] for c in casos]
    assert ferr.count("fora_do_escopo") >= 4 and ferr.count("pedir_esclarecimento") >= 3
    assert len({c.id for c in casos}) == len(casos)


def test_seed_e_deterministico_e_ficticio(sessao):
    popular(sessao, HOJE)
    n = sessao.scalar(select(func.count()).select_from(Transacao))
    total = sessao.scalar(select(func.sum(Transacao.valor)))
    assert n > 150
    assert {"Mercado", "Delivery", "Transporte"} <= set(sessao.scalars(select(Categoria.nome)))
    tipos = set(sessao.scalars(select(Transacao.tipo)))
    assert tipos == {"gasto", "receita", "pagamento_fatura", "transferencia_interna"}
    assert sessao.scalar(select(func.count()).where(Transacao.parcela.is_not(None))) > 0
    from finbot.db.session import criar_engine, init_db, sessionmaker_para

    eng = criar_engine("sqlite:///:memory:")
    init_db(eng)
    with sessionmaker_para(eng)() as s2:
        popular(s2, HOJE)
        assert s2.scalar(select(func.sum(Transacao.valor))) == total


class Fake:
    nome = "fake"

    def __init__(self, acertar=True, erro=None):
        self.acertar, self.erro = acertar, erro

    async def gerar(self, sistema, mensagens, ferramentas=None):
        if self.erro:
            raise ErroProvedor("fake", self.erro)
        c = C("gasto_total", periodo_id="mes_atual") if self.acertar else None
        return RespostaLLM(None, [c] if c else [], "fake", 10, [])


CASOS = [
    Caso(
        "a",
        "quanto gastei?",
        HOJE,
        {"ferramenta": "gasto_total", "argumentos": {"periodo_id": "mes_atual"}},
    ),
    Caso("b", "devo investir?", HOJE, {"ferramenta": "fora_do_escopo", "argumentos": {}}),
]


async def test_rodar_e_metricas(sessao):
    popular(sessao, HOJE)
    res = await rodar(CASOS, Fake(), sessao)
    m = metricas(res, CASOS)
    assert m["acerto_ferramenta"] == 0.5
    assert m["acerto_argumentos"] == 0.5
    assert m["recusas_corretas"] == 0.0
    assert m["taxa_erro"] == 0.0 and m["latencia_media_ms"] >= 0
    md = tabela_markdown("fake", "m", m, res, CASOS)
    for chave in (
        "Ferramenta certa",
        "Argumentos certos",
        "Recusas corretas",
        "Latência média",
        "p95",
        "Erros / 429",
    ):
        assert chave in md


async def test_erro_429_conta_na_taxa(sessao):
    popular(sessao, HOJE)
    m = metricas(await rodar(CASOS, Fake(erro="cota"), sessao), CASOS)
    assert m["taxa_erro"] == 1.0 and m["taxa_429"] == 1.0 and m["acerto_ferramenta"] == 0.0


async def test_main_sai_com_1_abaixo_do_limite(tmp_path, monkeypatch):
    import evals.run as er

    monkeypatch.setattr(er, "carregar_casos", lambda: CASOS)
    monkeypatch.setattr(er, "provedor_de", lambda nome, modelo, timeout: Fake(acertar=False))
    codigo = await er.principal(
        ["--provider", "groq", "--min-acerto", "0.8", "--saida", str(tmp_path)]
    )
    assert codigo == 1
    assert len(list(tmp_path.glob("*-groq.md"))) == 1


@pytest.mark.parametrize("acertar,esperado", [(True, 0)])
async def test_main_sai_com_0_acima_do_limite(tmp_path, monkeypatch, acertar, esperado):
    import evals.run as er

    monkeypatch.setattr(er, "carregar_casos", lambda: CASOS[:1])
    monkeypatch.setattr(er, "provedor_de", lambda nome, modelo, timeout: Fake(acertar=acertar))
    assert await er.principal(["--provider", "groq", "--saida", str(tmp_path)]) == esperado


async def test_main_repassa_timeout_ao_provedor(tmp_path, monkeypatch):
    import evals.run as er

    recebido = {}

    def falso(nome, modelo, timeout):
        recebido["timeout"] = timeout
        return Fake()

    monkeypatch.setattr(er, "carregar_casos", lambda: CASOS[:1])
    monkeypatch.setattr(er, "provedor_de", falso)
    await er.principal(["--provider", "ollama", "--timeout", "180", "--saida", str(tmp_path)])
    assert recebido["timeout"] == 180.0


def test_provedores_aceitam_timeout():
    from finbot.ai.claude import ProvedorClaude
    from finbot.ai.openai_compat import ProvedorOpenAICompat

    assert ProvedorClaude("k", "m", timeout=99)._cliente.timeout == 99
    assert ProvedorOpenAICompat("o", "http://x/v1", "k", "m", timeout=99)._cliente.timeout == 99
