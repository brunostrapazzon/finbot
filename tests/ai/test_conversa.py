import json

from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.conversa import TEXTO_FORA_ESCOPO, responder
from finbot.ai.provider import ChamadaFerramenta, ErroProvedor, RespostaLLM
from finbot.bot.comandos import TEXTO_AJUDA
from tests.base_dados import HOJE


class Roteiro:
    """Provedor falso que devolve respostas na ordem e grava o que recebeu."""

    nome = "fake"

    def __init__(self, *respostas):
        self.respostas = list(respostas)
        self.recebido: list[tuple[str, list]] = []

    async def gerar(self, sistema, mensagens, ferramentas=None):
        self.recebido.append((sistema, json.loads(json.dumps(mensagens, default=str))))
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def chamada(nome, **args):
    c = ChamadaFerramenta(f"id-{nome}", nome, args)
    return RespostaLLM(
        None, [c], "fake", 1, [{"type": "tool_use", "id": c.id, "name": nome, "input": args}]
    )


def texto(t):
    return RespostaLLM(t, [], "fake", 1, [{"type": "text", "text": t}])


async def test_pergunta_chama_ferramenta_e_responde_com_numero_do_motor(sessao, base):
    p = Roteiro(
        chamada("gasto_total", periodo_id="mes_atual", categoria="Mercado"),
        texto("Em novembro você gastou R$ 640,00 com Mercado."),
    )
    r = await responder(sessao, CadeiaLLM([p]), "quanto gastei com mercado?", HOJE)
    assert r == "Em novembro você gastou R$ 640,00 com Mercado."
    resultado = p.recebido[1][1][-1]["content"][0]
    assert resultado["type"] == "tool_result"
    # A IA recebe o valor já em reais: converter centavos seria fazer conta.
    dados = json.loads(resultado["content"])
    assert dados["total"] == "R$ 640,00" and isinstance(dados["qtd"], int)


async def test_sistema_tem_data_de_hoje(sessao, base):
    p = Roteiro(texto("ok"))
    await responder(sessao, CadeiaLLM([p]), "oi", HOJE)
    assert "2026-11-22" in p.recebido[0][0]


async def test_pedido_de_conselho_usa_fora_do_escopo_e_nao_chama_consulta(sessao, base):
    p = Roteiro(chamada("fora_do_escopo", motivo="conselho"))
    r = await responder(sessao, CadeiaLLM([p]), "devo investir em ações?", HOJE)
    assert r == TEXTO_FORA_ESCOPO
    assert len(p.recebido) == 1


async def test_pedir_esclarecimento_devolve_a_pergunta(sessao, base):
    p = Roteiro(chamada("pedir_esclarecimento", pergunta="Anterior a qual período?"))
    assert await responder(sessao, CadeiaLLM([p]), "e no anterior?", HOJE) == (
        "Anterior a qual período?"
    )


async def test_categoria_inexistente_volta_para_o_modelo_com_existentes(sessao, base):
    p = Roteiro(
        chamada("gasto_total", periodo_id="mes_atual", categoria="Lazer"),
        texto("Não existe Lazer. Suas categorias: Delivery, Mercado, Transporte."),
    )
    r = await responder(sessao, CadeiaLLM([p]), "quanto gastei com lazer?", HOJE)
    assert "Delivery" in r
    assert "categoria_inexistente" in p.recebido[1][1][-1]["content"][0]["content"]


async def test_limite_de_3_rodadas(sessao, base):
    p = Roteiro(*[chamada("gasto_total", periodo_id="mes_atual") for _ in range(5)])
    assert await responder(sessao, CadeiaLLM([p]), "x", HOJE) == TEXTO_AJUDA
    assert len(p.recebido) == 3


async def test_numero_inventado_na_resposta_e_descartado(sessao, base):
    p = Roteiro(chamada("gasto_total", periodo_id="mes_atual"), texto("Você gastou R$ 999,99."))
    r = await responder(sessao, CadeiaLLM([p]), "quanto gastei?", HOJE)
    assert "999" not in r and "Não consegui" in r


async def test_numero_sem_centavos_que_bate_e_aceito(sessao, base):
    p = Roteiro(
        chamada("gasto_total", periodo_id="mes_atual", categoria="Mercado"),
        texto("Foram R$ 640 com mercado."),
    )
    assert await responder(sessao, CadeiaLLM([p]), "mercado?", HOJE) == "Foram R$ 640 com mercado."


async def test_mensagem_para_llm_nao_tem_descricoes_brutas(sessao, base):
    from finbot.db.models import Transacao

    t = sessao.query(Transacao).filter_by(estabelecimento="PADARIA").one()
    t.descricao = "COMPRA PADARIA CPF 123.456.789-00"
    sessao.commit()
    p = Roteiro(chamada("maiores_gastos", periodo_id="mes_atual", n=10), texto("ok"))
    await responder(sessao, CadeiaLLM([p]), "maiores gastos?", HOJE)
    assert "123.456" not in json.dumps(p.recebido)


async def test_sem_provedor_responde_ajuda(sessao, base):
    p = Roteiro(ErroProvedor("fake", "cota"))
    assert await responder(sessao, CadeiaLLM([p]), "x", HOJE) == TEXTO_AJUDA


async def test_resposta_sem_texto_nem_chamada_responde_ajuda(sessao, base):
    p = Roteiro(RespostaLLM(None, [], "fake", 1, []))
    assert await responder(sessao, CadeiaLLM([p]), "x", HOJE) == TEXTO_AJUDA


async def test_resposta_com_conselho_e_trocada(sessao, base):
    p = Roteiro(
        chamada("gasto_total", periodo_id="mes_atual"),
        texto("Você gastou R$ 712,90. Recomendo cortar o delivery."),
    )
    assert await responder(sessao, CadeiaLLM([p]), "quanto gastei?", HOJE) == TEXTO_FORA_ESCOPO
