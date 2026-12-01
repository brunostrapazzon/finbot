"""Gastos fora do padrão (Fase 7).

Dois detectores, medidos no mesmo gabarito por `evals/anomalias.py`:

- **regra:** o gasto passa de `fator` vezes o valor de referência;
- **Isolation Forest:** modelo não supervisionado do scikit-learn sobre três características.

O valor de referência de um gasto sai só do que veio ANTES dele, para a própria anomalia não
puxar a referência para cima:

- com 3 compras ou mais no mesmo estabelecimento: a mediana delas;
- senão, o percentil 90 da mesma categoria; senão, o percentil 90 de todos os gastos.

A categoria usa o percentil 90, e não a mediana, porque mistura lugares de preços diferentes:
com a mediana, o primeiro abastecimento no posto (R$ 150) parecia 6 vezes o "normal" do
Transporte, que é puxado pelo Uber (R$ 25). O eval mostrou esse falso alarme.

O bot usa o método e o parâmetro que ganharam no eval (METODO, FATOR, CONTAMINACAO).
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median, quantiles
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.db.models import Transacao

MIN_HISTORICO = 3
# Escolhidos pelo eval (evals/anomalias.py) nas sementes de ajuste, não nas de teste.
METODO: Literal["regra", "isolation_forest"] = "regra"
FATOR = 4.0
CONTAMINACAO = 0.02
JANELA_DIAS = 400


@dataclass(frozen=True)
class Gasto:
    id: int
    data: date
    estabelecimento: str
    categoria_id: int | None
    valor: int  # centavos, positivo
    pessoa: bool = False


def _ordenados(gastos: list[Gasto]) -> list[int]:
    return sorted(range(len(gastos)), key=lambda i: (gastos[i].data, gastos[i].id))


def _p90(valores: list[int]) -> int:
    if len(valores) == 1:
        return valores[0]
    return int(quantiles(valores, n=10, method="inclusive")[-1])


def referencias(gastos: list[Gasto]) -> list[int | None]:
    """Mediana de referência de cada gasto (na ordem da lista), só com o histórico anterior."""
    por_estab: dict[str, list[int]] = defaultdict(list)
    por_cat: dict[int, list[int]] = defaultdict(list)
    todos: list[int] = []
    refs: list[int | None] = [None] * len(gastos)
    for i in _ordenados(gastos):
        g = gastos[i]
        hist_estab = por_estab[g.estabelecimento]
        hist_cat = por_cat[g.categoria_id] if g.categoria_id is not None else []
        if len(hist_estab) >= MIN_HISTORICO:
            refs[i] = int(median(hist_estab))
        elif len(hist_cat) >= MIN_HISTORICO:
            refs[i] = _p90(hist_cat)
        elif todos:
            refs[i] = _p90(todos)
        por_estab[g.estabelecimento].append(g.valor)
        if g.categoria_id is not None:
            por_cat[g.categoria_id].append(g.valor)
        todos.append(g.valor)
    return refs


def _compras_anteriores(gastos: list[Gasto]) -> list[int]:
    vistos: dict[str, int] = defaultdict(int)
    n = [0] * len(gastos)
    for i in _ordenados(gastos):
        n[i] = vistos[gastos[i].estabelecimento]
        vistos[gastos[i].estabelecimento] += 1
    return n


def caracteristicas(gastos: list[Gasto]) -> list[list[float]]:
    """[log do valor, log de valor/referência, log de 1 + compras anteriores no lugar]."""
    refs = referencias(gastos)
    n = _compras_anteriores(gastos)
    return [
        [
            math.log(g.valor),
            math.log(g.valor / ref) if ref else 0.0,
            math.log1p(k),
        ]
        for g, ref, k in zip(gastos, refs, n, strict=True)
    ]


def regra(gastos: list[Gasto], fator: float = FATOR) -> list[bool]:
    return [
        ref is not None and g.valor > fator * ref
        for g, ref in zip(gastos, referencias(gastos), strict=True)
    ]


def isolation_forest(gastos: list[Gasto], contaminacao: float = CONTAMINACAO) -> list[bool]:
    # Import local: o scikit-learn só é carregado quando o detector roda.
    from sklearn.ensemble import IsolationForest

    if len(gastos) < 10:
        return [False] * len(gastos)
    modelo = IsolationForest(n_estimators=200, contamination=contaminacao, random_state=0)
    rotulos = modelo.fit_predict(caracteristicas(gastos))
    return [bool(r == -1) for r in rotulos]


def detectar(gastos: list[Gasto]) -> list[bool]:
    if METODO == "regra":
        return regra(gastos, FATOR)
    return isolation_forest(gastos, CONTAMINACAO)


def carregar_gastos(sessao: Session, ate: date, desde: date | None = None) -> list[Gasto]:
    """Gastos antes de `ate` (exclusivo). Parcelas ficam fora: não são uma compra nova."""
    q = select(
        Transacao.id,
        Transacao.data,
        Transacao.estabelecimento,
        Transacao.categoria_id,
        Transacao.valor,
        Transacao.pessoa,
    ).where(
        Transacao.tipo == "gasto",
        Transacao.suspeita_de.is_(None),
        Transacao.parcela.is_(None),
        Transacao.data < ate,
    )
    if desde is not None:
        q = q.where(Transacao.data >= desde)
    return [Gasto(i, d, e, c, -v, bool(p)) for i, d, e, c, v, p in sessao.execute(q) if v < 0]


def fora_do_padrao(sessao: Session, inicio: date, fim: date) -> list[dict]:
    """Gastos de [inicio, fim) fora do padrão, com o valor de referência usado."""
    gastos = carregar_gastos(sessao, ate=fim, desde=fim - timedelta(days=JANELA_DIAS))
    marcados = detectar(gastos)
    refs = referencias(gastos)
    achados = [
        {
            "id": g.id,
            "data": g.data.isoformat(),
            "estabelecimento": g.estabelecimento,
            "valor": g.valor,
            "referencia": ref,
            "pessoa": g.pessoa,
        }
        for g, marcado, ref in zip(gastos, marcados, refs, strict=True)
        if marcado and ref and inicio <= g.data < fim and g.valor > ref
    ]
    return sorted(achados, key=lambda a: (a["data"], a["id"]))
