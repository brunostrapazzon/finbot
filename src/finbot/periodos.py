"""Converte identificadores de período em intervalos de datas, usando o ciclo do usuário.

A IA nunca calcula datas: ela manda um destes identificadores e o código resolve.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import NamedTuple

PERIODOS_VALIDOS = [
    "dia_atual",
    "ontem",
    "semana_atual",
    "semana_anterior",
    "mes_atual",
    "mes_anterior",
]
PADRAO_PERIODO = r"^(mes:\d{4}-\d{2}|semana:\d{4}-\d{2}-\d{2}|dia:\d{4}-\d{2}-\d{2})$"


@dataclass(frozen=True)
class Ciclo:
    tipo: str  # calendario | dia_fixo
    dia: int
    semana_inicio: int  # 0 = segunda ... 6 = domingo


class Intervalo(NamedTuple):
    inicio: date
    fim: date  # exclusivo
    periodo_id: str  # forma canônica: dia:AAAA-MM-DD, semana:AAAA-MM-DD, mes:AAAA-MM


def ciclo_de(config) -> Ciclo:
    return Ciclo(config.ciclo_tipo, config.ciclo_dia, config.semana_inicio)


def _dia_inicio(ciclo: Ciclo) -> int:
    return ciclo.dia if ciclo.tipo == "dia_fixo" else 1


def _soma_mes(ano: int, mes: int, n: int) -> tuple[int, int]:
    idx = ano * 12 + (mes - 1) + n
    return idx // 12, idx % 12 + 1


def _inicio_ciclo(ano: int, mes: int, ciclo: Ciclo) -> date:
    ultimo = calendar.monthrange(ano, mes)[1]
    return date(ano, mes, min(_dia_inicio(ciclo), ultimo))


def _mes(ano: int, mes: int, ciclo: Ciclo) -> Intervalo:
    inicio = _inicio_ciclo(ano, mes, ciclo)
    fim = _inicio_ciclo(*_soma_mes(ano, mes, 1), ciclo)
    return Intervalo(inicio, fim, f"mes:{ano:04d}-{mes:02d}")


def _mes_contendo(d: date, ciclo: Ciclo) -> Intervalo:
    iv = _mes(d.year, d.month, ciclo)
    if d < iv.inicio:
        iv = _mes(*_soma_mes(d.year, d.month, -1), ciclo)
    return iv


def _semana_contendo(d: date, ciclo: Ciclo) -> Intervalo:
    inicio = d - timedelta(days=(d.weekday() - ciclo.semana_inicio) % 7)
    return Intervalo(inicio, inicio + timedelta(days=7), f"semana:{inicio.isoformat()}")


def _dia(d: date) -> Intervalo:
    return Intervalo(d, d + timedelta(days=1), f"dia:{d.isoformat()}")


def _data(texto: str) -> date:
    try:
        return date.fromisoformat(texto)
    except ValueError as e:
        raise ValueError(f"data inválida no período: {texto!r}") from e


def resolver(periodo_id: str, hoje: date, ciclo: Ciclo) -> Intervalo:
    match periodo_id:
        case "dia_atual":
            return _dia(hoje)
        case "ontem":
            return _dia(hoje - timedelta(days=1))
        case "semana_atual":
            return _semana_contendo(hoje, ciclo)
        case "semana_anterior":
            return anterior(_semana_contendo(hoje, ciclo), ciclo)
        case "mes_atual":
            return _mes_contendo(hoje, ciclo)
        case "mes_anterior":
            return anterior(_mes_contendo(hoje, ciclo), ciclo)
    if not re.match(PADRAO_PERIODO, periodo_id or ""):
        raise ValueError(f"período inválido: {periodo_id!r}")
    tipo, valor = periodo_id.split(":", 1)
    if tipo == "mes":
        ano, mes = int(valor[:4]), int(valor[5:])
        if not 1 <= mes <= 12:
            raise ValueError(f"mês inválido: {periodo_id!r}")
        return _mes(ano, mes, ciclo)
    if tipo == "semana":
        return _semana_contendo(_data(valor), ciclo)
    return _dia(_data(valor))


def anterior(iv: Intervalo, ciclo: Ciclo) -> Intervalo:
    tipo, valor = iv.periodo_id.split(":", 1)
    if tipo == "dia":
        return _dia(iv.inicio - timedelta(days=1))
    if tipo == "semana":
        return _semana_contendo(iv.inicio - timedelta(days=7), ciclo)
    ano, mes = int(valor[:4]), int(valor[5:])
    return _mes(*_soma_mes(ano, mes, -1), ciclo)


def dias_restantes(iv: Intervalo, hoje: date) -> int:
    """Dias que faltam até o fim do período, contando hoje (0 se já acabou)."""
    return max(0, (iv.fim - hoje).days)
