"""Consultas determinísticas sobre as transações. Também são as ferramentas da IA.

Regras de soma (spec §9):
- gasto = transações `gasto` menos receitas com categoria (estornos) da mesma categoria;
- pagamento de fatura, transferência interna e possíveis duplicadas (suspeita_de) ficam fora;
- receitas sem categoria são entradas.
Todo valor é em centavos; gastos são devolvidos como número positivo.
"""

from datetime import date, timedelta

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from finbot.db.models import Categoria, Meta, Transacao
from finbot.db.session import get_config
from finbot.ingest.classificar import normalizar_estabelecimento
from finbot.periodos import Intervalo, anterior, ciclo_de, dias_restantes, resolver


class CategoriaInexistente(Exception):
    def __init__(self, nome: str, existentes: list[str]):
        super().__init__(f"categoria inexistente: {nome}")
        self.nome = nome
        self.existentes = existentes


def _intervalo(sessao: Session, periodo_id: str, hoje: date) -> Intervalo:
    return resolver(periodo_id, hoje, ciclo_de(get_config(sessao)))


def _periodo(iv: Intervalo) -> dict:
    return {
        "id": iv.periodo_id,
        "inicio": iv.inicio.isoformat(),
        "ate": (iv.fim - timedelta(days=1)).isoformat(),
    }


def buscar_categoria(sessao: Session, nome: str) -> Categoria:
    cat = sessao.scalar(select(Categoria).where(func.lower(Categoria.nome) == nome.strip().lower()))
    if cat is None:
        existentes = sorted(sessao.scalars(select(Categoria.nome)).all())
        raise CategoriaInexistente(nome, existentes)
    return cat


def _no_periodo(iv: Intervalo):
    return and_(
        Transacao.data >= iv.inicio,
        Transacao.data < iv.fim,
        Transacao.suspeita_de.is_(None),
    )


_CONTA_COMO_GASTO = or_(
    Transacao.tipo == "gasto",
    and_(Transacao.tipo == "receita", Transacao.categoria_id.is_not(None)),
)
# soma líquida positiva: gastos (negativos) e estornos (positivos) com sinal invertido
_LIQUIDO = func.coalesce(func.sum(-Transacao.valor), 0)


def _soma_gasto(sessao: Session, iv: Intervalo, *filtros) -> int:
    q: Select = select(_LIQUIDO).where(_no_periodo(iv), _CONTA_COMO_GASTO, *filtros)
    return int(sessao.scalar(q))


def gasto_total(
    sessao: Session,
    periodo_id: str,
    hoje: date,
    categoria: str | None = None,
    estabelecimento: str | None = None,
) -> dict:
    iv = _intervalo(sessao, periodo_id, hoje)
    filtros = []
    if categoria:
        filtros.append(Transacao.categoria_id == buscar_categoria(sessao, categoria).id)
    if estabelecimento:
        alvo = normalizar_estabelecimento(estabelecimento)
        filtros.append(Transacao.estabelecimento.contains(alvo))
    qtd = sessao.scalar(
        select(func.count()).where(_no_periodo(iv), Transacao.tipo == "gasto", *filtros)
    )
    return {"periodo": _periodo(iv), "total": _soma_gasto(sessao, iv, *filtros), "qtd": qtd}


def _por_categoria(sessao: Session, iv: Intervalo) -> tuple[dict[str, int], int]:
    linhas = sessao.execute(
        select(Categoria.nome, _LIQUIDO)
        .join(Categoria, Categoria.id == Transacao.categoria_id)
        .where(_no_periodo(iv), _CONTA_COMO_GASTO)
        .group_by(Categoria.nome)
    ).all()
    sem = _soma_gasto(sessao, iv, Transacao.categoria_id.is_(None))
    return {nome: int(total) for nome, total in linhas}, sem


def gasto_por_categoria(sessao: Session, periodo_id: str, hoje: date) -> dict:
    iv = _intervalo(sessao, periodo_id, hoje)
    totais, sem = _por_categoria(sessao, iv)
    cats = [
        {"categoria": n, "total": t}
        for n, t in sorted(totais.items(), key=lambda x: (-x[1], x[0]))
        if t > 0
    ]
    return {"periodo": _periodo(iv), "categorias": cats, "sem_categoria": sem}


def _variacao(atual: int, ant: int) -> float | None:
    return None if ant == 0 else round((atual - ant) * 100 / ant, 1)


