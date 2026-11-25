"""Adaptador do Meu Pluggy (Open Finance), a fonte principal.

API conferida em docs.pluggy.ai em 2026-11-25:
- POST /auth {clientId, clientSecret} -> {apiKey} (vale 2 h); demais chamadas com header X-API-KEY.
- GET /items/{id}: status (UPDATED, UPDATING, LOGIN_ERROR, OUTDATED, WAITING_USER_INPUT) e
  consentExpiresAt. Consentimento vencido: as leituras voltam vazias e o item vai a LOGIN_ERROR.
- GET /accounts?itemId=: contas, type BANK ou CREDIT. Traz CPF e número: não guardamos.
- GET /v2/transactions?accountId=&dateFrom=&dateTo=: paginação por cursor; `next` é a query
  string pronta da próxima página (ou null).
- Transação: `date` em UTC; `amount` no cartão é positivo para compra; `type` DEBIT/CREDIT
  normalizado (compra = DEBIT); `status` POSTED ou PENDING (no cartão, PENDING = fatura aberta;
  na conta, agendado); `creditCardMetadata.installmentNumber/totalInstallments`; `category` é
  só sugestão; `operationType` PAGAMENTO_FATURA marca pagamento da fatura.
- Meu Pluggy atualiza a conexão sozinho a cada 24 h; o item do app não aceita update manual.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.db.models import Transacao
from finbot.ingest.pipeline import ResultadoIngestao, ingerir
from finbot.relogio import TZ
from finbot.sources.base import TransacaoNormalizada

log = logging.getLogger("finbot.pluggy")
BASE_URL = "https://api.pluggy.ai"
JANELA_DIAS = 7
STATUS_RECONECTAR = {"LOGIN_ERROR", "WAITING_USER_INPUT"}


class ConexaoExpirada(Exception):
    """A conexão no Meu Pluggy precisa ser refeita pelo usuário."""


class ClientePluggy:
    def __init__(self, client_id: str, client_secret: str, http: httpx.AsyncClient):
        self._id, self._segredo, self._http = client_id, client_secret, http
        self._key: str | None = None

    async def autenticar(self) -> None:
        r = await self._http.post(
            f"{BASE_URL}/auth", json={"clientId": self._id, "clientSecret": self._segredo}
        )
        r.raise_for_status()
        self._key = r.json()["apiKey"]

    async def _get(self, caminho: str, params: dict | None = None) -> dict:
        r = await self._http.get(
            f"{BASE_URL}{caminho}", params=params, headers={"X-API-KEY": self._key or ""}
        )
        r.raise_for_status()
        return r.json()

    async def status_item(self, item_id: str) -> dict:
        return await self._get(f"/items/{item_id}")

    async def contas(self, item_id: str) -> list[dict]:
        return (await self._get("/accounts", {"itemId": item_id}))["results"]

    async def transacoes(self, conta_id: str, desde: date, ate: date) -> list[dict]:
        pagina = await self._get(
            "/v2/transactions",
            {"accountId": conta_id, "dateFrom": desde.isoformat(), "dateTo": ate.isoformat()},
        )
        todas = list(pagina["results"])
        while pagina.get("next"):
            pagina = await self._get("/v2/transactions" + pagina["next"])
            todas += pagina["results"]
        return todas


def _data_local(iso: str) -> date:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(TZ).date()


def _rotulo_conta(conta: dict) -> str:
    return "cartao" if conta.get("type") == "CREDIT" else "corrente"


def converter(tx: dict, conta: dict, hoje: date) -> TransacaoNormalizada | None:
    cartao = conta.get("type") == "CREDIT"
    data = _data_local(tx["date"])
    if tx.get("status") == "PENDING" and (not cartao or data > hoje):
        return None  # agendamento da conta ou parcela futura: entra quando acontecer
    centavos = abs(int((Decimal(str(tx["amount"])) * 100).to_integral_value()))
    valor = -centavos if tx.get("type") == "DEBIT" else centavos

    meta = tx.get("creditCardMetadata") or {}
    parcela = None
    if (meta.get("totalInstallments") or 0) > 1:
        parcela = f"{meta['installmentNumber']}/{meta['totalInstallments']}"

    op = tx.get("operationType")
    dica_tipo = None
    if op == "PAGAMENTO_FATURA" or (cartao and tx.get("type") == "CREDIT" and op == "PAGAMENTO"):
        dica_tipo = "pagamento_fatura"

    return TransacaoNormalizada(
        fonte="pluggy",
        id_externo=tx["id"],
        data=data,
        valor=valor,
        descricao=(tx.get("description") or tx.get("descriptionRaw") or "").strip(),
        conta=_rotulo_conta(conta),
        parcela=parcela,
        dica_tipo=dica_tipo,
        dica_categoria=tx.get("category"),
    )


def _expirada(item: dict) -> bool:
    if item.get("status") in STATUS_RECONECTAR:
        return True
    expira = item.get("consentExpiresAt")
    return bool(expira) and datetime.fromisoformat(expira.replace("Z", "+00:00")) < datetime.now(
        UTC
    )


def _reconciliar_ids(
    sessao: Session, itens: list[TransacaoNormalizada], ids_api: set[str], desde: date
) -> list[TransacaoNormalizada]:
    """Uma pendente pode trocar de id ao ser confirmada. Se uma transação do Pluggy sumiu da API
    e chegou uma nova igual (conta, valor, data ±3 dias), atualiza a antiga em vez de duplicar."""
    sumidas = [
        t
        for t in sessao.scalars(
            select(Transacao).where(Transacao.fonte == "pluggy", Transacao.data >= desde)
        )
        if t.id_externo not in ids_api
    ]
    existentes = set(
        sessao.scalars(
            select(Transacao.id_externo).where(
                Transacao.fonte == "pluggy", Transacao.id_externo.in_([i.id_externo for i in itens])
            )
        )
    )
    restantes = []
    for t in itens:
        par = None
        if t.id_externo not in existentes:
            par = next(
                (
                    s
                    for s in sumidas
                    if s.conta == t.conta
                    and s.valor == t.valor
                    and abs((s.data - t.data).days) <= 3
                ),
                None,
            )
        if par is None:
            restantes.append(t)
            continue
        sumidas.remove(par)
        par.id_externo, par.data, par.parcela = t.id_externo, t.data, t.parcela
    sessao.commit()
    return restantes


async def sincronizar(
    sessao: Session, cliente: ClientePluggy, item_id: str, hoje: date
) -> ResultadoIngestao:
    await cliente.autenticar()
    if _expirada(await cliente.status_item(item_id)):
        raise ConexaoExpirada
    desde = hoje - timedelta(days=JANELA_DIAS)
    itens: list[TransacaoNormalizada] = []
    ids_api: set[str] = set()
    for conta in await cliente.contas(item_id):
        for tx in await cliente.transacoes(conta["id"], desde, hoje):
            ids_api.add(tx["id"])
            t = converter(tx, conta, hoje)
            if t is not None:
                itens.append(t)
    itens = _reconciliar_ids(sessao, itens, ids_api, desde)
    res = ingerir(sessao, itens)
    log.info("sync pluggy: novas=%d repetidas=%d", len(res.novas), res.repetidas)
    return res
