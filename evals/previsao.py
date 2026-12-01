"""Eval da previsão do saldo do fim do mês: ingênua x restante médio x regressão linear.

Backtest: em cada base fictícia, cada mês fechado (a partir do 4º) é previsto nos dias
1, 5, 10, 15, 20 e 25 usando só os meses anteriores a ele. A métrica é o erro absoluto médio
(MAE) em reais. O método é escolhido nas sementes de AJUSTE e o resultado publicado vem das
sementes de TESTE.

Uso: python -m evals.previsao
Grava evals/resultados/AAAA-MM-DD-previsao.md e sai com código 1 se o método do bot
(finbot.ml.previsao.METODO) errar mais que a previsão ingênua nas sementes de teste.
"""

import argparse
import sys
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from statistics import fmean

from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.dinheiro import formatar
from finbot.ml import previsao
from finbot.ml.previsao import METODOS, MIN_MESES_REGRESSAO, HistMes, historico, meses_anteriores
from finbot.periodos import Ciclo, resolver
from finbot.seed import popular

PASTA = Path(__file__).parent
HOJE = date(2026, 11, 25)
AJUSTE = range(1, 11)
TESTE = range(11, 31)
DIAS = (1, 5, 10, 15, 20, 25)
NOMES = {
    "ingenua": "Ingênua (média dos meses anteriores)",
    "restante_medio": "Saldo até agora + restante médio",
    "regressao": "Regressão linear",
}

# Base -> dia -> histórico de todos os meses fechados naquele dia
Base = dict[int, list[HistMes]]


def gerar_base(semente: int) -> Base:
    engine = criar_engine("sqlite:///:memory:")
    init_db(engine)
    with sessionmaker_para(engine)() as s:
        popular(s, HOJE, semente=semente)
        atual = resolver("mes_atual", HOJE, Ciclo("calendario", 1, 0))
        meses = meses_anteriores(s, atual)
        base = {d: historico(s, meses, d) for d in DIAS}
    engine.dispose()
    return base


def erros(bases: Sequence[Base], metodo: str) -> dict[int, list[int]]:
    """Erro absoluto de cada previsão, por dia do mês."""
    fazer = METODOS[metodo]
    por_dia: dict[int, list[int]] = defaultdict(list)
    for base in bases:
        for d, hist in base.items():
            for k in range(MIN_MESES_REGRESSAO, len(hist)):
                previsto = fazer(hist[:k], hist[k].parcial)
                por_dia[d].append(abs(previsto - hist[k].final))
    return por_dia


def mae(por_dia: dict[int, list[int]]) -> int:
    return round(fmean(e for lista in por_dia.values() for e in lista))


def relatorio(teste: Sequence[Base], escolhido: str) -> str:
    n = sum(len(v) for v in erros(teste, "ingenua").values())
    md = [
        f"# Eval de previsão do saldo em {date.today().isoformat()}",
        "",
        f"Sementes de ajuste: {AJUSTE.start} a {AJUSTE.stop - 1}. "
        f"Sementes de teste: {TESTE.start} a {TESTE.stop - 1} ({n} previsões). "
        "Erro absoluto médio em reais (menor é melhor).",
        "",
        "| Método | " + " | ".join(f"Dia {d}" for d in DIAS) + " | Geral |",
        "|---" * (len(DIAS) + 2) + "|",
    ]
    for metodo, nome in NOMES.items():
        e = erros(teste, metodo)
        celulas = [formatar(round(fmean(e[d]))) for d in DIAS] + [f"**{formatar(mae(e))}**"]
        md.append(f"| {nome} | " + " | ".join(celulas) + " |")
    md += [
        "",
        f"Escolhido nas sementes de ajuste: **{NOMES[escolhido]}**. "
        f"O bot usa: **{NOMES[previsao.METODO]}**.",
    ]
    return "\n".join(md) + "\n"


def principal(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Eval de previsão do saldo do fim do mês")
    ap.add_argument("--saida", default=str(PASTA / "resultados"))
    a = ap.parse_args(argv)

    ajuste = [gerar_base(s) for s in AJUSTE]
    teste = [gerar_base(s) for s in TESTE]
    escolhido = min(NOMES, key=lambda m: mae(erros(ajuste, m)))
    md = relatorio(teste, escolhido)
    destino = Path(a.saida) / f"{date.today().isoformat()}-previsao.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(md, "utf-8")
    print(md)
    print(f"-> {destino}")

    bot, base = mae(erros(teste, previsao.METODO)), mae(erros(teste, "ingenua"))
    if bot > base:
        print(f"O método do bot erra mais que a previsão ingênua ({bot} > {base} centavos)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
