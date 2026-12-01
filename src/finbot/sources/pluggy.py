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
from finbot.db.session import get_config
from finbot.ingest.classificar import eh_estorno, normalizar_estabelecimento
from finbot.ingest.pipeline import ResultadoIngestao, ingerir
from finbot.relogio import TZ
from finbot.sources.base import TransacaoNormalizada

log = logging.getLogger("finbot.pluggy")
BASE_URL = "https://api.pluggy.ai"
JANELA_DIAS = 7
JANELA_MAX_DIAS = 90
TOLERANCIA_PENDENTE = 0.10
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
    descricao = (tx.get("description") or tx.get("descriptionRaw") or "").strip()
    dica_tipo = None
    if op == "PAGAMENTO_FATURA":
        dica_tipo = "pagamento_fatura"
    elif cartao and tx.get("type") == "CREDIT":
        # Crédito no cartão: estorno/cashback abate gasto; qualquer outro é pagamento da fatura,
        # que já conta como gasto pelas compras e nunca pode virar entrada.
        if op not in ("ESTORNO", "CASHBACK") and not eh_estorno(descricao):
            dica_tipo = "pagamento_fatura"

    return TransacaoNormalizada(
        fonte="pluggy",
        id_externo=tx["id"],
        data=data,
        valor=valor,
        descricao=descricao,
        conta=_rotulo_conta(conta),
        parcela=parcela,
        dica_tipo=dica_tipo,
        dica_categoria=tx.get("category"),
        pendente=tx.get("status") == "PENDING",
    )


def _expirada(item: dict) -> bool:
    if item.get("status") in STATUS_RECONECTAR:
        return True
    expira = item.get("consentExpiresAt")
    if not expira:
        return False
    return datetime.fromisoformat(expira.replace("Z", "+00:00")) < datetime.now(UTC)


def _mesma_compra(antiga: Transacao, nova: TransacaoNormalizada) -> bool:
    """Mesma conta, data ±3 dias e mesmo valor. Uma pendente pode confirmar com valor um pouco
    diferente (IOF, câmbio, gorjeta): aceita até 10% se o estabelecimento for o mesmo."""
    if antiga.conta != nova.conta or abs((antiga.data - nova.data).days) > 3:
        return False
    if antiga.valor == nova.valor:
        return True
    mesmo_lugar = antiga.estabelecimento == normalizar_estabelecimento(nova.descricao)
    return (
        antiga.pendente
        and mesmo_lugar
        and (antiga.valor < 0) == (nova.valor < 0)
        and abs(antiga.valor - nova.valor) <= abs(antiga.valor) * TOLERANCIA_PENDENTE
    )


def _atualizar(antiga: Transacao, nova: TransacaoNormalizada) -> None:
    antiga.id_externo, antiga.data, antiga.valor = nova.id_externo, nova.data, nova.valor
    antiga.parcela, antiga.pendente = nova.parcela, nova.pendente


def _reconciliar(
    sessao: Session, itens: list[TransacaoNormalizada], ids_api: set[str], desde: date
) -> list[TransacaoNormalizada]:
    """Antes da ingestão, alinha o banco com o que a API diz agora:
    - pendente que voltou com o mesmo id e mudou (valor, confirmada): atualiza;
    - pendente que sumiu e voltou com outro id: atualiza a antiga em vez de duplicar;
    - pendente que sumiu sem par (cancelada, pré-autorização): apaga.
    Só olha transações com data >= desde, que estão inteiras dentro do intervalo buscado.
    Postada que some da API fica: na dúvida, não apaga dado confirmado."""
    no_banco = {
        t.id_externo: t
        for t in sessao.scalars(
            select(Transacao).where(Transacao.fonte == "pluggy", Transacao.data >= desde)
        )
    }
    sumidas = [t for i, t in no_banco.items() if i not in ids_api]
    restantes = []
    for t in itens:
        existente = no_banco.get(t.id_externo) or sessao.scalar(
            select(Transacao).where(
                Transacao.fonte == "pluggy", Transacao.id_externo == t.id_externo
            )
        )
        if existente is not None:
            if existente.pendente and (existente.valor != t.valor or not t.pendente):
                _atualizar(existente, t)
            restantes.append(t)  # a ingestão conta como repetida
            continue
        par = next((s for s in sumidas if _mesma_compra(s, t)), None)
        if par is None:
            restantes.append(t)
            continue
        sumidas.remove(par)
        _atualizar(par, t)
    canceladas = [s for s in sumidas if s.pendente]
    for s in canceladas:
        sessao.delete(s)
    sessao.commit()
    if canceladas:
        log.info("sync pluggy: %d pendentes canceladas removidas", len(canceladas))
    return restantes


async def sincronizar(
    sessao: Session, cliente: ClientePluggy, item_id: str, hoje: date
) -> ResultadoIngestao:
    await cliente.autenticar()
    if _expirada(await cliente.status_item(item_id)):
        raise ConexaoExpirada
    cfg = get_config(sessao)
    desde = hoje - timedelta(days=JANELA_DIAS)
    if cfg.ultimo_sync:  # cobre o período em que o sync ficou parado
        desde = min(desde, cfg.ultimo_sync - timedelta(days=2))
    desde = max(desde, hoje - timedelta(days=JANELA_MAX_DIAS))
    itens: list[TransacaoNormalizada] = []
    ids_api: set[str] = set()
    for conta in await cliente.contas(item_id):
        # margem de 3 dias antes de `desde` para achar o par de uma pendente que mudou de data
        for tx in await cliente.transacoes(conta["id"], desde - timedelta(days=3), hoje):
            ids_api.add(tx["id"])
            t = converter(tx, conta, hoje)
            if t is not None:
                itens.append(t)
    itens = _reconciliar(sessao, itens, ids_api, desde)
    res = ingerir(sessao, itens)
    cfg.ultimo_sync = hoje
    sessao.commit()
    log.info("sync pluggy: novas=%d repetidas=%d", len(res.novas), res.repetidas)
    return res
