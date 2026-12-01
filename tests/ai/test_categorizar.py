import json

from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.categorizar import LOTE, Uso, categorizar_com_ia, categorizar_hibrido
from finbot.ai.provider import ChamadaFerramenta, ErroProvedor, RespostaLLM

CATS = ["Mercado", "Transporte"]


class Classificador:
    """Provedor falso: responde com os itens dados e guarda o que recebeu."""

    nome = "fake"

    def __init__(self, *respostas):
        self.respostas = list(respostas)
        self.recebido: list[str] = []

    async def gerar(self, sistema, mensagens, ferramentas=None):
        self.recebido.append(mensagens[0]["content"])
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        c = ChamadaFerramenta("c1", "classificar", {"itens": r})
        return RespostaLLM(None, [c], self.nome, 1, [], tokens_entrada=100, tokens_saida=10)


async def test_saida_estruturada_e_validada():
    p = Classificador(
        [
            {"n": 1, "categoria": "Mercado"},
            {"n": 2, "categoria": "Investimentos"},  # fora da lista
            {"n": 9, "categoria": "Mercado"},  # número que não existe
        ]
    )
    uso = Uso()
    r = await categorizar_com_ia(CadeiaLLM([p]), ["SUPER X", "LOJA Y", "Z"], CATS, uso)
    assert r == ["Mercado", "Outros", "Outros"]
    assert (uso.chamadas, uso.tokens_entrada, uso.tokens_saida) == (1, 100, 10)


async def test_em_lotes():
    p = Classificador([], [])
    await categorizar_com_ia(CadeiaLLM([p]), ["A"] * (LOTE + 1), CATS)
    assert len(p.recebido) == 2


async def test_sem_ia_tudo_vira_outros():
    p = Classificador(ErroProvedor("fake", "timeout"))
    assert await categorizar_com_ia(CadeiaLLM([p]), ["A", "B"], CATS) == ["Outros", "Outros"]


async def test_documentos_sao_mascarados_e_texto_cortado():
    p = Classificador([])
    await categorizar_com_ia(CadeiaLLM([p]), ["LOJA CPF 123.456.789-09 " + "X" * 80], CATS)
    enviado = p.recebido[0]
    assert "123.456.789-09" not in enviado and "X" * 41 not in enviado


async def test_hibrido_so_manda_para_a_ia_o_que_a_regra_nao_resolve():
    p = Classificador([{"n": 1, "categoria": "Mercado"}])
    r = await categorizar_hibrido(CadeiaLLM([p]), ["UBER *TRIP", "LOJA DESCONHECIDA"], CATS)
    assert r == ["Transporte", "Mercado"]
    assert "UBER" not in json.dumps(p.recebido)
