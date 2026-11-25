"""Ferramentas que a IA pode chamar. Cada uma executa uma consulta do motor (SQL)."""

from datetime import date
from inspect import signature

from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.ai.provider import ChamadaFerramenta, Ferramenta
from finbot.db.models import Categoria
from finbot.engine import consultas
from finbot.periodos import PADRAO_PERIODO, PERIODOS_VALIDOS

CONSULTAS = {
    "gasto_total": (consultas.gasto_total, "Total gasto no período, opcionalmente filtrado."),
    "gasto_por_categoria": (consultas.gasto_por_categoria, "Gasto de cada categoria no período."),
    "comparar_periodos": (
        consultas.comparar_periodos,
        "Compara o período com o anterior (total e por categoria), com variação %.",
    ),
    "status_limites": (
        consultas.status_limites,
        "Gasto de cada categoria contra o limite mensal definido pelo usuário.",
    ),
    "status_metas": (consultas.status_metas, "Progresso das metas definidas pelo usuário."),
    "maiores_gastos": (consultas.maiores_gastos, "Maiores gastos individuais do período."),
    "entradas_saidas": (consultas.entradas_saidas, "Entradas, saídas e saldo do período."),
}
CONTROLE = {"pedir_esclarecimento", "fora_do_escopo"}


def _periodo_schema() -> dict:
    fixos = "|".join(PERIODOS_VALIDOS)
    extras = PADRAO_PERIODO.removeprefix("^(").removesuffix(")$")
    return {
        "type": "string",
        "pattern": f"^({fixos}|{extras})$",
        "description": (
            "Identificador do período. Fixos: " + ", ".join(PERIODOS_VALIDOS) + ". "
            "Mês específico: mes:AAAA-MM (ex.: mes:2026-10). "
            "Semana que contém um dia: semana:AAAA-MM-DD. Um dia: dia:AAAA-MM-DD. "
            "O mês segue o ciclo configurado pelo usuário; não calcule datas."
        ),
    }


def ferramentas_para(sessao: Session) -> list[Ferramenta]:
    nomes = list(sessao.scalars(select(Categoria.nome).order_by(Categoria.nome)))
    categoria: dict = {"type": "string", "description": "Nome exato de uma categoria do usuário."}
    if nomes:
        categoria["enum"] = nomes
    props = {
        "periodo_id": _periodo_schema(),
        "categoria": categoria,
        "estabelecimento": {"type": "string", "description": "Nome do lugar, ex.: uber, ifood."},
        "n": {"type": "integer", "minimum": 1, "maximum": 20},
    }
    lista = []
    for nome, (fn, descricao) in CONSULTAS.items():
        params = [p for p in signature(fn).parameters if p not in ("sessao", "hoje")]
        lista.append(
            Ferramenta(
                nome,
                descricao,
                {
                    "type": "object",
                    "properties": {p: props[p] for p in params},
                    "required": ["periodo_id"],
                    "additionalProperties": False,
                },
            )
        )
    lista.append(
        Ferramenta(
            "pedir_esclarecimento",
            "Use quando a pergunta for ambígua (período ou categoria indefinidos).",
            {
                "type": "object",
                "properties": {"pergunta": {"type": "string"}},
                "required": ["pergunta"],
                "additionalProperties": False,
            },
        )
    )
    lista.append(
        Ferramenta(
            "fora_do_escopo",
            "Use para pedidos de conselho financeiro (investir, cortar gastos, o que fazer) "
            "ou qualquer coisa que não seja consultar os gastos registrados.",
            {
                "type": "object",
                "properties": {"motivo": {"type": "string", "enum": ["conselho", "outro"]}},
                "required": ["motivo"],
                "additionalProperties": False,
            },
        )
    )
    return lista


def executar(sessao: Session, chamada: ChamadaFerramenta, hoje: date) -> dict:
    if chamada.nome not in CONSULTAS:
        return {"erro": "ferramenta_desconhecida"}
    fn, _ = CONSULTAS[chamada.nome]
    aceitos = set(signature(fn).parameters) - {"sessao", "hoje"}
    args = {k: v for k, v in chamada.argumentos.items() if k in aceitos and v is not None}
    if "periodo_id" not in args:
        return {"erro": "argumentos_invalidos", "faltando": ["periodo_id"]}
    # O modelo pode mandar tipos errados (lista, número): recusa em vez de quebrar.
    textos = ("periodo_id", "categoria", "estabelecimento")
    if any(k in args and not isinstance(args[k], str) for k in textos) or (
        "n" in args and (isinstance(args["n"], bool) or not isinstance(args["n"], int))
    ):
        return {"erro": "argumentos_invalidos"}
    try:
        resultado = fn(sessao, hoje=hoje, **args)
    except consultas.CategoriaInexistente as e:
        return {"erro": "categoria_inexistente", "existentes": e.existentes}
    except ValueError:
        return {"erro": "periodo_invalido", "validos": PERIODOS_VALIDOS + ["mes:AAAA-MM"]}
    except TypeError:
        return {"erro": "argumentos_invalidos"}
    return resultado if isinstance(resultado, dict) else {"itens": resultado}
