"""Checagem do anti-objetivo "a IA não inventa números": todo R$ do texto tem que ter vindo
do motor."""

import re

from finbot.dinheiro import formatar, parse_valor
from finbot.engine.resumos import valores_monetarios

# "1.234,56", "640,00" ou "640". O ponto só conta como milhar se vier seguido de 3 dígitos:
# em "Foram R$ 640." o ponto é o fim da frase.
_REAIS = re.compile(r"R\$\s?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)")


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
