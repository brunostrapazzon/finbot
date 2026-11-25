"""Checagem do anti-objetivo "a IA não inventa números": todo R$ do texto tem que ter vindo
do motor."""

import re

from finbot.dinheiro import formatar, parse_valor
from finbot.engine.resumos import valores_monetarios

_REAIS = re.compile(r"R\$\s?(\d[\d.]*(?:,\d{1,2})?)")


def numeros_ok(texto: str, *fontes) -> bool:
    permitidos: set[str] = set()
    for f in fontes:
        permitidos |= valores_monetarios(f)
    for bruto in _REAIS.findall(texto):
        try:
            if formatar(parse_valor(bruto)) not in permitidos:
                return False
        except ValueError:
            return False
    return True


# Marcas de recomendação. Os "fatos" do motor nunca usam estas formas: só a IA poderia.
_CONSELHO = re.compile(
    r"\b(recomend\w*|sugir\w*|sugest[aã]o|considere|deveria|deve(?:ria)? (?:investir|cortar|"
    r"reduzir|evitar|guardar)|invista|investir em|corte|cortar|reduza|economize|evite)\b",
    re.IGNORECASE,
)


def tem_conselho(texto: str) -> bool:
    """Anti-objetivo "a IA não aconselha": texto com recomendação é descartado."""
    return bool(_CONSELHO.search(texto))
