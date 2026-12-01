import pytest

from finbot.db.session import get_config
from finbot.engine import consultas as c
from tests.base_dados import HOJE


def test_total_exclui_fatura_transferencia_e_suspeita(sessao, base):
    r = c.gasto_total(sessao, "mes_atual", HOJE)
    assert r["total"] == 71290
    assert r["qtd"] == 6
    assert r["periodo"] == {"id": "mes:2026-11", "inicio": "2026-11-01", "ate": "2026-11-30"}


def test_estorno_abate_categoria(sessao, base):
    assert c.gasto_total(sessao, "mes_atual", HOJE, categoria="delivery")["total"] == 4500


def test_filtro_por_estabelecimento(sessao, base):
    assert c.gasto_total(sessao, "mes_atual", HOJE, estabelecimento="uber")["total"] == 1890


def test_por_categoria_ordenado_e_sem_categoria_separado(sessao, base):
    r = c.gasto_por_categoria(sessao, "mes_atual", HOJE)
    assert r["categorias"] == [
        {"categoria": "Mercado", "total": 64000},
        {"categoria": "Delivery", "total": 4500},
        {"categoria": "Transporte", "total": 1890},
    ]
    assert r["sem_categoria"] == 900


def test_comparar_com_mes_anterior(sessao, base):
    r = c.comparar_periodos(sessao, "mes_atual", HOJE)
    assert (r["atual"], r["anterior"]) == (71290, 60000)
    assert r["variacao_pct"] == 18.8
    por = {x["categoria"]: x for x in r["por_categoria"]}
    assert por["Delivery"]["variacao_pct"] == -55.0
    assert por["Transporte"]["anterior"] == 0 and por["Transporte"]["variacao_pct"] is None


def test_variacao_com_anterior_zero_e_none(sessao, base):
    r = c.comparar_periodos(sessao, "mes:2026-10", HOJE)
    assert r["anterior"] == 0 and r["variacao_pct"] is None


def test_limite_pct_e_dias_restantes(sessao, base):
    r = c.status_limites(sessao, "mes_atual", HOJE)
    assert r == [
        {"categoria": "Mercado", "gasto": 64000, "limite": 80000, "pct": 80, "dias_restantes": 9},
        {"categoria": "Delivery", "gasto": 4500, "limite": 20000, "pct": 22, "dias_restantes": 9},
    ]


def test_limites_de_periodo_semanal_usam_o_mes_do_ciclo(sessao, base):
    r = c.status_limites(sessao, "semana_atual", HOJE)
    assert r[0]["gasto"] == 64000


def test_metas(sessao, base):
    r = {m["descricao"]: m for m in c.status_metas(sessao, "mes_atual", HOJE)}
    assert r["guardar R$ 500"] == {
        "descricao": "guardar R$ 500",
        "tipo": "economia",
        "valor": 50000,
        "atual": 500000 - 71290,
        "faltam": 0,
        "atingida": True,
    }
    assert r["delivery até R$ 30"]["atual"] == 4500
    assert r["delivery até R$ 30"]["atingida"] is False


def test_maiores_gastos(sessao, base):
    r = c.maiores_gastos(sessao, "mes_atual", HOJE, n=2)
    assert r == [
        {
            "data": "2026-11-03",
            "estabelecimento": "MERCADO BOM",
            "valor": 40000,
            "categoria": "Mercado",
            "pessoa": False,
        },
        {
            "data": "2026-11-15",
            "estabelecimento": "MERCADO BOM",
            "valor": 24000,
            "categoria": "Mercado",
            "pessoa": False,
        },
    ]


def test_entradas_saidas(sessao, base):
    assert c.entradas_saidas(sessao, "mes_atual", HOJE) == {
        "entradas": 500000,
        "saidas": 71290,
        "saldo": 428710,
    }


def test_categoria_inexistente_lista_as_existentes(sessao, base):
    with pytest.raises(c.CategoriaInexistente) as e:
        c.gasto_total(sessao, "mes_atual", HOJE, categoria="Lazer")
    assert e.value.existentes == ["Delivery", "Mercado", "Transporte"]


def test_mesma_consulta_com_ciclo_diferente(sessao, base):
    cfg = get_config(sessao)
    cfg.ciclo_tipo, cfg.ciclo_dia = "dia_fixo", 5
    sessao.commit()
    r = c.gasto_total(sessao, "mes_atual", HOJE)  # 05/11 a 04/12
    assert r["periodo"]["inicio"] == "2026-11-05"
    assert r["total"] == 71290 - 40000
