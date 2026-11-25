from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.db.models import Transacao
from finbot.sources.base import TransacaoNormalizada


def achar_suspeita(sessao: Session, t: TransacaoNormalizada, estabelecimento: str) -> int | None:
    """Possível duplicata vinda de OUTRA fonte: mesmo valor, data ±1 dia, estabelecimento parecido.

    Não apaga nada: quem decide é o usuário.
    """
    candidatas = sessao.scalars(
        select(Transacao).where(
            Transacao.fonte != t.fonte,
            Transacao.valor == t.valor,
            Transacao.data.between(t.data - timedelta(days=1), t.data + timedelta(days=1)),
            Transacao.suspeita_de.is_(None),
        )
    ).all()
    for c in candidatas:
        a, b = c.estabelecimento, estabelecimento
        if a and b and (a == b or a in b or b in a):
            return c.id
    return None
