"""Eval da detecção de gastos fora do padrão: regra x Isolation Forest.

Cada semente gera uma base fictícia diferente, com as mesmas 6 anomalias plantadas
(`finbot.seed.ANOMALIAS`), que são o gabarito. O parâmetro de cada método é escolhido nas
sementes de AJUSTE e o resultado publicado vem das sementes de TESTE, que o ajuste não viu.
Os primeiros 60 dias de cada base ficam fora da conta, porque ainda não há histórico.

Uso: python -m evals.anomalias [--min-f1 0.8]
Grava evals/resultados/AAAA-MM-DD-anomalias.md e sai com código 1 se o F1 da configuração
do bot (finbot.ml.anomalias.METODO e parâmetro) ficar abaixo de --min-f1 (serve para o CI).
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.ml import anomalias
from finbot.ml.anomalias import Gasto, carregar_gastos, isolation_forest, regra
from finbot.seed import ids_anomalias, popular

PASTA = Path(__file__).parent
HOJE = date(2026, 11, 25)
AJUSTE = range(1, 11)
TESTE = range(11, 31)
AQUECIMENTO_DIAS = 60
FATORES = (2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0)
CONTAMINACOES = (0.005, 0.01, 0.02, 0.03, 0.05)

Detector = Callable[[list[Gasto]], list[bool]]


@dataclass(frozen=True)
class Base:
    gastos: list[Gasto]
    anomalas: frozenset[int]
    desde: date


@dataclass
class Contagem:
    vp: int = 0  # anomalia marcada
    fp: int = 0  # gasto normal marcado
    fn: int = 0  # anomalia não marcada
    normais: int = 0

    @property
    def precisao(self) -> float:
        return self.vp / (self.vp + self.fp) if self.vp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.vp / (self.vp + self.fn) if self.vp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precisao, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def gerar_base(semente: int) -> Base:
    engine = criar_engine("sqlite:///:memory:")
    init_db(engine)
    with sessionmaker_para(engine)() as s:
        popular(s, HOJE, semente=semente)
        gastos = carregar_gastos(s, ate=HOJE + timedelta(days=1))
        anomalas = frozenset(ids_anomalias(s))
    engine.dispose()
    desde = min(g.data for g in gastos) + timedelta(days=AQUECIMENTO_DIAS)
    return Base(gastos, anomalas, desde)


def contar(bases: Sequence[Base], detector: Detector) -> Contagem:
    c = Contagem()
    for b in bases:
        for g, marcado in zip(b.gastos, detector(b.gastos), strict=True):
            if g.data < b.desde:
                continue
            real = g.id in b.anomalas
            c.normais += not real
            if marcado and real:
                c.vp += 1
            elif marcado:
                c.fp += 1
            elif real:
                c.fn += 1
    return c


def escolher[P](
    bases: Sequence[Base], opcoes: Sequence[P], fazer: Callable[[P], Detector]
) -> tuple[P, Contagem]:
    """O parâmetro com maior F1 nas bases dadas. No empate, fica o primeiro da lista."""
    melhor = opcoes[0], contar(bases, fazer(opcoes[0]))
    for p in opcoes[1:]:
        c = contar(bases, fazer(p))
        if c.f1 > melhor[1].f1:
            melhor = p, c
    return melhor


def por_regra(fator: float) -> Detector:
    return lambda gastos: regra(gastos, fator)


def por_isolation_forest(contaminacao: float) -> Detector:
    return lambda gastos: isolation_forest(gastos, contaminacao)


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def relatorio(linhas: list[tuple[str, str, Contagem]]) -> str:
    total = linhas[0][2]
    md = [
        f"# Eval de anomalias em {date.today().isoformat()}",
        "",
        f"Sementes de ajuste: {AJUSTE.start} a {AJUSTE.stop - 1}. "
        f"Sementes de teste: {TESTE.start} a {TESTE.stop - 1} "
        f"({total.vp + total.fn} anomalias plantadas e {total.normais} gastos normais).",
        "",
        "| Método | Parâmetro (escolhido no ajuste) | Precisão | Recall | F1 | Falsos alarmes |",
        "|---|---|---|---|---|---|",
    ]
    for nome, param, c in linhas:
        md.append(
            f"| {nome} | {param} | {_pct(c.precisao)} | {_pct(c.recall)} | {_pct(c.f1)} | {c.fp} |"
        )
    return "\n".join(md) + "\n"


def principal(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Eval de anomalias: regra x Isolation Forest")
    ap.add_argument("--min-f1", type=float, default=0.0)
    ap.add_argument("--saida", default=str(PASTA / "resultados"))
    a = ap.parse_args(argv)

    ajuste = [gerar_base(s) for s in AJUSTE]
    teste = [gerar_base(s) for s in TESTE]
    fator, _ = escolher(ajuste, FATORES, por_regra)
    contaminacao, _ = escolher(ajuste, CONTAMINACOES, por_isolation_forest)
    linhas = [
        ("Regra (valor > fator x referência)", f"fator {fator}", contar(teste, por_regra(fator))),
        (
            "Isolation Forest",
            f"contaminação {contaminacao}",
            contar(teste, por_isolation_forest(contaminacao)),
        ),
    ]
    bot = contar(teste, anomalias.detectar)
    param_bot = (
        f"fator {anomalias.FATOR}"
        if anomalias.METODO == "regra"
        else f"contaminação {anomalias.CONTAMINACAO}"
    )
    md = relatorio(linhas) + (
        f"\nO bot usa: **{anomalias.METODO}, {param_bot}** "
        f"(F1 {_pct(bot.f1)} nas sementes de teste).\n"
    )
    destino = Path(a.saida) / f"{date.today().isoformat()}-anomalias.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(md, "utf-8")
    print(md)
    print(f"-> {destino}")

    if bot.f1 < a.min_f1:
        print(f"F1 do bot ({_pct(bot.f1)}) abaixo do mínimo ({_pct(a.min_f1)})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
