"""Eval do roteador nas mensagens rotuladas de evals/roteamento.yaml.

Dois conjuntos:
- "casos": guiou a escrita das regras (mede o que elas decoraram);
- "teste": escrito depois, com as regras congeladas. É o número que vale.

Modos:
- só regras (padrão, sem IA, roda no CI): acerto, e também a PRECISÃO das regras (quando uma
  regra dispara, ela acerta?) e a COBERTURA (em quantas mensagens alguma regra dispara);
- híbrido (--provider): regras primeiro, a IA decide o resto.

Uso: python -m evals.roteamento [--provider ollama] [--min-precisao-regras 0.95]
Grava evals/resultados/AAAA-MM-DD-roteamento[-<provider>].md. Sai com código 1 se a precisão
das regras ficar abaixo do mínimo: uma regra que erra manda a mensagem para o agente errado
sem a IA ter chance de corrigir.
"""

import argparse
import asyncio
import sys
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from evals.run import provedor_de
from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.prompts import linha_de_versoes
from finbot.ai.roteador import ROTAS, rotear, rotear_hibrido, rotear_por_regras

PASTA = Path(__file__).parent

Roteador = Callable[[str], Awaitable[str]]


@dataclass
class Resultado:
    n: int = 0
    certos: int = 0
    matriz: Counter = field(default_factory=Counter)
    erros: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def acerto(self) -> float:
        return self.certos / self.n if self.n else 0.0


def carregar(conjunto: str, caminho: Path = PASTA / "roteamento.yaml") -> list[tuple[str, str]]:
    dados = yaml.safe_load(caminho.read_text("utf-8"))
    return [(c["texto"], c["rota"]) for c in dados[conjunto]]


async def avaliar(casos: list[tuple[str, str]], roteador: Roteador) -> Resultado:
    r = Resultado()
    for texto, esperada in casos:
        obtida = await roteador(texto)
        r.n += 1
        r.matriz[(esperada, obtida)] += 1
        if obtida == esperada:
            r.certos += 1
        else:
            r.erros.append((texto, esperada, obtida))
    return r


def precisao_cobertura(casos: list[tuple[str, str]]) -> tuple[float, float]:
    """Precisão das regras quando disparam e fração das mensagens em que alguma dispara."""
    decididas = [(rotear_por_regras(t), e) for t, e in casos]
    decididas = [(o, e) for o, e in decididas if o is not None]
    cobertura = len(decididas) / len(casos) if casos else 0.0
    precisao = sum(o == e for o, e in decididas) / len(decididas) if decididas else 1.0
    return precisao, cobertura


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _matriz(r: Resultado) -> list[str]:
    linhas = [
        "| Esperada \\ Obtida | " + " | ".join(ROTAS) + " | Acerto |",
        "|---" * (len(ROTAS) + 2) + "|",
    ]
    for e in ROTAS:
        total = sum(r.matriz[(e, o)] for o in ROTAS)
        pct = _pct(r.matriz[(e, e)] / total) if total else "-"
        linhas.append(
            f"| {e} | " + " | ".join(str(r.matriz[(e, o)]) for o in ROTAS) + f" | {pct} |"
        )
    return linhas


async def principal_async(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Eval do roteador")
    ap.add_argument("--provider", choices=["claude", "groq", "ollama"])
    ap.add_argument("--modelo")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--min-precisao-regras", type=float, default=0.0)
    ap.add_argument("--saida", default=str(PASTA / "resultados"))
    a = ap.parse_args(argv)

    conjuntos = {"teste": carregar("teste"), "casos": carregar("casos")}

    async def so_regras(texto: str) -> str:
        return rotear(texto)

    roteadores: dict[str, Roteador] = {"Só regras": so_regras}
    if a.provider:
        cadeia = CadeiaLLM([provedor_de(a.provider, a.modelo, a.timeout)])

        async def hibrido(texto: str) -> str:
            return await rotear_hibrido(cadeia, texto)

        roteadores[f"Regras + IA ({a.provider})"] = hibrido

    resultados = {
        (nome, c): await avaliar(casos, fn)
        for nome, fn in roteadores.items()
        for c, casos in conjuntos.items()
    }
    precisao, cobertura = precisao_cobertura(conjuntos["teste"] + conjuntos["casos"])
    md = [
        f"# Eval do roteador em {date.today().isoformat()}",
        "",
        f"Conjunto de teste: {len(conjuntos['teste'])} mensagens escritas depois das regras. "
        f"Conjunto que guiou as regras: {len(conjuntos['casos'])} mensagens.",
        "",
        "| Roteador | Acerto no teste | Acerto no conjunto que guiou as regras |",
        "|---|---|---|",
    ]
    for nome in roteadores:
        md.append(
            f"| {nome} | **{_pct(resultados[(nome, 'teste')].acerto)}** | "
            f"{_pct(resultados[(nome, 'casos')].acerto)} |"
        )
    md += [
        "",
        f"Quando uma regra dispara, ela acerta **{_pct(precisao)}** das vezes; alguma regra "
        f"dispara em {_pct(cobertura)} das mensagens (os dois conjuntos juntos).",
    ]
    for nome in roteadores:
        r = resultados[(nome, "teste")]
        md += ["", f"## {nome}, conjunto de teste", ""] + _matriz(r)
        if r.erros:
            md += ["", "Erros:", ""]
            md += [f'- "{t}": esperada {e}, obtida {o}' for t, e, o in r.erros]
    if a.provider:
        md += ["", linha_de_versoes()]
    texto = "\n".join(md) + "\n"
    sufixo = f"-{a.provider}" if a.provider else ""
    destino = Path(a.saida) / f"{date.today().isoformat()}-roteamento{sufixo}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, "utf-8")
    print(texto)
    print(f"-> {destino}")
    if precisao < a.min_precisao_regras:
        print(f"Precisão das regras ({_pct(precisao)}) abaixo do mínimo")
        return 1
    return 0


def principal(argv: list[str] | None = None) -> int:
    return asyncio.run(principal_async(argv))


if __name__ == "__main__":
    sys.exit(principal())
