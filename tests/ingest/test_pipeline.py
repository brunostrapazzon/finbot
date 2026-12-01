from datetime import date

import pytest
from sqlalchemy import select

from finbot.db.models import Categoria, RegraCategorizacao, Transacao
from finbot.ingest.classificar import normalizar_estabelecimento
from finbot.ingest.pipeline import ingerir
from finbot.sources.base import TransacaoNormalizada


def tn(desc, valor, dia=10, fonte="ofx", id_externo=None, **kw):
    return TransacaoNormalizada(
        fonte=fonte,
        id_externo=id_externo or f"{fonte}-{desc}-{dia}-{valor}",
        data=date(2026, 11, dia),
        valor=valor,
        descricao=desc,
        conta="corrente",
        **kw,
    )


def _get(sessao, tid):
    return sessao.get(Transacao, tid)


@pytest.fixture
def delivery(sessao):
    cat = Categoria(nome="Delivery")
    sessao.add(cat)
    sessao.flush()
    sessao.add(RegraCategorizacao(padrao="IFOOD", categoria_id=cat.id))
    sessao.commit()
    return cat


def test_reingestao_nao_duplica(sessao):
    lista = [tn("UBER TRIP", -1890), tn("MERCADO BOM", -15000, dia=11)]
    r1 = ingerir(sessao, lista)
    r2 = ingerir(sessao, lista)
    assert len(r1.novas) == 2
    assert r2.novas == [] and r2.repetidas == 2
    assert len(sessao.scalars(select(Transacao)).all()) == 2


def test_mesmo_id_repetido_no_mesmo_lote(sessao):
    r = ingerir(sessao, [tn("UBER", -100, id_externo="X"), tn("UBER", -100, id_externo="X")])
    assert len(r.novas) == 1 and r.repetidas == 1


def test_fatura_nao_e_gasto(sessao):
    r = ingerir(sessao, [tn("PAGAMENTO FATURA INTER", -150000)])
    t = _get(sessao, r.novas[0])
    assert t.tipo == "pagamento_fatura"
    assert r.sem_categoria == []


def test_regra_de_tipo_vence(sessao):
    sessao.add(RegraCategorizacao(padrao="FULANO DA SILVA", tipo="transferencia_interna"))
    sessao.commit()
    r = ingerir(sessao, [tn("PIX ENVIADO FULANO DA SILVA", -50000)])
    assert _get(sessao, r.novas[0]).tipo == "transferencia_interna"
    assert r.sem_categoria == []


def test_dica_de_tipo_do_adaptador(sessao):
    r = ingerir(sessao, [tn("PAG BOLETO", -1000, dica_tipo="pagamento_fatura")])
    assert _get(sessao, r.novas[0]).tipo == "pagamento_fatura"


def test_sinal_define_gasto_ou_receita(sessao):
    r = ingerir(sessao, [tn("UBER", -1890), tn("SALARIO EMPRESA", 500000)])
    assert [_get(sessao, i).tipo for i in r.novas] == ["gasto", "receita"]


def test_gasto_com_regra_recebe_categoria(sessao, delivery):
    r = ingerir(sessao, [tn("IFD*IFOOD SAO PAULO", -4500)])
    assert _get(sessao, r.novas[0]).categoria_id == delivery.id
    assert r.sem_categoria == []


def test_estorno_herda_categoria_do_estabelecimento(sessao, delivery):
    r = ingerir(sessao, [tn("ESTORNO IFOOD", 3200)])
    t = _get(sessao, r.novas[0])
    assert t.tipo == "receita" and t.categoria_id == delivery.id


def test_estorno_sem_regra_vai_para_pergunta(sessao):
    r = ingerir(sessao, [tn("ESTORNO LOJA X", 3200)])
    assert r.sem_categoria == r.novas


def test_salario_sem_categoria_nao_gera_pergunta(sessao):
    r = ingerir(sessao, [tn("SALARIO EMPRESA", 500000)])
    assert r.sem_categoria == []


def test_dica_do_pluggy_nao_vira_categoria(sessao):
    r = ingerir(sessao, [tn("PADARIA X", -900, fonte="pluggy", dica_categoria="Food")])
    t = _get(sessao, r.novas[0])
    assert t.categoria_id is None and t.dica_categoria == "Food"
    assert r.sem_categoria == r.novas


def test_manual_e_pluggy_mesma_compra_vira_suspeita(sessao):
    r1 = ingerir(sessao, [tn("ALMOCO RESTAURANTE X", -3200, fonte="manual")])
    r2 = ingerir(sessao, [tn("RESTAURANTE X", -3200, dia=11, fonte="pluggy")])
    assert r2.suspeitas == r2.novas
    assert _get(sessao, r2.novas[0]).suspeita_de == r1.novas[0]
    assert r2.sem_categoria == []


def test_valor_diferente_nao_e_suspeita(sessao):
    ingerir(sessao, [tn("RESTAURANTE X", -3200, fonte="manual")])
    r = ingerir(sessao, [tn("RESTAURANTE X", -3300, fonte="pluggy")])
    assert r.suspeitas == []


