"""Lançamento manual por texto livre no Telegram ("almoço 32", "tv 1200 em 12x")."""

import calendar
import re
import uuid
from dataclasses import dataclass
from datetime import date, timedelta

from finbot.dinheiro import parse_valor
from finbot.sources.base import TransacaoNormalizada

_PADRAO = re.compile(
    r"^(?P<desc>.*?\S)\s+(?P<valor>(?:r\$\s?)?\d[\d.,]*)"
    r"(?:\s+em\s+(?P<n>\d{1,2})\s*x)?"
    r"(?:\s+(?P<quando>ontem|\d{1,2}/\d{1,2}))?$",
    re.IGNORECASE,
)
MAX_PARCELAS = 48
# Começos de pergunta: "quanto gastei no dia 15" não é um gasto de R$ 15,00.
PALAVRAS_PERGUNTA = {
    "quanto",
    "quanta",
    "quantos",
    "quantas",
    "qual",
    "quais",
    "como",
    "quando",
    "onde",
    "por",
    "tô",
    "to",
    "estou",
    "gastei",
    "gastos",
    "total",
    "mostra",
    "me",
    "e",
}
_ANO = re.compile(r"^(19|20)\d{2}$")


@dataclass
class ErroLancamento:
    motivo: str


def _soma_meses(d: date, n: int) -> date:
    idx = d.year * 12 + d.month - 1 + n
    ano, mes = idx // 12, idx % 12 + 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def _data(quando: str | None, hoje: date) -> date:
    if not quando:
        return hoje
    if quando.lower() == "ontem":
        return hoje - timedelta(days=1)
    dia, mes = (int(x) for x in quando.split("/"))
    d = date(hoje.year, mes, dia)
    return d if d <= hoje else date(hoje.year - 1, mes, dia)


def parse_lancamento(texto: str, hoje: date) -> list[TransacaoNormalizada] | ErroLancamento:
    uso = ErroLancamento("Use: descrição valor [em Nx] [ontem|DD/MM]. Ex.: almoço 32")
    t = texto.strip()
    if "?" in t:
        return uso
    m = _PADRAO.match(t)
    if not m or not re.search(r"[^\W\d_]", m["desc"]):
        return uso
    if m["desc"].split()[0].lower() in PALAVRAS_PERGUNTA or _ANO.match(m["valor"]):
        return uso
    try:
        total = parse_valor(m["valor"])
        data = _data(m["quando"], hoje)
    except ValueError as e:
        return ErroLancamento(str(e))
    n = int(m["n"]) if m["n"] else 1
    if not 1 <= n <= MAX_PARCELAS:
        return ErroLancamento(f"número de parcelas precisa ser de 1 a {MAX_PARCELAS}")

    base = total // n
    lote = uuid.uuid4().hex
    itens = []
    for i in range(n):
        valor = base if i < n - 1 else total - base * (n - 1)
        itens.append(
            TransacaoNormalizada(
                fonte="manual",
                id_externo=f"{lote}-{i + 1}",
                data=_soma_meses(data, i),
                valor=-valor,
                descricao=m["desc"],
                conta="dinheiro",
                parcela=f"{i + 1}/{n}" if n > 1 else None,
            )
        )
    return itens
