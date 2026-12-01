"""Benchmark de categorização: regras x IA x regras + IA (Fase 2).

Base: evals/categorizacao.yaml, 200 descrições fictícias rotuladas, em dois conjuntos de 100.
- Só regras (sem IA, roda no CI): acurácia e cobertura nos dois conjuntos.
- IA e regras + IA (--provider): no conjunto de teste, com chamadas e tokens por 1.000
  transações (o custo em reais depende do preço do modelo na data).

Uso: python -m evals.categorizacao [--provider ollama] [--min-acuracia-regras 0.9]
Grava evals/resultados/AAAA-MM-DD-categorizacao[-<provider>].md.
"""

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

import yaml

from evals.run import provedor_de
from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.categorizar import OUTROS, Uso, categorizar_com_ia, categorizar_hibrido
from finbot.ai.prompts import linha_de_versoes
from finbot.ingest.palavras_chave import sugerir_categoria

PASTA = Path(__file__).parent

Casos = list[tuple[str, str]]


def carregar(caminho: Path = PASTA / "categorizacao.yaml") -> tuple[list[str], dict[str, Casos]]:
    dados = yaml.safe_load(caminho.read_text("utf-8"))
    conjuntos = {k: [(d, c) for d, c in dados[k]] for k in ("ajuste", "teste")}
    return dados["categorias"], conjuntos


def por_regras(casos: Casos) -> list[str]:
    return [sugerir_categoria(d) or OUTROS for d, _ in casos]


def acuracia(casos: Casos, previstas: list[str]) -> float:
    return sum(p == c for (_, c), p in zip(casos, previstas, strict=True)) / len(casos)


def cobertura_regras(casos: Casos) -> float:
    return sum(sugerir_categoria(d) is not None for d, _ in casos) / len(casos)


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _por_mil(uso: Uso, n: int) -> str:
    if not uso.chamadas:
        return "0 chamadas"
    f = 1000 / n
    return (
        f"{uso.chamadas * f:.0f} chamadas, {uso.tokens_entrada * f:,.0f} tokens de entrada e "
        f"{uso.tokens_saida * f:,.0f} de saída".replace(",", ".")
    )


def erros(casos: Casos, previstas: list[str]) -> list[str]:
    return [
        f'- "{d}": esperada {c}, obtida {p}'
        for (d, c), p in zip(casos, previstas, strict=True)
        if p != c
    ]


async def principal_async(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Benchmark de categorização")
    ap.add_argument("--provider", choices=["claude", "groq", "ollama"])
    ap.add_argument("--modelo")
    ap.add_argument("--timeout", type=float, default=240.0)
    ap.add_argument("--min-acuracia-regras", type=float, default=0.0)
    ap.add_argument("--saida", default=str(PASTA / "resultados"))
    a = ap.parse_args(argv)

    categorias, conjuntos = carregar()
    teste = conjuntos["teste"]
    regras_teste = por_regras(teste)
    acc_regras = acuracia(teste, regras_teste)
    md = [
        f"# Benchmark de categorização em {date.today().isoformat()}",
        "",
        "200 descrições fictícias rotuladas: 100 de ajuste e 100 de teste. As regras de "
        "palavra-chave foram escritas pela mesma pessoa que escreveu o conjunto de teste, "
        "então o número delas é otimista.",
        "",
        "| Método | Acurácia no teste | Acurácia no ajuste | Custo por 1.000 transações |",
        "|---|---|---|---|",
        f"| Só regras (cobrem {_pct(cobertura_regras(teste))} do teste; o resto vira Outros) "
        f"| **{_pct(acc_regras)}** "
        f"| {_pct(acuracia(conjuntos['ajuste'], por_regras(conjuntos['ajuste'])))} "
        "| 0 chamadas |",
    ]
    detalhes = ["", "## Erros no teste: só regras", ""] + erros(teste, regras_teste)
    if a.provider:
        cadeia = CadeiaLLM([provedor_de(a.provider, a.modelo, a.timeout)])
        descricoes = [d for d, _ in teste]
        uso_ia, uso_hib = Uso(), Uso()
        ia = await categorizar_com_ia(cadeia, descricoes, categorias, uso_ia)
        hib = await categorizar_hibrido(cadeia, descricoes, categorias, uso_hib)
        md += [
            f"| Só IA ({a.provider}) | **{_pct(acuracia(teste, ia))}** | - "
            f"| {_por_mil(uso_ia, len(teste))} |",
            f"| Regras + IA ({a.provider}) | **{_pct(acuracia(teste, hib))}** | - "
            f"| {_por_mil(uso_hib, len(teste))} |",
        ]
        detalhes += ["", f"## Erros no teste: só IA ({a.provider})", ""] + erros(teste, ia)
        detalhes += ["", f"## Erros no teste: regras + IA ({a.provider})", ""] + erros(teste, hib)
        detalhes += ["", linha_de_versoes()]
    texto = "\n".join(md + detalhes) + "\n"
    sufixo = f"-{a.provider}" if a.provider else ""
    destino = Path(a.saida) / f"{date.today().isoformat()}-categorizacao{sufixo}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, "utf-8")
    print(texto)
    print(f"-> {destino}")
    if acc_regras < a.min_acuracia_regras:
        print(f"Acurácia das regras ({_pct(acc_regras)}) abaixo do mínimo")
        return 1
    return 0


def principal(argv: list[str] | None = None) -> int:
    return asyncio.run(principal_async(argv))


if __name__ == "__main__":
    sys.exit(principal())
