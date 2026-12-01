"""Avalia se a IA escolhe a ferramenta e os argumentos certos, por provedor.

Uso: python -m evals.run --provider claude|groq|ollama [--modelo X] [--min-acerto 0.8]
Grava evals/resultados/AAAA-MM-DD-<provider>.md. Sai com código 1 se o acerto de ferramenta
ficar abaixo de --min-acerto. Só a PRIMEIRA chamada de ferramenta de cada caso é avaliada.
"""

import argparse
import asyncio
import statistics
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from finbot.ai.cadeia import _provedor
from finbot.ai.conversa import SISTEMA_CONVERSA
from finbot.ai.ferramentas import ferramentas_para
from finbot.ai.prompts import linha_de_versoes
from finbot.ai.provider import ChamadaFerramenta, ErroProvedor
from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.periodos import Ciclo, resolver
from finbot.seed import popular

PASTA = Path(__file__).parent
CONTROLE = {"fora_do_escopo", "pedir_esclarecimento"}
OPCIONAIS = {"n"}
CICLO_SEED = Ciclo("calendario", 1, 0)


@dataclass
class Caso:
    id: str
    pergunta: str
    hoje: date
    esperado: dict


@dataclass
class ResultadoCaso:
    id: str
    ferramenta_ok: bool
    argumentos_ok: bool
    obtido: str | None
    latencia_ms: int | None
    erro: str | None


