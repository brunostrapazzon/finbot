"""Regras de categorização escolhidas pelo usuário: valem para as transações pendentes do
estabelecimento e para as próximas que chegarem."""

from typing import Any, cast

from sqlalchemy import select
from sqlalchemy import update as sql_update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from finbot.db.models import RegraCategorizacao, Transacao


def _upsert_regra(sessao: Session, padrao: str, **campos) -> None:
    regra = sessao.scalar(select(RegraCategorizacao).where(RegraCategorizacao.padrao == padrao))
    if regra is None:
        sessao.add(RegraCategorizacao(padrao=padrao, **campos))
    else:
        for k, v in campos.items():
            setattr(regra, k, v)


def _pendentes(estab: str):
    return (
        Transacao.estabelecimento == estab,
        Transacao.categoria_id.is_(None),
        Transacao.tipo.in_(("gasto", "receita")),
    )


def aplicar_categoria(sessao: Session, estab: str, categoria_id: int) -> int:
    _upsert_regra(sessao, estab, categoria_id=categoria_id, tipo=None)
    n = cast(
        CursorResult[Any],
        sessao.execute(
            sql_update(Transacao).where(*_pendentes(estab)).values(categoria_id=categoria_id)
        ),
    ).rowcount
    sessao.commit()
    return n


def marcar_transferencia(sessao: Session, estab: str) -> int:
    _upsert_regra(sessao, estab, categoria_id=None, tipo="transferencia_interna")
    n = cast(
        CursorResult[Any],
        sessao.execute(
            sql_update(Transacao).where(*_pendentes(estab)).values(tipo="transferencia_interna")
        ),
    ).rowcount
    sessao.commit()
    return n
