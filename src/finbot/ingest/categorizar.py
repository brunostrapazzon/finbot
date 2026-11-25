from collections.abc import Sequence

from finbot.db.models import RegraCategorizacao
from finbot.ingest.classificar import achar_regra


def categorizar(estabelecimento: str, regras: Sequence[RegraCategorizacao]) -> int | None:
    """Só regras criadas pelo usuário definem categoria. Sugestões externas não contam."""
    regra = achar_regra(estabelecimento, regras)
    return regra.categoria_id if regra is not None else None
