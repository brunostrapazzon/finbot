import re
from datetime import date

from finbot.ai.template import renderizar_template
from finbot.dinheiro import formatar
from finbot.engine.resumos import montar_resumo, valores_em_reais, valores_monetarios


def test_sem_transacoes_marca_sem_dados(sessao):
    r = montar_resumo(sessao, "diario", date(2026, 11, 22))
    assert r["sem_dados"] is True
    assert "Nada sincronizado para 21/11/2026." in renderizar_template(r)


def test_diario_tem_total_maiores_e_alerta(sessao, base):
    r = montar_resumo(sessao, "diario", date(2026, 11, 16))  # cobre 15/11
    assert r["periodo"]["id"] == "dia:2026-11-15"
    assert r["total"]["total"] == 24000
    assert r["maiores"][0]["valor"] == 24000
    assert [a["categoria"] for a in r["alertas"]] == ["Mercado"]
    assert "Mercado: R$ 640,00 de R$ 800,00 (80%) com 15 dias para acabar o mês." in r["fatos"]


def test_semanal_compara_e_lista_limites(sessao, base):
    r = montar_resumo(sessao, "semanal", date(2026, 11, 17))  # semana 09/11 a 15/11
    assert r["periodo"]["id"] == "semana:2026-11-09"
    assert r["comparacao"]["atual"] == 24000 + 3200 - 3200 + 1890 + 900
    assert {x["categoria"] for x in r["limites"]} == {"Mercado", "Delivery"}


def test_mensal_tem_entradas_saidas_metas_e_sem_categoria(sessao, base):
    r = montar_resumo(sessao, "mensal", date(2026, 12, 2))  # novembro
    assert r["periodo"]["id"] == "mes:2026-11"
    assert r["entradas_saidas"] == {"entradas": 500000, "saidas": 71290, "saldo": 428710}
    assert [x["estabelecimento"] for x in r["sem_categoria_lista"]] == ["PADARIA"]
    assert "Meta 'guardar R$ 500': atingida." in r["fatos"]
    assert "Meta 'delivery até R$ 30': passou do valor (R$ 45,00 de R$ 30,00)." in r["fatos"]
    assert "Delivery caiu 55% em relação ao mês anterior." in r["fatos"]
    assert "Mercado: R$ 640,00 de R$ 800,00 (80%)." in r["fatos"]


def test_template_so_tem_numeros_do_resumo(sessao, base):
    for tipo, hoje in [
        ("diario", date(2026, 11, 16)),
        ("semanal", date(2026, 11, 17)),
        ("mensal", date(2026, 12, 2)),
    ]:
        r = montar_resumo(sessao, tipo, hoje)
        texto = renderizar_template(r)
        permitidos = valores_monetarios(r)
        for valor in re.findall(r"-?R\$ [\d.]+,\d{2}", texto):
            assert valor.lstrip("-") in permitidos, (tipo, valor)


def test_template_escapa_html(sessao, base):
    from finbot.db.models import Transacao

    t = sessao.query(Transacao).filter_by(estabelecimento="PADARIA").one()
    t.estabelecimento = "<b>PADARIA</b>"
    sessao.commit()
    texto = renderizar_template(montar_resumo(sessao, "mensal", date(2026, 12, 2)))
    assert "&lt;b&gt;PADARIA&lt;/b&gt;" in texto


def test_valores_monetarios_formata_inteiros():
    assert valores_monetarios({"a": 123456, "b": [{"c": -3200}], "d": "x"}) >= {
        formatar(123456),
        formatar(3200),
    }


def test_lista_sem_categoria_tem_teto_para_caber_no_telegram():
    from finbot.ai.template import MAX_SEM_CATEGORIA, bloco_sem_categoria

    itens = [
        {"data": "2026-11-01", "estabelecimento": f"LOJA {i}", "valor": 100} for i in range(50)
    ]
    linhas = bloco_sem_categoria({"sem_categoria_lista": itens})
    assert len([x for x in linhas if x.startswith("•")]) == MAX_SEM_CATEGORIA
    assert linhas[-1] == f"… e mais {50 - MAX_SEM_CATEGORIA}. Veja e categorize em /categorias."


def test_valores_em_reais_formata_dinheiro_e_mantem_contagens():
    bruto = {
        "total": 437258,
        "qtd": 42,
        "itens": [{"valor": -3200, "pct": 110, "dias_restantes": 3, "atingida": True}],
        "variacao_pct": -21.0,
        "periodo": {"id": "mes:2026-11"},
    }
    assert valores_em_reais(bruto) == {
        "total": "R$ 4.372,58",
        "qtd": 42,
        "itens": [{"valor": "-R$ 32,00", "pct": 110, "dias_restantes": 3, "atingida": True}],
        "variacao_pct": -21.0,
        "periodo": {"id": "mes:2026-11"},
    }


def test_resumo_para_ia_so_tem_inteiros_que_nao_sao_dinheiro(sessao, base):
    inteiros: set[str] = set()

    def visitar(x, chave=""):
        if isinstance(x, dict):
            for k, v in x.items():
                visitar(v, k)
        elif isinstance(x, list):
            for v in x:
                visitar(v, chave)
        elif isinstance(x, int) and not isinstance(x, bool):
            inteiros.add(chave)

    visitar(valores_em_reais(montar_resumo(sessao, "mensal", date(2026, 12, 2))))
    assert inteiros <= {"qtd", "pct", "dias_restantes"}


def test_fato_fora_do_padrao_esconde_nome_de_pessoa():
    from finbot.engine.resumos import fato_fora_do_padrao

    loja = {"estabelecimento": "POSTO ESTRELA", "valor": 90000, "referencia": 14000}
    assert fato_fora_do_padrao({**loja, "pessoa": False}) == (
        "Fora do padrão: POSTO ESTRELA, R$ 900,00 (referência R$ 140,00)."
    )
    pix = {"estabelecimento": "MARIA SOUZA", "valor": 500000, "referencia": 30000}
    assert "MARIA" not in fato_fora_do_padrao({**pix, "pessoa": True})


def test_resumo_mensal_avisa_gasto_fora_do_padrao(sessao):
    from finbot.seed import popular

    popular(sessao, date(2026, 11, 25))
    r = montar_resumo(sessao, "mensal", date(2026, 11, 25), periodo_id="mes:2026-10")
    assert any(a["estabelecimento"] == "POSTO ESTRELA" for a in r["fora_do_padrao"])
    assert any(f.startswith("Fora do padrão: POSTO ESTRELA, R$ 900,00") for f in r["fatos"])
    assert "id" not in r["fora_do_padrao"][0]
