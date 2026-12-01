"""Rotas da conversa: conselho e dúvida têm resposta fixa; planejamento só propõe ações."""

from sqlalchemy import select

from finbot.acoes import pendentes
from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.conversa import TEXTO_DUVIDAS, TEXTO_FORA_ESCOPO, conversar
from finbot.ai.ferramentas import PROPOSTAS, ferramentas_para
from finbot.ai.provider import ChamadaFerramenta, RespostaLLM
from finbot.db.models import Categoria
from tests.ai.test_conversa import Roteiro, chamada, texto
from tests.base_dados import HOJE


def _limite(sessao, nome):
    return sessao.scalar(select(Categoria.limite_mensal).where(Categoria.nome == nome))


async def test_conselho_recusa_sem_chamar_a_ia(sessao, base):
    p = Roteiro()
    r = await conversar(sessao, CadeiaLLM([p]), "devo investir em ações?", HOJE)
    assert r.texto == TEXTO_FORA_ESCOPO and p.recebido == []


async def test_duvida_tem_resposta_fixa_por_enquanto(sessao, base):
    p = Roteiro()
    r = await conversar(sessao, CadeiaLLM([p]), "como funciona o rotativo?", HOJE)
    assert r.texto == TEXTO_DUVIDAS and p.recebido == []


async def test_pedido_de_limite_vira_proposta_e_nada_muda(sessao, base):
    p = Roteiro(chamada("propor_limite", categoria="Mercado", valor_reais=900))
    r = await conversar(sessao, CadeiaLLM([p]), "coloca o limite de mercado em 900", HOJE)
    assert r.texto == (
        "Preparei: definir o limite mensal de Mercado em R$ 900,00 (hoje: R$ 800,00). "
        "Só faço depois que você confirmar."
    )
    assert r.acoes == [a.id for a in pendentes(sessao)]
    assert _limite(sessao, "Mercado") == 80000


def test_cada_rota_so_recebe_as_suas_ferramentas(sessao, base):
    planejamento = {f.nome for f in ferramentas_para(sessao, "planejamento")}
    gastos = {f.nome for f in ferramentas_para(sessao, "gastos")}
    assert planejamento == PROPOSTAS | {"pedir_esclarecimento", "fora_do_escopo"}
    assert not gastos & PROPOSTAS


async def test_erro_da_proposta_volta_para_a_ia_corrigir(sessao, base):
    p = Roteiro(
        chamada("propor_limite", categoria="Investimentos", valor_reais=900),
        chamada("pedir_esclarecimento", pergunta="Qual categoria?"),
    )
    r = await conversar(sessao, CadeiaLLM([p]), "define limite de 900 em investimentos", HOJE)
    assert r.texto == "Qual categoria?" and r.acoes == []
    devolvido = p.recebido[1][1][-1]["content"][0]["content"]
    assert "não existe" in devolvido
    assert pendentes(sessao) == []


async def test_valor_que_nao_e_numero_e_recusado(sessao, base):
    p = Roteiro(
        chamada("propor_limite", categoria="Mercado", valor_reais="novecentos"),
        texto("Não entendi o valor."),
    )
    r = await conversar(sessao, CadeiaLLM([p]), "muda o limite de mercado", HOJE)
    assert r.acoes == [] and pendentes(sessao) == []


async def test_na_rota_de_gastos_proposta_nao_existe(sessao, base):
    p = Roteiro(
        chamada("propor_limite", categoria="Mercado", valor_reais=1),
        texto("ok"),
    )
    r = await conversar(sessao, CadeiaLLM([p]), "qualquer coisa", HOJE, rota="gastos")
    assert r.acoes == [] and pendentes(sessao) == []
    assert "ferramenta_desconhecida" in p.recebido[1][1][-1]["content"][0]["content"]


async def test_valor_infinito_ou_nan_e_recusado_sem_quebrar(sessao, base):
    for valor in (float("inf"), float("nan")):
        p = Roteiro(
            chamada("propor_limite", categoria="Mercado", valor_reais=valor),
            texto("Não entendi o valor."),
        )
        r = await conversar(sessao, CadeiaLLM([p]), "muda o limite de mercado", HOJE)
        assert r.acoes == []
    assert pendentes(sessao) == []


async def test_proposta_com_erro_e_avisada_junto_com_a_que_deu_certo(sessao, base):
    p = Roteiro(
        RespostaLLM(
            None,
            [
                ChamadaFerramenta(
                    "a", "propor_limite", {"categoria": "Mercado", "valor_reais": 900}
                ),
                ChamadaFerramenta(
                    "b", "propor_limite", {"categoria": "Investimentos", "valor_reais": 500}
                ),
            ],
            "fake",
            1,
            [],
        )
    )
    r = await conversar(sessao, CadeiaLLM([p]), "muda o limite de mercado e investimentos", HOJE)
    assert len(r.acoes) == 1
    assert "Não preparei" in r.texto and "Investimentos não existe" in r.texto
