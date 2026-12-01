from evals.prompts import diferencas, registradas
from finbot.ai.prompts import linha_de_versoes, versao, versoes


def test_versao_muda_com_o_texto():
    assert versao("a") != versao("a ") and len(versao("a")) == 8


def test_prompts_batem_com_o_registro():
    """Mudou um prompt? Rode os evals de novo e depois: python -m evals.prompts --atualizar"""
    assert diferencas(versoes(), registradas()) == []


def test_linha_de_versoes_cita_todos():
    linha = linha_de_versoes()
    assert all(nome in linha for nome in versoes())