def comparar_periodos(
    sessao: Session, periodo_id: str, hoje: date, categoria: str | None = None
) -> dict:
    iv = _intervalo(sessao, periodo_id, hoje)
    iv_ant = anterior(iv, ciclo_de(get_config(sessao)))
    filtros = []
    if categoria:
        filtros.append(Transacao.categoria_id == buscar_categoria(sessao, categoria).id)
    atual, ant = _soma_gasto(sessao, iv, *filtros), _soma_gasto(sessao, iv_ant, *filtros)
    cat_atual, _ = _por_categoria(sessao, iv)
    cat_ant, _ = _por_categoria(sessao, iv_ant)
    nomes = sorted(set(cat_atual) | set(cat_ant))
    if categoria:
        nomes = [n for n in nomes if n.lower() == categoria.strip().lower()]
    por = [
        {
            "categoria": n,
            "atual": cat_atual.get(n, 0),
            "anterior": cat_ant.get(n, 0),
            "variacao_pct": _variacao(cat_atual.get(n, 0), cat_ant.get(n, 0)),
        }
        for n in nomes
    ]
    return {
        "periodo": _periodo(iv),
        "periodo_anterior": _periodo(iv_ant),
        "atual": atual,
        "anterior": ant,
        "variacao_pct": _variacao(atual, ant),
        "por_categoria": por,
    }


def _mes_do_periodo(sessao: Session, periodo_id: str, hoje: date) -> Intervalo:
    """Limites e metas são mensais: usa o ciclo mensal que contém o início do período."""
    iv = _intervalo(sessao, periodo_id, hoje)
    if iv.periodo_id.startswith("mes:"):
        return iv
    return resolver("mes_atual", iv.inicio, ciclo_de(get_config(sessao)))


def status_limites(sessao: Session, periodo_id: str, hoje: date) -> list[dict]:
    iv = _mes_do_periodo(sessao, periodo_id, hoje)
    totais, _ = _por_categoria(sessao, iv)
    cats = sessao.scalars(
        select(Categoria)
        .where(Categoria.limite_mensal.is_not(None), Categoria.ativa.is_(True))
        .order_by(Categoria.id)
    ).all()
    resultado = []
    for cat in cats:
        limite = cat.limite_mensal or 0  # a consulta ja filtra limite nao nulo
        gasto = max(0, totais.get(cat.nome, 0))
        resultado.append(
            {
                "categoria": cat.nome,
                "gasto": gasto,
                "limite": cat.limite_mensal,
                "pct": gasto * 100 // limite if limite else 0,
                "dias_restantes": dias_restantes(iv, hoje),
            }
        )
    return resultado


def entradas_saidas(sessao: Session, periodo_id: str, hoje: date) -> dict:
    iv = _intervalo(sessao, periodo_id, hoje)
    return _entradas_saidas(sessao, iv)


def saldo_intervalo(sessao: Session, inicio: date, fim: date) -> int:
    """Entradas menos saídas em [inicio, fim), com as mesmas regras de soma dos resumos."""
    return _entradas_saidas(sessao, Intervalo(inicio, fim, "intervalo"))["saldo"]


def _entradas_saidas(sessao: Session, iv: Intervalo) -> dict:
    entradas = sessao.scalar(
        select(func.coalesce(func.sum(Transacao.valor), 0)).where(
            _no_periodo(iv), Transacao.tipo == "receita", Transacao.categoria_id.is_(None)
        )
    )
    entradas = int(entradas or 0)
    saidas = _soma_gasto(sessao, iv)
    return {"entradas": entradas, "saidas": saidas, "saldo": entradas - saidas}


def status_metas(sessao: Session, periodo_id: str, hoje: date) -> list[dict]:
    iv = _mes_do_periodo(sessao, periodo_id, hoje)
    resultado = []
    for meta in sessao.scalars(select(Meta).order_by(Meta.id)).all():
        if meta.tipo == "economia":
            atual = _entradas_saidas(sessao, iv)["saldo"]
            faltam, atingida = max(0, meta.valor - atual), atual >= meta.valor
        else:  # gasto_maximo
            filtros = []
            if meta.categoria_id is not None:
                filtros.append(Transacao.categoria_id == meta.categoria_id)
            atual = _soma_gasto(sessao, iv, *filtros)
            faltam, atingida = max(0, meta.valor - atual), atual <= meta.valor
        resultado.append(
            {
                "descricao": meta.descricao,
                "tipo": meta.tipo,
                "valor": meta.valor,
                "atual": atual,
                "faltam": faltam,
                "atingida": atingida,
            }
        )
    return resultado


def maiores_gastos(sessao: Session, periodo_id: str, hoje: date, n: int = 5) -> list[dict]:
    iv = _intervalo(sessao, periodo_id, hoje)
    linhas = sessao.execute(
        select(
            Transacao.data,
            Transacao.estabelecimento,
            Transacao.valor,
            Categoria.nome,
            Transacao.pessoa,
        )
        .outerjoin(Categoria, Categoria.id == Transacao.categoria_id)
        .where(_no_periodo(iv), Transacao.tipo == "gasto")
        .order_by(Transacao.valor, Transacao.data)
        .limit(max(1, min(n, 20)))
    ).all()
    return [
        {
            "data": d.isoformat(),
            "estabelecimento": e,
            "valor": -v,
            "categoria": c,
            # nome de pessoa: a camada de IA troca por um apelido antes de enviar
            "pessoa": pessoa,
        }
        for d, e, v, c, pessoa in linhas
    ]
