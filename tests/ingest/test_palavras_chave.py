import pytest

from finbot.ingest.palavras_chave import sugerir_categoria


@pytest.mark.parametrize(
    ("descricao", "categoria"),
    [
        ("MERCADO PAGO *LOJA X", "Outros"),
        ("MERCADOPAGO*LOJA", "Outros"),
        ("SHOWROOM DE MOVEIS", "Casa"),
        ("SHOW DA BANDA", "Lazer"),
        ("AMAZON MUSIC", "Assinaturas"),
        ("AMAZON MARKETPLACE", "Outros"),
        ("UBER *EATS", "Delivery"),
        ("UBER *TRIP", "Transporte"),
        ("Farmácia Central", "Saúde"),
    ],
)
def test_sugestoes(descricao, categoria):
    assert sugerir_categoria(descricao) == categoria


def test_sem_pista_nao_sugere():
    assert sugerir_categoria("LOJA SEM PISTA NENHUMA") is None