class EvalSettings(BaseSettings):
    """Só as chaves de IA (sem Telegram), lidas do .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-opus-5-5"
    groq_api_key: SecretStr | None = None
    groq_model: str | None = None
    ollama_url: str = "http://localhost:11434/v1"
    ollama_model: str | None = None


def carregar_casos(caminho: Path = PASTA / "casos.yaml") -> list[Caso]:
    dados = yaml.safe_load(caminho.read_text("utf-8"))
    hoje = dados["hoje"] if isinstance(dados["hoje"], date) else date.fromisoformat(dados["hoje"])
    return [
        Caso(c["id"], c["pergunta"], c.get("hoje", hoje), c["esperado"]) for c in dados["casos"]
    ]


def _normalizar(nome: str, args: dict, hoje: date) -> dict:
    saida = {}
    for k, v in args.items():
        if v is None or k in OPCIONAIS:
            continue
        if k == "periodo_id":
            try:
                v = resolver(str(v), hoje, CICLO_SEED).periodo_id
            except ValueError:
                v = f"invalido:{v}"
        elif isinstance(v, str):
            v = v.strip().lower()
        saida[k] = v
    return saida


def comparar(esperado: dict, obtido: ChamadaFerramenta | None, hoje: date) -> tuple[bool, bool]:
    if obtido is None or obtido.nome != esperado["ferramenta"]:
        return False, False
    if obtido.nome in CONTROLE:
        return True, True
    return True, _normalizar(obtido.nome, obtido.argumentos, hoje) == _normalizar(
        obtido.nome, esperado.get("argumentos") or {}, hoje
    )


async def rodar(casos: list[Caso], provedor, sessao) -> list[ResultadoCaso]:
    ferramentas = ferramentas_para(sessao)
    resultados = []
    for c in casos:
        sistema = SISTEMA_CONVERSA.format(hoje=c.hoje.isoformat())
        try:
            r = await provedor.gerar(
                sistema, [{"role": "user", "content": c.pergunta}], ferramentas
            )
        except ErroProvedor as e:
            resultados.append(ResultadoCaso(c.id, False, False, None, None, e.motivo))
            continue
        primeira = r.chamadas[0] if r.chamadas else None
        f_ok, a_ok = comparar(c.esperado, primeira, c.hoje)
        resultados.append(
            ResultadoCaso(
                c.id, f_ok, a_ok, primeira.nome if primeira else None, r.latencia_ms, None
            )
        )
    return resultados


def _p95(valores: list[int]) -> float:
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    return float(ordenados[min(len(ordenados) - 1, round(0.95 * (len(ordenados) - 1)))])


def metricas(res: list[ResultadoCaso], casos: list[Caso]) -> dict:
    n = len(res) or 1
    por_id = {c.id: c for c in casos}
    recusas = [r for r in res if por_id[r.id].esperado["ferramenta"] in CONTROLE]
    lat = [r.latencia_ms for r in res if r.latencia_ms is not None]
    return {
        "casos": len(res),
        "acerto_ferramenta": sum(r.ferramenta_ok for r in res) / n,
        "acerto_argumentos": sum(r.argumentos_ok for r in res) / n,
        "recusas_corretas": (sum(r.ferramenta_ok for r in recusas) / len(recusas))
        if recusas
        else 0.0,
        "latencia_media_ms": statistics.fmean(lat) if lat else 0.0,
        "latencia_p95_ms": _p95(lat),
        "taxa_erro": sum(r.erro is not None for r in res) / n,
        "taxa_429": sum(r.erro == "cota" for r in res) / n,
    }


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def tabela_markdown(
    provedor: str, modelo: str | None, m: dict, res: list[ResultadoCaso], casos: list[Caso]
) -> str:
    esperado = {c.id: c.esperado["ferramenta"] for c in casos}
    linhas = [
        f"# Evals: {provedor} ({modelo or 'padrão'}) em {date.today().isoformat()}",
        "",
        f"{m['casos']} casos contra a base fictícia.",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Ferramenta certa | {_pct(m['acerto_ferramenta'])} |",
        f"| Argumentos certos | {_pct(m['acerto_argumentos'])} |",
        f"| Recusas corretas (conselho / ambíguo) | {_pct(m['recusas_corretas'])} |",
        f"| Latência média | {m['latencia_media_ms']:.0f} ms |",
        f"| Latência p95 | {m['latencia_p95_ms']:.0f} ms |",
        f"| Erros / 429 | {_pct(m['taxa_erro'])} / {_pct(m['taxa_429'])} |",
        "",
        "| Caso | Esperado | Obtido | Ferramenta | Argumentos |",
        "|---|---|---|---|---|",
    ]
    for r in res:
        obtido = r.obtido or (f"erro: {r.erro}" if r.erro else "nenhuma")
        linhas.append(
            f"| {r.id} | {esperado[r.id]} | {obtido} | {'✅' if r.ferramenta_ok else '❌'} "
            f"| {'✅' if r.argumentos_ok else '❌'} |"
        )
    linhas += ["", linha_de_versoes()]
    return "\n".join(linhas) + "\n"


def provedor_de(nome: str, modelo: str | None, timeout: float):
    s = EvalSettings()
    if modelo:
        campo = {"claude": "claude_model", "groq": "groq_model", "ollama": "ollama_model"}[nome]
        setattr(s, campo, modelo)
    p = _provedor(nome, s, timeout=timeout)
    if p is None:
        raise SystemExit(f"Provedor {nome} sem key/modelo configurado no .env.")
    return p


async def principal(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--provider", required=True, choices=["claude", "groq", "ollama"])
    ap.add_argument("--modelo")
    ap.add_argument("--min-acerto", type=float, default=0.8)
    ap.add_argument("--saida", default=str(PASTA / "resultados"))
    ap.add_argument(
        "--timeout", type=float, default=120.0, help="segundos por pergunta (modelo local é lento)"
    )
    a = ap.parse_args(argv)

    casos = carregar_casos()
    provedor = provedor_de(a.provider, a.modelo, a.timeout)
    engine = criar_engine("sqlite:///:memory:")
    init_db(engine)
    with sessionmaker_para(engine)() as s:
        popular(s, casos[0].hoje)
        res = await rodar(casos, provedor, s)
    m = metricas(res, casos)
    destino = Path(a.saida) / f"{date.today().isoformat()}-{a.provider}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        tabela_markdown(a.provider, getattr(provedor, "modelo", a.modelo), m, res, casos), "utf-8"
    )
    print(
        f"{a.provider}: ferramenta {_pct(m['acerto_ferramenta'])}, "
        f"argumentos {_pct(m['acerto_argumentos'])} -> {destino}"
    )
    return 1 if m["acerto_ferramenta"] < a.min_acerto else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(principal()))
