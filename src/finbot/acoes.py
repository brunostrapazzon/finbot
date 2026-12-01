"""Fila de aprovação humana e registro de auditoria (Fase 4).

Regra do projeto: a IA nunca altera dados sozinha. Ela só PROPÕE uma ação; a proposta é
validada aqui, sem IA, e fica pendente com uma descrição em português. Só quando o usuário
aprova a ação é executada. Cada passo (proposta, aprovação, recusa, expiração, falha) vira
uma linha na auditoria: quem, quando, o quê.

Nenhuma ação move dinheiro: os tipos possíveis são só os de EXECUTORES.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from finbot.db.models import AcaoPendente, Auditoria, Categoria, Transacao
from finbot.dinheiro import formatar
from finbot.engine.consultas import CategoriaInexistente, buscar_categoria
from finbot.ingest.classificar import normalizar_estabelecimento
from finbot.ingest.regras import aplicar_categoria

VALIDADE = timedelta(hours=24)
# Teto da fila: uma injeção de prompt num cliente MCP não consegue inundar /acoes.
MAX_PENDENTES = 20
LIMITE_MAXIMO = 100_000_00  # R$ 100.000,00 por mês: acima disso é engano de digitação


class AcaoInvalida(Exception):
    """A proposta não pode entrar na fila. A mensagem explica o motivo ao usuário ou à IA."""


def _agora() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def registrar(
    sessao: Session,
    quem: str,
    acao: str,
    detalhes: dict,
    acao_id: int | None = None,
    agora: datetime | None = None,
) -> None:
    sessao.add(
        Auditoria(
            quando=agora or _agora(),
            quem=quem,
            acao=acao,
            acao_id=acao_id,
            detalhes=json.dumps(detalhes, ensure_ascii=False),
        )
    )


def _categoria(sessao: Session, nome: str) -> Categoria:
    try:
        return buscar_categoria(sessao, nome)
    except CategoriaInexistente as e:
        existentes = ", ".join(e.existentes) or "nenhuma"
        raise AcaoInvalida(f"A categoria {nome} não existe. Categorias: {existentes}.") from e


# --- definir_limite ---------------------------------------------------------------------


def _validar_limite(sessao: Session, args: dict) -> tuple[dict, str]:
    cat = _categoria(sessao, str(args["categoria"]))
    valor = args["valor"]
    if isinstance(valor, bool) or not isinstance(valor, int) or not 0 < valor <= LIMITE_MAXIMO:
        raise AcaoInvalida(
            f"O valor do limite precisa estar entre R$ 0,01 e {formatar(LIMITE_MAXIMO)}."
        )
    atual = formatar(cat.limite_mensal) if cat.limite_mensal else "sem limite"
    descricao = f"definir o limite mensal de {cat.nome} em {formatar(valor)} (hoje: {atual})"
    return {"categoria": cat.nome, "valor": valor}, descricao


def _executar_limite(sessao: Session, args: dict) -> str:
    cat = _categoria(sessao, args["categoria"])
    cat.limite_mensal = args["valor"]
    return f"Feito: limite mensal de {cat.nome} agora é {formatar(args['valor'])}."


# --- categorizar_estabelecimento -----------------------------------------------------------


def _achar_estabelecimento(sessao: Session, texto: str) -> str:
    alvo = normalizar_estabelecimento(texto)
    gastos = (
        select(Transacao.estabelecimento)
        .distinct()
        .where(Transacao.tipo.in_(("gasto", "receita")), Transacao.pessoa.is_(False))
    )
    if alvo and sessao.scalar(gastos.where(Transacao.estabelecimento == alvo)):
        return alvo
    parecidos = (
        sorted(
            sessao.scalars(
                gastos.where(Transacao.estabelecimento.contains(alvo, autoescape=True))
            ).all()
        )
        if alvo
        else []
    )
    if len(parecidos) == 1:
        return parecidos[0]
    if not parecidos:
        raise AcaoInvalida(f"Nenhum gasto registrado em um lugar chamado {texto}.")
    raise AcaoInvalida(f"Mais de um lugar combina com {texto}: {', '.join(parecidos[:5])}.")


def _validar_categorizacao(sessao: Session, args: dict) -> tuple[dict, str]:
    cat = _categoria(sessao, str(args["categoria"]))
    estab = _achar_estabelecimento(sessao, str(args["estabelecimento"]))
    n = sessao.scalar(
        select(func.count()).where(
            Transacao.estabelecimento == estab,
            Transacao.categoria_id.is_(None),
            Transacao.tipo.in_(("gasto", "receita")),
        )
    )
    gastos = f"{n} gasto sem categoria" if n == 1 else f"{n} gastos sem categoria"
    descricao = f"colocar {estab} na categoria {cat.nome} ({gastos} e as próximas compras)"
    return {"estabelecimento": estab, "categoria": cat.nome}, descricao


def _executar_categorizacao(sessao: Session, args: dict) -> str:
    cat = _categoria(sessao, args["categoria"])
    n = aplicar_categoria(sessao, args["estabelecimento"], cat.id)
    return f"Feito: {args['estabelecimento']} agora é {cat.nome} ({n} atualizados)."


Validador = Callable[[Session, dict], tuple[dict, str]]
Executor = Callable[[Session, dict], str]
EXECUTORES: dict[str, tuple[Validador, Executor]] = {
    "definir_limite": (_validar_limite, _executar_limite),
    "categorizar_estabelecimento": (_validar_categorizacao, _executar_categorizacao),
}


# --- fila ----------------------------------------------------------------------------------


def propor(
    sessao: Session, tipo: str, args: dict, origem: str, agora: datetime | None = None
) -> AcaoPendente:
    if tipo not in EXECUTORES:
        raise AcaoInvalida(f"Ação desconhecida: {tipo}.")
    momento = agora or _agora()
    validar, _ = EXECUTORES[tipo]
    args_ok, descricao = validar(sessao, args)
    argumentos = json.dumps(args_ok, ensure_ascii=False)
    fila = pendentes(sessao, momento)
    for igual in fila:  # o mesmo pedido repetido não vira uma segunda ação
        if igual.tipo == tipo and igual.argumentos == argumentos:
            return igual
    if len(fila) >= MAX_PENDENTES:
        raise AcaoInvalida(
            f"Já há {MAX_PENDENTES} ações pendentes. Confirme ou cancele algumas em /acoes."
        )
    acao = AcaoPendente(
        tipo=tipo,
        argumentos=argumentos,
        descricao=descricao,
        origem=origem,
        estado="pendente",
        criada_em=momento,
    )
    sessao.add(acao)
    sessao.flush()
    registrar(sessao, origem, "proposta", {"tipo": tipo, **args_ok}, acao.id, momento)
    sessao.commit()
    return acao


def propor_limite(
    sessao: Session, categoria: str, valor: int, origem: str, agora: datetime | None = None
) -> AcaoPendente:
    return propor(sessao, "definir_limite", {"categoria": categoria, "valor": valor}, origem, agora)


def propor_categoria(
    sessao: Session,
    estabelecimento: str,
    categoria: str,
    origem: str,
    agora: datetime | None = None,
) -> AcaoPendente:
    args = {"estabelecimento": estabelecimento, "categoria": categoria}
    return propor(sessao, "categorizar_estabelecimento", args, origem, agora)


def _decidir(
    sessao: Session, acao: AcaoPendente, estado: str, quem: str, agora: datetime, **detalhes
) -> None:
    acao.estado = estado
    acao.decidida_em = agora
    registrar(sessao, quem, estado, {"tipo": acao.tipo, **detalhes}, acao.id, agora)
    sessao.commit()


def _reservar(sessao: Session, acao_id: int, estado: str) -> bool:
    """Tira a ação de "pendente" de forma atômica, no banco.

    O bot e a API são processos separados: se os dois decidirem a mesma ação ao mesmo tempo,
    só um consegue a reserva e só ele executa.
    """
    r = sessao.execute(
        sql_update(AcaoPendente)
        .where(AcaoPendente.id == acao_id, AcaoPendente.estado == "pendente")
        .values(estado=estado)
    )
    sessao.commit()
    return cast(CursorResult[Any], r).rowcount == 1


def _pendente_ou_motivo(
    sessao: Session, acao_id: int, quem: str, agora: datetime, reserva: str
) -> AcaoPendente | str:
    acao = sessao.get(AcaoPendente, acao_id)
    if acao is None:
        return "Essa ação não existe."
    if acao.estado != "pendente":
        return f"Essa ação já foi {acao.estado}."
    expirada = agora - acao.criada_em > VALIDADE
    if not _reservar(sessao, acao_id, "expirada" if expirada else reserva):
        return "Essa ação já foi decidida."
    if expirada:
        _decidir(sessao, acao, "expirada", quem, agora)
        return "Essa ação expirou (vale por 24 horas). Peça de novo, se ainda quiser."
    return acao


def aprovar(
    sessao: Session, acao_id: int, quem: str = "usuario", agora: datetime | None = None
) -> str:
    momento = agora or _agora()
    acao = _pendente_ou_motivo(sessao, acao_id, quem, momento, reserva="executando")
    if isinstance(acao, str):
        return acao
    validar, executar = EXECUTORES[acao.tipo]
    args = json.loads(acao.argumentos)
    try:
        validar(sessao, args)  # o banco pode ter mudado desde a proposta
        resultado = executar(sessao, args)
    except AcaoInvalida as e:
        sessao.rollback()
        _decidir(sessao, acao, "falhou", quem, momento, motivo=str(e))
        return f"Não deu para fazer: {e}"
    _decidir(sessao, acao, "aprovada", quem, momento, resultado=resultado)
    return resultado


def recusar(
    sessao: Session, acao_id: int, quem: str = "usuario", agora: datetime | None = None
) -> str:
    momento = agora or _agora()
    acao = _pendente_ou_motivo(sessao, acao_id, quem, momento, reserva="recusada")
    if isinstance(acao, str):
        return acao
    _decidir(sessao, acao, "recusada", quem, momento)
    return "Ok, não fiz nada."


def pendentes(sessao: Session, agora: datetime | None = None) -> list[AcaoPendente]:
    limite = (agora or _agora()) - VALIDADE
    return list(
        sessao.scalars(
            select(AcaoPendente)
            .where(AcaoPendente.estado == "pendente", AcaoPendente.criada_em >= limite)
            .order_by(AcaoPendente.id)
        )
    )
