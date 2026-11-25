import copy
import json
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import func, select

from finbot.db.models import Transacao
from finbot.sources.pluggy import (
    BASE_URL,
    ClientePluggy,
    ConexaoExpirada,
    converter,
    sincronizar,
)

FIX = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "pluggy_transacoes.json").read_text("utf-8")
)
HOJE = date(2026, 11, 22)
CORRENTE = FIX["accounts"]["results"][0]
CARTAO = FIX["accounts"]["results"][1]


def _tx(conta, tid):
    return next(t for t in FIX["transactions"][conta] if t["id"] == tid)


def test_data_utc_perto_da_meia_noite_vira_data_local():
    assert converter(_tx("conta-cartao", "cr-1"), CARTAO, HOJE).data == date(2026, 11, 10)


def test_compra_no_cartao_e_saida_negativa():
    assert converter(_tx("conta-cartao", "cr-1"), CARTAO, HOJE).valor == -12050


def test_conta_corrente_sinais():
    assert converter(_tx("conta-corrente", "cc-1"), CORRENTE, HOJE).valor == -4590
    assert converter(_tx("conta-corrente", "cc-2"), CORRENTE, HOJE).valor == 350000


def test_pendente_na_conta_corrente_e_ignorada():
    assert converter(_tx("conta-corrente", "cc-3"), CORRENTE, HOJE) is None


def test_pendente_do_cartao_ate_hoje_entra_e_parcela_futura_nao():
    assert converter(_tx("conta-cartao", "cr-3"), CARTAO, HOJE).valor == -4200
    assert converter(_tx("conta-cartao", "cr-4"), CARTAO, HOJE) is None


def test_parcela_preenchida():
    t = converter(_tx("conta-cartao", "cr-2"), CARTAO, HOJE)
    assert t.parcela == "3/12" and t.valor == -10000


def test_pagamento_de_fatura_no_cartao_nao_e_receita():
    assert converter(_tx("conta-cartao", "cr-5"), CARTAO, HOJE).dica_tipo == "pagamento_fatura"


def test_categoria_do_pluggy_e_so_dica_e_conta_tem_rotulo():
    t = converter(_tx("conta-corrente", "cc-1"), CORRENTE, HOJE)
    assert t.dica_categoria == "Food and drinks"
    assert (t.fonte, t.id_externo, t.conta) == ("pluggy", "cc-1", "corrente")
    assert converter(_tx("conta-cartao", "cr-1"), CARTAO, HOJE).conta == "cartao"


def _mock_api(router, fix=None, paginar=False):
    fix = fix or FIX
    router.post(f"{BASE_URL}/auth").mock(return_value=httpx.Response(200, json={"apiKey": "k"}))
    router.get(f"{BASE_URL}/items/item-ficticio").mock(
        return_value=httpx.Response(200, json=fix["item"])
    )
    router.get(f"{BASE_URL}/accounts").mock(return_value=httpx.Response(200, json=fix["accounts"]))

    def transacoes(request):
        assert request.headers["X-API-KEY"] == "k"
        conta = request.url.params["accountId"]
        txs = fix["transactions"][conta]
        if paginar and "after" not in request.url.params:
            return httpx.Response(
                200, json={"results": txs[:1], "next": f"?accountId={conta}&after=CURSOR"}
            )
        if paginar:
            return httpx.Response(200, json={"results": txs[1:], "next": None})
        return httpx.Response(200, json={"results": txs, "next": None})

    router.get(f"{BASE_URL}/v2/transactions").mock(side_effect=transacoes)


async def _sync(sessao, fix=None, paginar=False):
    with respx.mock(assert_all_called=False) as router:
        _mock_api(router, fix, paginar)
        async with httpx.AsyncClient() as http:
            cliente = ClientePluggy("id", "segredo", http)
            return await sincronizar(sessao, cliente, "item-ficticio", HOJE)


def _total(sessao):
    return sessao.scalar(select(func.count()).select_from(Transacao))


async def test_sync_traz_as_validas(sessao):
    res = await _sync(sessao)
    assert len(res.novas) == 6  # cc-1, cc-2, cr-1, cr-2, cr-3, cr-5
    fatura = sessao.scalar(select(Transacao).where(Transacao.id_externo == "cr-5"))
    assert fatura.tipo == "pagamento_fatura"


async def test_paginacao_busca_todas(sessao):
    res = await _sync(sessao, paginar=True)
    assert len(res.novas) == 6


async def test_sync_duas_vezes_nao_duplica(sessao):
    await _sync(sessao)
    res = await _sync(sessao)
    assert res.novas == [] and _total(sessao) == 6


async def test_pendente_que_muda_de_id_ao_confirmar_nao_duplica(sessao):
    await _sync(sessao)
    fix = copy.deepcopy(FIX)
    cr3 = next(t for t in fix["transactions"]["conta-cartao"] if t["id"] == "cr-3")
    cr3.update(id="cr-3-postada", status="POSTED", date="2026-11-22T03:00:00.000Z")
    res = await _sync(sessao, fix)
    assert res.novas == []
    assert _total(sessao) == 6
    t = sessao.scalar(select(Transacao).where(Transacao.valor == -4200))
    assert (t.id_externo, t.data) == ("cr-3-postada", date(2026, 11, 22))


