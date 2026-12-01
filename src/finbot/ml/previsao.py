"""Previsão do saldo do fim do mês (Fase 7): entradas menos saídas do mês do usuário.

Para prever no dia `d` do mês, cada mês anterior vira um par (saldo nos primeiros `d` dias,
saldo final). Três métodos, medidos por `evals/previsao.py`:

- **ingênua:** a média do saldo final dos meses anteriores (ignora o mês atual);
- **restante médio:** o saldo até agora mais o que, em média, entrou e saiu depois do dia `d`;
- **regressão linear:** aprende saldo final = a + b x saldo até o dia `d`. Com menos de 3 meses
  de histórico não dá para ajustar uma reta: usa o restante médio.

O bot usa o método que ganhou no eval (METODO). Tudo é calculado pelo código: a IA não prevê.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from finbot.db.models import Transacao
from finbot.db.session import get_config
from finbot.engine.consultas import saldo_intervalo
from finbot.periodos import Intervalo, anterior, ciclo_de, resolver

MIN_MESES_REGRESSAO = 3
MAX_MESES = 12
# Escolhido pelo eval (evals/previsao.py) nas sementes de ajuste, não nas de teste.
METODO: Literal["ingenua", "restante_medio", "regressao"] = "restante_medio"


@dataclass(frozen=True)
class HistMes:
    parcial: int  # saldo nos primeiros d dias do mês, em centavos
    final: int  # saldo do mês inteiro


Metodo = Callable[[list[HistMes], int], int]


def ingenua(hist: list[HistMes], parcial: int) -> int:
    return round(fmean(h.final for h in hist))


def restante_medio(hist: list[HistMes], parcial: int) -> int:
    return parcial + round(fmean(h.final - h.parcial for h in hist))


def regressao(hist: list[HistMes], parcial: int) -> int:
    if len(hist) < MIN_MESES_REGRESSAO or len({h.parcial for h in hist}) < 2:
        return restante_medio(hist, parcial)
    # Import local: o scikit-learn só é carregado quando a previsão roda.
    from sklearn.linear_model import LinearRegression

    modelo = LinearRegression().fit([[h.parcial] for h in hist], [h.final for h in hist])
    return round(float(modelo.predict([[parcial]])[0]))


METODOS: dict[str, Metodo] = {
    "ingenua": ingenua,
    "restante_medio": restante_medio,
    "regressao": regressao,
}


def historico(sessao: Session, meses: list[Intervalo], dias: int) -> list[HistMes]:
    """Para cada mês: saldo nos primeiros `dias` dias e saldo final."""
    return [
        HistMes(
            saldo_intervalo(sessao, m.inicio, min(m.fim, m.inicio + timedelta(days=dias))),
            saldo_intervalo(sessao, m.inicio, m.fim),
        )
        for m in meses
    ]


def _tem_transacoes(sessao: Session, m: Intervalo) -> bool:
    n = sessao.scalar(
        select(func.count()).where(Transacao.data >= m.inicio, Transacao.data < m.fim)
    )
    return bool(n)


def meses_anteriores(sessao: Session, atual: Intervalo) -> list[Intervalo]:
    """Até 12 meses fechados antes do atual, do mais antigo ao mais recente.

    Para no primeiro mês sem nenhuma transação: antes dele não há histórico.
    """
    ciclo = ciclo_de(get_config(sessao))
    meses: list[Intervalo] = []
    m = anterior(atual, ciclo)
    while len(meses) < MAX_MESES and _tem_transacoes(sessao, m):
        meses.append(m)
        m = anterior(m, ciclo)
    return meses[::-1]


def erro_medio(hist: list[HistMes], metodo: Metodo) -> int | None:
    """Erro médio do método no próprio histórico: cada mês é previsto só com os anteriores."""
    erros = [
        abs(metodo(hist[:i], hist[i].parcial) - hist[i].final)
        for i in range(MIN_MESES_REGRESSAO, len(hist))
    ]
    return round(fmean(erros)) if erros else None


def prever_saldo(sessao: Session, hoje: date) -> dict:
    """Previsão do saldo do mês atual com os dados até ontem."""
    atual = resolver("mes_atual", hoje, ciclo_de(get_config(sessao)))
    dias = (hoje - atual.inicio).days
    parcial = saldo_intervalo(sessao, atual.inicio, hoje)
    meses = meses_anteriores(sessao, atual)
    hist = historico(sessao, meses, dias)
    metodo = METODOS[METODO]
    return {
        "periodo": {
            "id": atual.periodo_id,
            "inicio": atual.inicio.isoformat(),
            "ate": (atual.fim - timedelta(days=1)).isoformat(),
        },
        "dias_passados": dias,
        "saldo_ate_ontem": parcial,
        "previsto": metodo(hist, parcial) if hist else None,
        "metodo": METODO,
        "meses": len(hist),
        "erro_medio": erro_medio(hist, metodo),
    }
