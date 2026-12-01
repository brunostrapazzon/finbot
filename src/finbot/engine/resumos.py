"""Monta o conteúdo de cada resumo (spec §8) como estrutura. A IA só redige a partir disto."""

from datetime import date
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from finbot.db.models import Transacao
from finbot.db.session import get_config
from finbot.dinheiro import formatar
from finbot.engine import consultas as c
from finbot.ml.anomalias import fora_do_padrao

TipoResumo = Literal["diario", "semanal", "mensal"]
PERIODO_DO_RESUMO = {"diario": "ontem", "semanal": "semana_anterior", "mensal": "mes_anterior"}
NOME_ANTERIOR = {
    "diario": "ao dia anterior",
    "semanal": "à semana anterior",
    "mensal": "ao mês anterior",
}
# Variação por categoria a partir da qual o resumo cita o fato.
VARIACAO_RELEVANTE_PCT = 20


def _qtd_transacoes(sessao: Session, periodo: dict) -> int:
    return sessao.scalar(  # type: ignore[return-value]  # count() nunca e None
        select(func.count()).where(
            Transacao.data >= date.fromisoformat(periodo["inicio"]),
            Transacao.data <= date.fromisoformat(periodo["ate"]),
            Transacao.suspeita_de.is_(None),
        )
    )


def _sem_categoria(sessao: Session, periodo: dict) -> list[dict]:
    linhas = sessao.execute(
        select(Transacao.data, Transacao.estabelecimento, Transacao.valor)
        .where(
            Transacao.data >= date.fromisoformat(periodo["inicio"]),
            Transacao.data <= date.fromisoformat(periodo["ate"]),
            Transacao.suspeita_de.is_(None),
            Transacao.tipo == "gasto",
            Transacao.categoria_id.is_(None),
        )
        .order_by(Transacao.data)
    ).all()
    return [{"data": d.isoformat(), "estabelecimento": e, "valor": -v} for d, e, v in linhas]


def fato_limite(lim: dict) -> str:
    base = (
        f"{lim['categoria']}: {formatar(lim['gasto'])} de {formatar(lim['limite'])} ({lim['pct']}%)"
    )
    d = lim["dias_restantes"]
    if d <= 0:
        return base + "."
    return base + f" com {d} {'dia' if d == 1 else 'dias'} para acabar o mês."


def fato_meta(m: dict) -> str:
    nome = f"Meta '{m['descricao']}'"
    if m["tipo"] == "economia":
        return f"{nome}: atingida." if m["atingida"] else f"{nome}: faltam {formatar(m['faltam'])}."
    valores = f"({formatar(m['atual'])} de {formatar(m['valor'])})"
    return f"{nome}: {'dentro do valor' if m['atingida'] else 'passou do valor'} {valores}."


def fato_fora_do_padrao(a: dict) -> str:
    # Nome de pessoa não entra no fato: os fatos vão como texto para a IA e para o template.
    nome = "Pix ou TED para pessoa" if a["pessoa"] else a["estabelecimento"][:40]
    return (
        f"Fora do padrão: {nome}, {formatar(a['valor'])} (referência {formatar(a['referencia'])})."
    )


def _fora_do_padrao(sessao: Session, periodo: dict) -> list[dict]:
    inicio = date.fromisoformat(periodo["inicio"])
    fim = date.fromordinal(date.fromisoformat(periodo["ate"]).toordinal() + 1)
    return [{k: v for k, v in a.items() if k != "id"} for a in fora_do_padrao(sessao, inicio, fim)]


def _fatos_variacao(comparacao: dict, tipo: TipoResumo) -> list[str]:
    fatos = []
    for x in comparacao["por_categoria"]:
        v = x["variacao_pct"]
        if v is not None and abs(v) >= VARIACAO_RELEVANTE_PCT:
            verbo = "subiu" if v > 0 else "caiu"
            fatos.append(
                f"{x['categoria']} {verbo} {abs(round(v))}% em relação {NOME_ANTERIOR[tipo]}."
            )
    return fatos


def montar_resumo(
    sessao: Session, tipo: TipoResumo, hoje: date, periodo_id: str | None = None
) -> dict:
    """Sem periodo_id, cobre o último período fechado (ontem, semana/mês anterior)."""
    pid = periodo_id or PERIODO_DO_RESUMO[tipo]
    alerta_pct = get_config(sessao).alerta_pct
    total = c.gasto_total(sessao, pid, hoje)
    periodo = total["periodo"]
    limites = c.status_limites(sessao, pid, hoje)
    alertas = [lim for lim in limites if lim["pct"] >= alerta_pct]
    r: dict = {
        "tipo": tipo,
        "periodo": periodo,
        "sem_dados": _qtd_transacoes(sessao, periodo) == 0,
        "total": total,
        "alertas": alertas,
    }
    r["fora_do_padrao"] = _fora_do_padrao(sessao, periodo)
    fatos = [fato_limite(a) for a in alertas] + [
        fato_fora_do_padrao(a) for a in r["fora_do_padrao"]
    ]

    if tipo == "diario":
        r["maiores"] = c.maiores_gastos(sessao, pid, hoje, n=3)
    else:
        r["por_categoria"] = c.gasto_por_categoria(sessao, pid, hoje)
        r["comparacao"] = c.comparar_periodos(sessao, pid, hoje)
        r["limites"] = limites
        fatos += _fatos_variacao(r["comparacao"], tipo)
    if tipo == "mensal":
        r["entradas_saidas"] = c.entradas_saidas(sessao, pid, hoje)
        r["metas"] = c.status_metas(sessao, pid, hoje)
        r["sem_categoria_lista"] = _sem_categoria(sessao, periodo)
        fatos += [fato_meta(m) for m in r["metas"]]
    r["fatos"] = fatos
    return r


# Inteiros que não são dinheiro. Todo outro inteiro dos resultados é valor em centavos.
NAO_MONETARIOS = frozenset({"qtd", "pct", "dias_restantes", "dias_passados", "meses"})


def valores_em_reais(obj, chave: str = ""):
    """Cópia do resultado com cada valor em centavos escrito em reais ("R$ 4.372,58").

    É o que vai para a IA: converter centavos seria fazer conta, e a IA não faz conta.
    """
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, int):
        return obj if chave in NAO_MONETARIOS else formatar(obj)
    if isinstance(obj, dict):
        return {k: valores_em_reais(v, k) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [valores_em_reais(v, chave) for v in obj]
    return obj


def valores_monetarios(obj) -> set[str]:
    """Todo inteiro do resumo formatado como R$ (sem sinal), mais os R$ já escritos nos fatos.

    Serve para checar que um texto (template ou IA) só cita valores que o motor calculou.
    """
    achados: set[str] = set()

    def visitar(x):
        if isinstance(x, bool):
            return
        if isinstance(x, int):
            achados.add(formatar(abs(x)))
        elif isinstance(x, dict):
            for v in x.values():
                visitar(v)
        elif isinstance(x, list | tuple):
            for v in x:
                visitar(v)

    visitar(obj)
    return achados
