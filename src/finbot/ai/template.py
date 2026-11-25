"""Resumo em texto fixo, sem IA. É o que vai quando a IA falha (429, timeout, erro)."""

from datetime import date
from html import escape

from finbot.dinheiro import formatar

MAX_SEM_CATEGORIA = 20
TITULOS = {"diario": "Resumo do dia", "semanal": "Resumo da semana", "mensal": "Resumo do mês"}


def _d(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def _rotulo(periodo: dict) -> str:
    if periodo["inicio"] == periodo["ate"]:
        return _d(periodo["inicio"])
    return f"{_d(periodo['inicio'])} a {_d(periodo['ate'])}"


def _variacao(v: float | None) -> str:
    if v is None:
        return ""
    return f" ({'+' if v > 0 else ''}{v:.1f}%)".replace(".", ",")


def renderizar_template(resumo: dict) -> str:
    p = resumo["periodo"]
    linhas = [f"<b>{TITULOS[resumo['tipo']]}</b> · {_rotulo(p)}"]
    if resumo["sem_dados"]:
        linhas.append(f"Nada sincronizado para {_rotulo(p)}.")
        return "\n".join(linhas)

    if resumo["tipo"] == "mensal":
        es = resumo["entradas_saidas"]
        linhas += [
            f"Entradas: {formatar(es['entradas'])}",
            f"Saídas: {formatar(es['saidas'])}",
            f"Saldo: {formatar(es['saldo'])}",
        ]
    else:
        linhas.append(f"Total gasto: {formatar(resumo['total']['total'])}")

    if resumo["tipo"] == "diario" and resumo["maiores"]:
        linhas.append("\n<b>Maiores saídas</b>")
        linhas += [
            f"• {escape(m['estabelecimento'])}: {formatar(m['valor'])}" for m in resumo["maiores"]
        ]

    if "por_categoria" in resumo:
        cmp = {x["categoria"]: x["variacao_pct"] for x in resumo["comparacao"]["por_categoria"]}
        pc = resumo["por_categoria"]
        linhas.append("\n<b>Por categoria</b>")
        linhas += [
            f"• {escape(x['categoria'])}: {formatar(x['total'])}"
            f"{_variacao(cmp.get(x['categoria']))}"
            for x in pc["categorias"]
        ]
        if pc["sem_categoria"]:
            linhas.append(f"• Sem categoria: {formatar(pc['sem_categoria'])}")
        tot = resumo["comparacao"]
        linhas.append(
            f"Período anterior: {formatar(tot['anterior'])}{_variacao(tot['variacao_pct'])}"
        )

    if resumo.get("limites"):
        linhas.append("\n<b>Limites</b>")
        linhas += [
            f"• {escape(x['categoria'])}: {formatar(x['gasto'])} de {formatar(x['limite'])} "
            f"({x['pct']}%)"
            for x in resumo["limites"]
        ]

    if resumo["fatos"]:
        linhas.append("\n<b>Destaques</b>")
        linhas += [f"• {escape(f)}" for f in resumo["fatos"]]

    linhas += bloco_sem_categoria(resumo)
    return "\n".join(linhas)


def bloco_sem_categoria(resumo: dict) -> list[str]:
    """Lista para revisar. Montada pelo código, nunca pela IA (tem estabelecimentos)."""
    if not resumo.get("sem_categoria_lista"):
        return []
    itens = resumo["sem_categoria_lista"]
    linhas = ["\n<b>Sem categoria para revisar</b>"] + [
        f"• {_d(x['data'])} {escape(x['estabelecimento'])}: {formatar(x['valor'])}"
        for x in itens[:MAX_SEM_CATEGORIA]
    ]
    if len(itens) > MAX_SEM_CATEGORIA:
        # o Telegram corta mensagens acima de 4096 caracteres
        linhas.append(
            f"… e mais {len(itens) - MAX_SEM_CATEGORIA}. Veja e categorize em /categorias."
        )
    return linhas
