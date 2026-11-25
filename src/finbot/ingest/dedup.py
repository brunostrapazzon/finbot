from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.db.models import Transacao
from finbot.sources.base import TransacaoNormalizada


def achar_suspeita(sessao: Session, t: TransacaoNormalizada, estabelecimento: str) -> int | None:
    """Possível duplicata vinda de OUTRA fonte: mesmo valor, data ±1 dia, estabelecimento parecido.

    Cada transação pode ser par de no máximo uma suspeita (compras iguais repetidas, como dois
    cafés, viram pares distintos), e a data mais próxima ganha. Não apaga nada: o usuário decide.
    """
    ja_pareadas = select(Transacao.suspeita_de).where(Transacao.suspeita_de.is_not(None))
    candidatas = sessao.scalars(
        select(Transacao).where(
            Transacao.fonte != t.fonte,
            Transacao.valor == t.valor,
            Transacao.data.between(t.data - timedelta(days=1), t.data + timedelta(days=1)),
            Transacao.suspeita_de.is_(None),
            Transacao.id.not_in(ja_pareadas),
        )
    ).all()

    def nome_parecido(c: Transacao) -> bool:
        a, b = c.estabelecimento, estabelecimento
        return bool(a and b and (a == b or a in b or b in a))

    # Banco e Pluggy podem descrever o mesmo Pix de jeitos bem diferentes. Perguntar é barato e
    # contar duas vezes é caro: no mesmo dia, mesmo valor basta; em dia vizinho, exige nome.
    parecidas = [c for c in candidatas if nome_parecido(c) or c.data == t.data]
    if not parecidas:
        return None
    return min(
        parecidas, key=lambda c: (not nome_parecido(c), abs((c.data - t.data).days), c.id)
    ).id
