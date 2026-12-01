"""Confere se os prompts batem com o registro em evals/prompts.json.

Uso:
  python -m evals.prompts              # sai com código 1 se algum prompt mudou
  python -m evals.prompts --atualizar  # grava as versões atuais (depois de rodar os evals)
"""

import argparse
import json
import sys
from pathlib import Path

from finbot.ai.prompts import versoes

REGISTRO = Path(__file__).parent / "prompts.json"


def registradas(caminho: Path = REGISTRO) -> dict[str, str]:
    return json.loads(caminho.read_text("utf-8")) if caminho.exists() else {}


def diferencas(atuais: dict[str, str], registro: dict[str, str]) -> list[str]:
    nomes = sorted(set(atuais) | set(registro))
    return [
        f"{n}: registrado {registro.get(n, '-')}, atual {atuais.get(n, '-')}"
        for n in nomes
        if atuais.get(n) != registro.get(n)
    ]


def principal(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Versões dos prompts")
    ap.add_argument("--atualizar", action="store_true")
    a = ap.parse_args(argv)
    atuais = versoes()
    if a.atualizar:
        REGISTRO.write_text(json.dumps(atuais, indent=2, sort_keys=True) + "\n", "utf-8")
        print(f"-> {REGISTRO}")
        return 0
    difs = diferencas(atuais, registradas())
    for d in difs:
        print(d)
    return 1 if difs else 0


if __name__ == "__main__":
    sys.exit(principal())
