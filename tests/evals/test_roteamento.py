from evals.roteamento import avaliar, carregar, precisao_cobertura


async def _fixo(texto: str) -> str:
    return "gastos"


async def test_avaliar_conta_acertos_e_erros():
    casos = [("quanto gastei?", "gastos"), ("devo investir?", "conselho")]
    r = await avaliar(casos, _fixo)
    assert (r.n, r.certos, r.acerto) == (2, 1, 0.5)
    assert r.erros == [("devo investir?", "conselho", "gastos")]


def test_precisao_e_cobertura_das_regras():
    casos = [("devo investir?", "conselho"), ("quanto gastei?", "gastos")]
    assert precisao_cobertura(casos) == (1.0, 0.5)


def test_conjuntos_tem_todas_as_rotas_e_nao_se_repetem():
    teste, casos = carregar("teste"), carregar("casos")
    for conjunto in (teste, casos):
        assert {r for _, r in conjunto} == {"gastos", "planejamento", "duvidas", "conselho"}
    assert not {t for t, _ in teste} & {t for t, _ in casos}