def test_mesma_fonte_nao_e_suspeita(sessao):
    ingerir(sessao, [tn("UBER", -1890, id_externo="a")])
    r = ingerir(sessao, [tn("UBER", -1890, id_externo="b")])
    assert r.suspeitas == []


def test_data_a_dois_dias_nao_e_suspeita(sessao):
    ingerir(sessao, [tn("RESTAURANTE X", -3200, dia=10, fonte="manual")])
    r = ingerir(sessao, [tn("RESTAURANTE X", -3200, dia=12, fonte="pluggy")])
    assert r.suspeitas == []


@pytest.mark.parametrize(
    "bruto,esperado",
    [
        ("COMPRA NO CREDITO MAGAZINE LUIZA 03/12", "MAGAZINE LUIZA"),
        ("IFD*IFOOD SAO PAULO", "IFOOD SAO PAULO"),
        ("Pix enviado - Fulano da Silva", "FULANO DA SILVA"),
        ("Padaria São João", "PADARIA SAO JOAO"),
        ("ESTORNO IFOOD", "IFOOD"),
        ("UBER *TRIP 12345678", "UBER TRIP"),
        ("PIX ENVIADO MARIA SOUZA CPF 123.456.789-09 AG 0001 CC 98765-4", "MARIA SOUZA"),
        ("PAG*LOJA 3 IRMAOS CNPJ 12.345.678/0001-90", "LOJA 3 IRMAOS"),
        ("PIX ENVIADO JOAO LIMA TEL (51) 99876-5432", "JOAO LIMA"),
        ("PIX ENVIADO ANA PAZ ana.paz@exemplo.com", "ANA PAZ"),
    ],
)
def test_normalizar_estabelecimento(bruto, esperado):
    assert normalizar_estabelecimento(bruto) == esperado


def test_duas_compras_iguais_viram_duas_suspeitas_distintas(sessao):
    o = ingerir(
        sessao,
        [tn("CAFE CENTRAL", -500, id_externo="o1"), tn("CAFE CENTRAL", -500, id_externo="o2")],
    )
    p = ingerir(
        sessao,
        [
            tn("CAFE CENTRAL", -500, fonte="pluggy", id_externo="p1"),
            tn("CAFE CENTRAL", -500, fonte="pluggy", id_externo="p2"),
        ],
    )
    assert [_get(sessao, i).suspeita_de for i in p.novas] == o.novas


def test_suspeita_pega_a_data_mais_proxima(sessao):
    p = ingerir(sessao, [tn("CAFE", -500, dia=d, fonte="pluggy") for d in (10, 11, 12)])
    o = ingerir(sessao, [tn("CAFE", -500, dia=d) for d in (10, 11, 12)])
    assert [_get(sessao, i).suspeita_de for i in o.novas] == p.novas


def test_mesmo_valor_mesmo_dia_outra_fonte_vira_suspeita_mesmo_com_nome_diferente(sessao):
    ingerir(sessao, [tn("PIX ENVIADO 9F3A2 JOAO FICTICIO LTDA", -12345, fonte="pluggy")])
    r = ingerir(sessao, [tn("Pagamento Joao", -12345)])
    assert r.suspeitas == r.novas


def test_nome_diferente_em_outro_dia_nao_e_suspeita(sessao):
    ingerir(sessao, [tn("LOJA A", -12345, dia=10, fonte="pluggy")])
    assert ingerir(sessao, [tn("LOJA B", -12345, dia=11)]).suspeitas == []


def test_ingestao_marca_pix_para_pessoa(sessao):
    r = ingerir(
        sessao,
        [
            tn("PIX ENVIADO MARIA SOUZA", -5000),
            tn("PIX ENVIADO PADARIA LTDA", -900),
            tn("UBER TRIP", -1890),
        ],
    )
    assert [_get(sessao, i).pessoa for i in r.novas] == [True, False, False]


def test_palavra_chave_vira_so_sugestao_e_so_com_categoria_do_usuario(sessao):
    sessao.add(Categoria(nome="transporte"))
    sessao.commit()
    res = ingerir(sessao, [tn("UBER *TRIP", -1890), tn("NETFLIX.COM", -3990)])
    uber, netflix = (_get(sessao, i) for i in res.novas)
    assert uber.dica_categoria == "transporte"  # com a grafia do usuário
    assert uber.categoria_id is None and uber.id in res.sem_categoria  # o usuário decide
    assert netflix.dica_categoria is None  # não há categoria Assinaturas


def test_dica_do_banco_vence_a_palavra_chave(sessao):
    sessao.add(Categoria(nome="Transporte"))
    sessao.commit()
    res = ingerir(sessao, [tn("UBER *TRIP", -1890, dica_categoria="Viagens")])
    assert _get(sessao, res.novas[0]).dica_categoria == "Viagens"


def test_sugestao_ignora_acento_no_nome_da_categoria(sessao):
    sessao.add(Categoria(nome="Saude"))
    sessao.commit()
    res = ingerir(sessao, [tn("DROGARIA SAO PAULO", -3000)])
    assert _get(sessao, res.novas[0]).dica_categoria == "Saude"
