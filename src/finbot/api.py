"""API HTTP (FastAPI) com os mesmos agentes e a mesma fila de aprovação do bot (Fase 4).

Serve para um cliente web ou para um webhook (WhatsApp, n8n) no futuro. Segurança:

- não sobe sem API_TOKEN de 32+ caracteres; toda rota, menos /saude, exige
  "Authorization: Bearer <token>", comparado em tempo constante;
- escuta só em 127.0.0.1 por padrão. Para expor, use um proxy com HTTPS na frente;
- a API não tem rota que mude dados direto: mudanças só pela fila (/acoes/{id}/aprovar), e a
  auditoria registra "api" como quem aprovou.

Uso: python -m finbot.api   (lê API_TOKEN, API_HOST e API_PORT do .env)
"""

import secrets
from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from finbot.acoes import aprovar, pendentes, recusar
from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.conversa import conversar
from finbot.db.models import AcaoPendente, Auditoria
from finbot.db.session import get_config
from finbot.engine.resumos import TipoResumo, montar_resumo
from finbot.ml.anomalias import fora_do_padrao
from finbot.ml.previsao import prever_saldo
from finbot.periodos import ciclo_de, resolver
from finbot.relogio import hoje as hoje_real

# Token aleatório de 32+ caracteres: adivinhar por tentativa e erro fica inviável.
MIN_TOKEN = 32
TIPOS_RESUMO: dict[str, tuple[TipoResumo, str]] = {
    "dia": ("diario", "dia_atual"),
    "semana": ("semanal", "semana_atual"),
    "mes": ("mensal", "mes_atual"),
}


class Pergunta(BaseModel):
    texto: str = Field(min_length=1, max_length=500)


class RespostaPergunta(BaseModel):
    texto: str
    acoes: list[int]


class Acao(BaseModel):
    id: int
    tipo: str
    descricao: str
    origem: str
    criada_em: datetime


class Decisao(BaseModel):
    resultado: str


class RegistroAuditoria(BaseModel):
    id: int
    quando: datetime
    quem: str
    acao: str
    acao_id: int | None
    detalhes: str


def criar_api(
    fabrica: sessionmaker[Session],
    token: str,
    cadeia: CadeiaLLM | None,
    hoje: Callable[[], date] = hoje_real,
) -> FastAPI:
    if len(token) < MIN_TOKEN:
        raise ValueError(
            f"Defina API_TOKEN no .env com {MIN_TOKEN} caracteres ou mais: a API não sobe sem um "
            "token forte."
        )
    api = FastAPI(title="finbot", version="0.1.0")

    def autenticar(request: Request) -> None:
        recebido = request.headers.get("authorization", "")
        esperado = f"Bearer {token}"
        if not secrets.compare_digest(recebido.encode(), esperado.encode()):
            raise HTTPException(status_code=401, detail="token inválido")

    def sessao() -> Iterator[Session]:
        with fabrica() as s:
            yield s

    Sessao = Annotated[Session, Depends(sessao)]
    protegido = [Depends(autenticar)]

    @api.get("/saude")
    def saude() -> dict[str, bool]:
        return {"ok": True}

    @api.get("/resumo/{tipo}", dependencies=protegido)
    def resumo(tipo: Literal["dia", "semana", "mes"], s: Sessao) -> dict[str, Any]:
        tipo_resumo, periodo = TIPOS_RESUMO[tipo]
        return montar_resumo(s, tipo_resumo, hoje(), periodo_id=periodo)

    @api.get("/previsao", dependencies=protegido)
    def previsao(s: Sessao) -> dict[str, Any]:
        return prever_saldo(s, hoje())

    @api.get("/fora-do-padrao", dependencies=protegido)
    def fora_padrao(s: Sessao, periodo: str = "mes_atual") -> list[dict[str, Any]]:
        try:
            iv = resolver(periodo, hoje(), ciclo_de(get_config(s)))
        except ValueError as e:
            raise HTTPException(status_code=422, detail="período inválido") from e
        return fora_do_padrao(s, iv.inicio, iv.fim)

    @api.post("/perguntas", dependencies=protegido)
    async def perguntar(p: Pergunta, s: Sessao) -> RespostaPergunta:
        if cadeia is None or not cadeia.provedores:
            raise HTTPException(status_code=503, detail="nenhum provedor de IA configurado")
        r = await conversar(s, cadeia, p.texto, hoje())
        return RespostaPergunta(texto=r.texto, acoes=r.acoes)

    @api.get("/acoes", dependencies=protegido)
    def listar_acoes(s: Sessao) -> list[Acao]:
        return [
            Acao(
                id=a.id, tipo=a.tipo, descricao=a.descricao, origem=a.origem, criada_em=a.criada_em
            )
            for a in pendentes(s)
        ]

    def _decidir(s: Session, acao_id: int, fn: Callable[..., str]) -> Decisao:
        if s.get(AcaoPendente, acao_id) is None:
            raise HTTPException(status_code=404, detail="ação não encontrada")
        return Decisao(resultado=fn(s, acao_id, quem="api"))

    @api.post("/acoes/{acao_id}/aprovar", dependencies=protegido)
    def aprovar_acao(acao_id: int, s: Sessao) -> Decisao:
        return _decidir(s, acao_id, aprovar)

    @api.post("/acoes/{acao_id}/recusar", dependencies=protegido)
    def recusar_acao(acao_id: int, s: Sessao) -> Decisao:
        return _decidir(s, acao_id, recusar)

    @api.get("/auditoria", dependencies=protegido)
    def auditoria(s: Sessao, limite: int = 50) -> list[RegistroAuditoria]:
        linhas = s.scalars(
            select(Auditoria).order_by(Auditoria.id.desc()).limit(max(1, min(limite, 500)))
        )
        return [
            RegistroAuditoria(
                id=a.id,
                quando=a.quando,
                quem=a.quem,
                acao=a.acao,
                acao_id=a.acao_id,
                detalhes=a.detalhes,
            )
            for a in linhas
        ]

    return api


def main() -> None:
    import uvicorn

    from finbot.ai.cadeia import montar_cadeia
    from finbot.config import get_settings
    from finbot.db.session import criar_engine, migrar, sessionmaker_para

    settings = get_settings()
    token = settings.api_token.get_secret_value() if settings.api_token else ""
    engine = criar_engine(settings.database_url)
    migrar(engine)
    api = criar_api(sessionmaker_para(engine), token, montar_cadeia(settings))
    uvicorn.run(api, host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