@pytest.mark.parametrize(
    "item",
    [
        {"id": "item-ficticio", "status": "LOGIN_ERROR", "consentExpiresAt": None},
        {
            "id": "item-ficticio",
            "status": "UPDATED",
            "consentExpiresAt": "2026-01-01T00:00:00.000Z",
        },
    ],
)
async def test_item_expirado_lanca_conexao_expirada(sessao, item):
    fix = copy.deepcopy(FIX)
    fix["item"] = item
    with pytest.raises(ConexaoExpirada):
        await _sync(sessao, fix)


async def test_conta_nao_guarda_cpf_nem_numero(sessao):
    await _sync(sessao)
    contas = set(sessao.scalars(select(Transacao.conta)))
    assert contas == {"corrente", "cartao"}


def _fix_com(conta, tid, **mudancas):
    fix = copy.deepcopy(FIX)
    tx = next(t for t in fix["transactions"][conta] if t["id"] == tid)
    for k, v in mudancas.items():
        if v is None:
            tx.pop(k, None)
        else:
            tx[k] = v
    return fix


def _sem(conta, tid):
    fix = copy.deepcopy(FIX)
    fix["transactions"][conta] = [t for t in fix["transactions"][conta] if t["id"] != tid]
    return fix


def _por_id(sessao, tid):
    return sessao.scalar(select(Transacao).where(Transacao.id_externo == tid))


async def test_pendente_confirmada_com_outro_id_e_valor_diferente_nao_duplica(sessao):
    await _sync(sessao)
    fix = _fix_com("conta-cartao", "cr-3", id="cr-3-final", status="POSTED", amount=43.1)
    await _sync(sessao, fix)
    assert _total(sessao) == 6
    t = _por_id(sessao, "cr-3-final")
    assert (t.valor, t.pendente) == (-4310, False)


async def test_pendente_confirmada_com_mesmo_id_atualiza_valor(sessao):
    await _sync(sessao)
    assert _por_id(sessao, "cr-3").pendente is True
    await _sync(sessao, _fix_com("conta-cartao", "cr-3", status="POSTED", amount=43.1))
    t = _por_id(sessao, "cr-3")
    assert (t.valor, t.pendente) == (-4310, False)


async def test_pendente_cancelada_some_do_banco(sessao):
    await _sync(sessao)
    await _sync(sessao, _sem("conta-cartao", "cr-3"))
    assert _por_id(sessao, "cr-3") is None and _total(sessao) == 5


async def test_postada_que_some_da_api_fica(sessao):
    await _sync(sessao)
    await _sync(sessao, _sem("conta-corrente", "cc-1"))
    assert _por_id(sessao, "cc-1") is not None


def test_credito_no_cartao_sem_operation_type_e_pagamento_de_fatura():
    tx = dict(_tx("conta-cartao", "cr-5"))
    tx.pop("operationType")
    assert converter(tx, CARTAO, HOJE).dica_tipo == "pagamento_fatura"


def test_estorno_no_cartao_continua_receita():
    tx = {
        "id": "e",
        "description": "Estorno Loja Ficticia",
        "amount": -30,
        "type": "CREDIT",
        "date": "2026-11-12T03:00:00.000Z",
        "status": "POSTED",
        "operationType": "ESTORNO",
    }
    t = converter(tx, CARTAO, HOJE)
    assert t.dica_tipo is None and t.valor == 3000


async def test_janela_cobre_o_periodo_desde_o_ultimo_sync(sessao):
    from datetime import timedelta

    from finbot.db.session import get_config

    get_config(sessao).ultimo_sync = HOJE - timedelta(days=20)
    sessao.commit()
    with respx.mock(assert_all_called=False) as router:
        _mock_api(router)
        async with httpx.AsyncClient() as http:
            await sincronizar(sessao, ClientePluggy("id", "s", http), "item-ficticio", HOJE)
        pedidos = [c.request for c in router.calls if c.request.url.path == "/v2/transactions"]
    desde = min(date.fromisoformat(r.url.params["dateFrom"]) for r in pedidos)
    assert desde <= HOJE - timedelta(days=22)
    assert get_config(sessao).ultimo_sync == HOJE


async def test_janela_tem_teto_de_90_dias(sessao):
    from datetime import timedelta

    from finbot.db.session import get_config

    get_config(sessao).ultimo_sync = HOJE - timedelta(days=400)
    sessao.commit()
    with respx.mock(assert_all_called=False) as router:
        _mock_api(router)
        async with httpx.AsyncClient() as http:
            await sincronizar(sessao, ClientePluggy("id", "s", http), "item-ficticio", HOJE)
        pedidos = [c.request for c in router.calls if c.request.url.path == "/v2/transactions"]
    desde = min(date.fromisoformat(r.url.params["dateFrom"]) for r in pedidos)
    assert desde >= HOJE - timedelta(days=93)
