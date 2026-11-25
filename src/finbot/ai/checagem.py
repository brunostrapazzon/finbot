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
