import pytest

from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.provider import ChamadaFerramenta, ErroProvedor, RespostaLLM
from finbot.ai.roteador import nao_e_lancamento, rotear, rotear_hibrido, rotear_por_regras


class Classificador:
    """Provedor falso: escolhe a rota dada e conta quantas vezes foi chamado."""

    nome = "fake"

    def __init__(self, rota: str | Exception):
        self.rota = rota
        self.chamadas = 0

    async def gerar(self, sistema, mensagens, ferramentas=None):
        self.chamadas += 1
        if isinstance(self.rota, Exception):
            raise self.rota
        c = ChamadaFerramenta("r1", "escolher_rota", {"rota": self.rota})
        return RespostaLLM(None, [c], self.nome, 1, [])


@pytest.mark.parametrize(
    ("texto", "rota"),
    [
        ("devo investir em ações?", "conselho"),
        ("coloca o limite de mercado em 900", "planejamento"),
        ("como funciona o rotativo?", "duvidas"),
        ("quanto gastei com uber?", None),
    ],
)
def test_regras(texto, rota):
    assert rotear_por_regras(texto) == rota


def test_sem_regra_o_padrao_e_gastos():
    assert rotear("e com farmácia?") == "gastos"


async def test_regra_decide_sem_chamar_a_ia():
    p = Classificador("gastos")
    assert await rotear_hibrido(CadeiaLLM([p]), "devo investir?") == "conselho"
    assert p.chamadas == 0


async def test_sem_regra_a_ia_decide():
    p = Classificador("duvidas")
    assert await rotear_hibrido(CadeiaLLM([p]), "pra que serve o cartão virtual?") == "duvidas"
    assert p.chamadas == 1


@pytest.mark.parametrize(
    "provedores",
    [[], [Classificador("apagar_tudo")], [Classificador(ErroProvedor("fake", "timeout"))]],
    ids=["sem_ia", "rota_invalida", "ia_falhou"],
)
async def test_falha_da_ia_cai_em_gastos(provedores):
    assert await rotear_hibrido(CadeiaLLM(provedores), "pra que serve isso?") == "gastos"


@pytest.mark.parametrize(
    "texto",
    [
        "quanto gastei com troca de óleo?",
        "gastei muito com ajuste de roupa",
        "qual a muda mais cara?",
    ],
)
def test_verbo_de_mudanca_no_meio_da_frase_nao_vira_planejamento(texto):
    assert rotear_por_regras(texto) is None


@pytest.mark.parametrize(
    ("texto", "desvia"),
    [
        ("coloca o limite de mercado em 900", True),
        ("devo investir 1000?", True),
        ("troca de óleo 150", False),  # gasto, não pedido de mudança
        ("ajuste da calça 40", False),
        ("uber 18,90", False),
    ],
)
def test_so_desvia_do_lancamento_o_que_claramente_nao_e_gasto(texto, desvia):
    assert nao_e_lancamento(texto) is desvia
