"""Ferramentas que a IA pode chamar.

Na rota de gastos, cada uma executa uma consulta do motor (SQL, só leitura). Na rota de
planejamento, só existem ferramentas que PROPÕEM uma ação para a fila de aprovação.
"""

import math
from datetime import date
from inspect import signature

from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.acoes import AcaoInvalida, propor_categoria, propor_limite
from finbot.ai.provider import ChamadaFerramenta, Ferramenta
from finbot.db.models import AcaoPendente, Categoria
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


def _categoria_schema(sessao: Session) -> dict:
    nomes = list(sessao.scalars(select(Categoria.nome).order_by(Categoria.nome)))
    categoria: dict = {"type": "string", "description": "Nome exato de uma categoria do usuário."}
    if nomes:
        categoria["enum"] = nomes
    return categoria


_ESTABELECIMENTO = {"type": "string", "description": "Nome do lugar, ex.: uber, ifood."}


def _objeto(props: dict, obrigatorios: list[str]) -> dict:
    return {
        "type": "object",
        "properties": props,
        "required": obrigatorios,
        "additionalProperties": False,
    }


def ferramentas_de_proposta(sessao: Session) -> list[Ferramenta]:
    """Rota de planejamento: a IA só PROPÕE; nada muda antes de o usuário confirmar."""
    categoria = _categoria_schema(sessao)
    return [
        Ferramenta(
            "propor_limite",
            "Propõe definir ou mudar o limite mensal de uma categoria. Só vale depois que o "
            "usuário confirmar.",
            _objeto(
                {
                    "categoria": categoria,
                    "valor_reais": {
                        "type": "number",
                        "exclusiveMinimum": 0,
                        "description": "Valor em reais, como o usuário escreveu (ex.: 900).",
                    },
                },
                ["categoria", "valor_reais"],
            ),
        ),
        Ferramenta(
            "propor_categoria",
            "Propõe colocar um lugar (estabelecimento) numa categoria, para os gastos sem "
            "categoria e as próximas compras. Só vale depois que o usuário confirmar.",
            _objeto(
                {"estabelecimento": _ESTABELECIMENTO, "categoria": categoria},
                ["estabelecimento", "categoria"],
            ),
        ),
    ]


def ferramentas_para(sessao: Session, rota: str = "gastos") -> list[Ferramenta]:
    """Ferramentas da rota: consultas (só leitura) em gastos, propostas em planejamento."""
    if rota == "planejamento":
        return ferramentas_de_proposta(sessao) + _controle()
    props = {
        "periodo_id": _periodo_schema(),
        "categoria": _categoria_schema(sessao),
        "estabelecimento": _ESTABELECIMENTO,
        "n": {"type": "integer", "minimum": 1, "maximum": 20},
    }
    lista = []
    for nome, (fn, descricao) in CONSULTAS.items():
        params = [p for p in signature(fn).parameters if p not in ("sessao", "hoje")]
        lista.append(
            Ferramenta(
                nome,
                descricao,
                _objeto({p: props[p] for p in params}, ["periodo_id"]),
            )
        )
    return lista + _controle()


def _controle() -> list[Ferramenta]:
    return [
        Ferramenta(
            "pedir_esclarecimento",
            "Use quando o pedido for ambíguo (período, categoria, lugar ou valor indefinidos).",
            _objeto({"pergunta": {"type": "string"}}, ["pergunta"]),
        ),
        Ferramenta(
            "fora_do_escopo",
            "Use para pedidos de conselho financeiro (investir, cortar gastos, o que fazer) "
            "ou qualquer coisa que não seja consultar os gastos registrados.",
            _objeto({"motivo": {"type": "string", "enum": ["conselho", "outro"]}}, ["motivo"]),
        ),
    ]


PROPOSTAS = {"propor_limite", "propor_categoria"}


def propor_de_chamada(
    sessao: Session, chamada: ChamadaFerramenta, origem: str = "ia"
) -> AcaoPendente | dict:
    """Valida a proposta da IA e põe na fila. Erro volta como dict para a IA corrigir."""
    a = chamada.argumentos
    try:
        if chamada.nome == "propor_limite":
            valor = a.get("valor_reais")
            # JSON aceita NaN e Infinity: round() quebraria com eles.
            if (
                isinstance(valor, bool)
                or not isinstance(valor, int | float)
                or not math.isfinite(valor)
            ):
                return {"erro": "valor_invalido"}
            if not isinstance(a.get("categoria"), str):
                return {"erro": "argumentos_invalidos"}
            return propor_limite(sessao, a["categoria"], round(valor * 100), origem=origem)
        if chamada.nome == "propor_categoria":
            if not all(isinstance(a.get(k), str) for k in ("estabelecimento", "categoria")):
                return {"erro": "argumentos_invalidos"}
            return propor_categoria(sessao, a["estabelecimento"], a["categoria"], origem=origem)
    except AcaoInvalida as e:
        return {"erro": str(e)}
    return {"erro": "ferramenta_desconhecida"}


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
