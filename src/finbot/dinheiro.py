"""Valores em centavos inteiros: leitura de texto em BRL e formatação."""

import re
from decimal import Decimal

_MILHAR = re.compile(r"^\d{1,3}(\.\d{3})+(,\d{1,2})?$")
_SIMPLES = re.compile(r"^\d+(,\d{1,2})?$")
_PONTO_DECIMAL = re.compile(r"^\d+\.\d{2}$")


def parse_valor(texto: str) -> int:
    """Converte "1.234,56", "32", "32.50" ou "R$ 18,90" em centavos (sempre > 0)."""
    t = re.sub(r"(?i)r\$", "", texto).replace(" ", "")
    if _PONTO_DECIMAL.match(t):
        numero = t
    elif _MILHAR.match(t) or _SIMPLES.match(t):
        numero = t.replace(".", "").replace(",", ".")
    else:
        raise ValueError(f"valor inválido: {texto!r}")
    centavos = int(Decimal(numero) * 100)
    if centavos <= 0:
        raise ValueError(f"valor precisa ser maior que zero: {texto!r}")
    return centavos


def formatar(centavos: int) -> str:
    """123456 -> "R$ 1.234,56"; negativo -> "-R$ 32,00"."""
    sinal = "-" if centavos < 0 else ""
    reais, cents = divmod(abs(centavos), 100)
    inteiro = f"{reais:,}".replace(",", ".")
    return f"{sinal}R$ {inteiro},{cents:02d}"
