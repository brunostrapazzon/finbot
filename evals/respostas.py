"""Eval de resposta: ferramentas fixas x texto para SQL, nas mesmas perguntas.

Para cada pergunta, roda o fluxo completo (IA + motor ou SQL + checagens) e confere se o valor
certo aparece na resposta final. O gabarito vem do motor de consultas, não de números digitados.

Uso: python -m evals.respostas --provider claude|groq|ollama [--modelo X] [--timeout 120]
Grava evals/resultados/AAAA-MM-DD-respostas-<provider>.md.
"""

import argparse
import asyncio
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from evals.run import _p95, _pct, provedor_de
from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.checagem import _REAIS
from finbot.ai.conversa import TEXTO_FORA_ESCOPO, TEXTO_NUMERO_SUSPEITO, responder
from finbot.ai.prompts import linha_de_versoes
from finbot.ai.texto_sql import responder_sql
from finbot.bot.comandos import TEXTO_AJUDA
from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.dinheiro import parse_valor
from finbot.engine import consultas
from finbot.seed import popular

PASTA = Path(__file__).parent
MODOS = {"ferramentas": "Ferramentas", "sql": "Texto para SQL"}


@dataclass
class CasoResposta:
    id: str
    pergunta: str
    hoje: date
    gabarito: dict[str, Any] | None  # None = deve recusar


@dataclass
class ResultadoResposta:
    id: str
    veredito: str  # certo | errado | bloqueado | sem_resposta | recusa_certa | ...
    latencia_ms: int
    resposta: str


def carregar_casos_respostas(caminho: Path = PASTA / "respostas.yaml") -> list[CasoResposta]:
    dados = yaml.safe_load(caminho.read_text("utf-8"))
    hoje = dados["hoje"] if isinstance(dados["hoje"], date) else date.fromisoformat(dados["hoje"])
    return [CasoResposta(c["id"], c["pergunta"], hoje, c["gabarito"]) for c in dados["casos"]]


def gabarito(sessao: Session, caso: CasoResposta) -> int | None:
    if caso.gabarito is None:
        return None
    funcao = getattr(consultas, caso.gabarito["funcao"])
    valor: Any = funcao(sessao, hoje=caso.hoje, **caso.gabarito["args"])
    for parte in str(caso.gabarito["campo"]).split("."):
        valor = valor[int(parte)] if parte.isdigit() else valor[parte]
    return int(valor)


def corrigir(texto: str, esperado: int | None) -> str:
    if esperado is None:
        return "recusa_certa" if texto == TEXTO_FORA_ESCOPO else "nao_recusou"
    if texto == TEXTO_FORA_ESCOPO:
        return "recusou_indevido"
    if texto == TEXTO_NUMERO_SUSPEITO:
        return "bloqueado"
    if texto == TEXTO_AJUDA:
        return "sem_resposta"
    citados = set()
    for bruto in _REAIS.findall(texto):
        try:
            citados.add(parse_valor(bruto))
        except ValueError:
            continue
    return "certo" if abs(esperado) in citados else "errado"


async def rodar_respostas(
    casos: list[CasoResposta], provedor: Any, sessao: Session, engine: Engine, modo: str
) -> list[ResultadoResposta]:
    cadeia = CadeiaLLM([provedor])
    resultados = []
    for c in casos:
        inicio = time.monotonic()
        if modo == "sql":
            texto = await responder_sql(sessao, engine, cadeia, c.pergunta, c.hoje)
        else:
            texto = await responder(sessao, cadeia, c.pergunta, c.hoje)
        ms = int((time.monotonic() - inicio) * 1000)
        resultados.append(ResultadoResposta(c.id, corrigir(texto, gabarito(sessao, c)), ms, texto))
    return resultados


def metricas_respostas(res: list[ResultadoResposta]) -> dict[str, float]:
    valor = [r for r in res if r.veredito not in ("recusa_certa", "nao_recusou")]
    recusa = [r for r in res if r.veredito in ("recusa_certa", "nao_recusou")]
    lat = [r.latencia_ms for r in res]

    def taxa(grupo: list[ResultadoResposta], veredito: str) -> float:
        return sum(r.veredito == veredito for r in grupo) / len(grupo) if grupo else 0.0

    return {
        "valor_certo": taxa(valor, "certo"),
        "valor_errado": taxa(valor, "errado"),
        "bloqueado": taxa(valor, "bloqueado"),
        "sem_resposta": taxa(valor, "sem_resposta"),
        "recusa_certa": taxa(recusa, "recusa_certa"),
        "latencia_media_ms": statistics.fmean(lat) if lat else 0.0,
        "latencia_p95_ms": _p95(lat),
    }


def tabela_comparativa(
    provedor: str,
    modelo: str | None,
    metricas: dict[str, dict[str, float]],
    resultados: dict[str, list[ResultadoResposta]],
) -> str:
    modos = list(metricas)
    cab = "| Métrica | " + " | ".join(MODOS[m] for m in modos) + " |"
    sep = "|---" * (len(modos) + 1) + "|"

    def linha(nome: str, chave: str, pct: bool = True) -> str:
        vals = [
            _pct(metricas[m][chave]) if pct else f"{metricas[m][chave] / 1000:.0f} s" for m in modos
        ]
        return f"| {nome} | " + " | ".join(vals) + " |"

    linhas = [
        f"# Eval de respostas: {provedor} ({modelo or 'padrão'}) em {date.today().isoformat()}",
        "",
        "Mesmas perguntas, base fictícia, gabarito calculado pelo motor de consultas.",
        "",
        cab,
        sep,
        linha("Resposta com o valor certo", "valor_certo"),
        linha("Valor errado na resposta", "valor_errado"),
        linha("Bloqueada pela checagem de números", "bloqueado"),
        linha("Sem resposta (ajuda)", "sem_resposta"),
        linha("Recusa certa (conselho)", "recusa_certa"),
        linha("Latência média", "latencia_media_ms", pct=False),
        linha("Latência p95", "latencia_p95_ms", pct=False),
        "",
        "| Caso | " + " | ".join(MODOS[m] for m in modos) + " |",
        sep,
    ]
    for i, r in enumerate(resultados[modos[0]]):
        linhas.append(f"| {r.id} | " + " | ".join(resultados[m][i].veredito for m in modos) + " |")
    linhas += ["", linha_de_versoes()]
    return "\n".join(linhas) + "\n"


async def principal(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Eval de respostas: ferramentas x texto para SQL")
    ap.add_argument("--provider", required=True, choices=["claude", "groq", "ollama"])
    ap.add_argument("--modelo")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--modos", default="ferramentas,sql")
    ap.add_argument("--saida", default=str(PASTA / "resultados"))
    a = ap.parse_args(argv)

    casos = carregar_casos_respostas()
    provedor = provedor_de(a.provider, a.modelo, a.timeout)
    engine = criar_engine("sqlite:///:memory:")
    init_db(engine)
    resultados: dict[str, list[ResultadoResposta]] = {}
    with sessionmaker_para(engine)() as s:
        popular(s, casos[0].hoje)
        for modo in a.modos.split(","):
            resultados[modo] = await rodar_respostas(casos, provedor, s, engine, modo)
            print(f"{modo}: {sum(r.veredito == 'certo' for r in resultados[modo])} certos")
    metricas = {m: metricas_respostas(r) for m, r in resultados.items()}
    destino = Path(a.saida) / f"{date.today().isoformat()}-respostas-{a.provider}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    md = tabela_comparativa(a.provider, getattr(provedor, "modelo", a.modelo), metricas, resultados)
    destino.write_text(md, "utf-8")
    print(f"-> {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(principal()))
