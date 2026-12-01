from evals.categorizacao import acuracia, carregar, cobertura_regras, por_regras


def test_conjunto_tem_200_rotulos_validos_e_sem_repeticao():
    categorias, conjuntos = carregar()
    assert {k: len(v) for k, v in conjuntos.items()} == {"ajuste": 100, "teste": 100}
    todos = conjuntos["ajuste"] + conjuntos["teste"]
    assert {c for _, c in todos} == set(categorias)
    assert len({d for d, _ in todos}) == 200


def test_metricas():
    casos = [("UBER *TRIP", "Transporte"), ("LOJA SEM PISTA", "Outros"), ("XPTO", "Mercado")]
    assert por_regras(casos) == ["Transporte", "Outros", "Outros"]
    assert acuracia(casos, por_regras(casos)) == 2 / 3
    assert cobertura_regras(casos) == 1 / 3
