from finbot.ai.ferramentas import executar, ferramentas_para
from finbot.ai.provider import ChamadaFerramenta
from tests.base_dados import HOJE


def _f(sessao):
    return {f.nome: f for f in ferramentas_para(sessao)}


def test_lista_tem_consultas_e_as_duas_de_controle(sessao, base):
    nomes = set(_f(sessao))
    assert {
        "gasto_total",
        "gasto_por_categoria",
        "comparar_periodos",
        "status_limites",
        "status_metas",
        "maiores_gastos",
        "entradas_saidas",
        "pedir_esclarecimento",
        "fora_do_escopo",
    } == nomes


def test_categoria_e_enum_das_categorias_do_usuario(sessao, base):
    props = _f(sessao)["gasto_total"].parametros["properties"]
    assert props["categoria"]["enum"] == ["Delivery", "Mercado", "Transporte"]
    assert "mes_atual" in props["periodo_id"]["pattern"]


def test_sem_categorias_nao_tem_enum(sessao):
    props = _f(sessao)["gasto_total"].parametros["properties"]
    assert "enum" not in props["categoria"]


def test_executar_devolve_resultado_do_motor(sessao, base):
    r = executar(
        sessao,
        ChamadaFerramenta("1", "gasto_total", {"periodo_id": "mes_atual", "categoria": "Mercado"}),
        HOJE,
    )
    assert r["total"] == 64000


def test_categoria_inexistente_vira_erro_com_existentes(sessao, base):
    r = executar(
        sessao,
        ChamadaFerramenta("1", "gasto_total", {"periodo_id": "mes_atual", "categoria": "Lazer"}),
        HOJE,
    )
    assert r == {
        "erro": "categoria_inexistente",
        "existentes": ["Delivery", "Mercado", "Transporte"],
    }


def test_periodo_invalido_vira_erro(sessao, base):
    r = executar(sessao, ChamadaFerramenta("1", "gasto_total", {"periodo_id": "2026"}), HOJE)
    assert r["erro"] == "periodo_invalido"


def test_argumento_desconhecido_e_ignorado_e_faltando_vira_erro(sessao, base):
    r = executar(
        sessao,
        ChamadaFerramenta("1", "gasto_total", {"periodo_id": "mes_atual", "sql": "drop"}),
        HOJE,
    )
    assert r["total"] == 71290
    assert executar(sessao, ChamadaFerramenta("1", "gasto_total", {}), HOJE)["erro"] == (
        "argumentos_invalidos"
    )


def test_ferramenta_desconhecida(sessao, base):
    r = executar(sessao, ChamadaFerramenta("1", "apagar_tudo", {}), HOJE)
    assert r["erro"] == "ferramenta_desconhecida"


def test_argumento_de_tipo_errado_nao_quebra(sessao, base):
    for args in (
        {"periodo_id": "mes_atual", "categoria": ["Mercado"]},
        {"periodo_id": "mes_atual", "estabelecimento": 3},
        {"periodo_id": 202611},
    ):
        r = executar(sessao, ChamadaFerramenta("1", "gasto_total", args), HOJE)
        assert r["erro"] == "argumentos_invalidos"
    r = executar(
        sessao,
        ChamadaFerramenta("1", "maiores_gastos", {"periodo_id": "mes_atual", "n": "cinco"}),
        HOJE,
    )
    assert r["erro"] == "argumentos_invalidos"
