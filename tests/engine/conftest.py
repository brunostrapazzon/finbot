from datetime import date

import pytest

from finbot.db.models import Categoria, Meta, Transacao

HOJE = date(2026, 11, 22)


def _tx(sessao, dia, valor, tipo, cat=None, estab="X", fonte="ofx", mes=11, **kw):
    t = Transacao(
        fonte=fonte,
        id_externo=f"{fonte}-{mes}-{dia}-{valor}-{estab}",
        data=date(2026, mes, dia),
        valor=valor,
        descricao=estab,
        estabelecimento=estab,
        categoria_id=cat.id if cat else None,
        tipo=tipo,
        conta="corrente",
        **kw,
    )
    sessao.add(t)
    sessao.flush()
    return t


@pytest.fixture
def base(sessao):
    """Novembro/2026, ciclo calendário. Gasto líquido: Mercado 640, Delivery 45,
    Transporte 18,90, sem categoria 9. Total 712,90."""
    mercado = Categoria(nome="Mercado", limite_mensal=80000)
    delivery = Categoria(nome="Delivery", limite_mensal=20000)
    transporte = Categoria(nome="Transporte")
    sessao.add_all([mercado, delivery, transporte])
    sessao.flush()

    _tx(sessao, 3, -40000, "gasto", mercado, "MERCADO BOM")
    m2 = _tx(sessao, 15, -24000, "gasto", mercado, "MERCADO BOM")
    _tx(sessao, 15, -24000, "gasto", mercado, "MERCADO BOM", fonte="pluggy", suspeita_de=m2.id)
    _tx(sessao, 5, -4500, "gasto", delivery, "IFOOD")
    _tx(sessao, 10, -3200, "gasto", delivery, "IFOOD RESTAURANTE")
    _tx(sessao, 11, 3200, "receita", delivery, "IFOOD RESTAURANTE")  # estorno
    _tx(sessao, 12, -1890, "gasto", transporte, "UBER TRIP")
    _tx(sessao, 14, -900, "gasto", None, "PADARIA")
    _tx(sessao, 10, -150000, "pagamento_fatura", None, "PAGAMENTO FATURA")
    _tx(sessao, 10, -50000, "transferencia_interna", None, "FULANO")
    _tx(sessao, 5, 500000, "receita", None, "SALARIO")
    # outubro
    _tx(sessao, 10, -50000, "gasto", mercado, "MERCADO BOM", mes=10)
    _tx(sessao, 20, -10000, "gasto", delivery, "IFOOD", mes=10)

    sessao.add_all(
        [
            Meta(descricao="guardar R$ 500", tipo="economia", valor=50000),
            Meta(
                descricao="delivery até R$ 30",
                tipo="gasto_maximo",
                valor=3000,
                categoria_id=delivery.id,
            ),
        ]
    )
    sessao.commit()
    return {"mercado": mercado, "delivery": delivery, "transporte": transporte}
