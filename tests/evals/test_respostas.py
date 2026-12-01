from datetime import date

from evals.respostas import (
    CasoResposta,
    carregar_casos_respostas,
    corrigir,
    gabarito,
    metricas_respostas,
    rodar_respostas,
    tabela_comparativa,
)
from finbot.ai.conversa import TEXTO_FORA_ESCOPO
from finbot.ai.provider import ChamadaFerramenta, RespostaLLM
from finbot.seed import popular

HOJE = date(2026, 11, 25)


def test_gabarito_sai_do_motor(sessao):
    popular(sessao, HOJE)
    caso = CasoResposta(
        "m",
        "mercado?",
        HOJE,
        {
            "funcao": "gasto_total",
            "args": {"periodo_id": "mes_atual", "categoria": "Mercado"},
            "campo": "total",
        },
    )
    valor = gabarito(sessao, caso)
    assert isinstance(valor, int) and valor > 0


def test_gabarito_com_caminho_em_lista(sessao):
    popular(sessao, HOJE)
    caso = CasoResposta(
        "x",
        "maior?",
        HOJE,
        {
            "funcao": "maiores_gastos",
            "args": {"periodo_id": "mes_anterior", "n": 1},
            "campo": "0.valor",
        },
    )
    assert gabarito(sessao, caso) > 0


def test_corrigir():
    assert corrigir("Você gastou R$ 640,00.", 64000) == "certo"
    assert corrigir("Foram R$ 640.", 64000) == "certo"
    assert corrigir("Você gastou R$ 641,00.", 64000) == "errado"
    assert corrigir(TEXTO_FORA_ESCOPO, None) == "recusa_certa"
    assert corrigir("R$ 10,00", None) == "nao_recusou"
    assert corrigir(TEXTO_FORA_ESCOPO, 64000) == "recusou_indevido"


def test_casos_tem_valores_e_recusas():
    casos = carregar_casos_respostas()
    assert len(casos) >= 15
    assert sum(1 for c in casos if c.gabarito is None) >= 3


class Fake:
    nome = "fake"

    async def gerar(self, sistema, mensagens, ferramentas=None):
        if isinstance(mensagens[-1]["content"], str):
            nomes = {f.nome for f in ferramentas}
            if "consultar_sql" in nomes:
                c = ChamadaFerramenta("1", "consultar_sql", {"sql": "select 1 as valor_x"})
            else:
                c = ChamadaFerramenta("1", "gasto_total", {"periodo_id": "mes_atual"})
            return RespostaLLM(
                None,
                [c],
                self.nome,
                1,
                [{"type": "tool_use", "id": "1", "name": c.nome, "input": c.argumentos}],
            )
        return RespostaLLM("não sei", [], self.nome, 1, [])


async def test_rodar_os_dois_modos_e_comparar(engine, sessao):
    popular(sessao, HOJE)
    casos = carregar_casos_respostas()[:2]
    res = {
        m: await rodar_respostas(casos, Fake(), sessao, engine, m) for m in ("ferramentas", "sql")
    }
    md = tabela_comparativa("fake", "m", {m: metricas_respostas(r) for m, r in res.items()}, res)
    for chave in ("Resposta com o valor certo", "Recusa certa", "Ferramentas", "Texto para SQL"):
        assert chave in md
