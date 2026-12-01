from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.db.models import Categoria, RegraCategorizacao, Transacao
from finbot.ingest.categorizar import categorizar
from finbot.ingest.classificar import (
    classificar_tipo,
    eh_estorno,
    normalizar_estabelecimento,
    parece_pessoa,
)
from finbot.ingest.dedup import achar_suspeita
from finbot.ingest.palavras_chave import sem_acento, sugerir_categoria
from finbot.sources.base import TransacaoNormalizada


@dataclass
class ResultadoIngestao:
    novas: list[int] = field(default_factory=list)
    repetidas: int = 0
    suspeitas: list[int] = field(default_factory=list)
    sem_categoria: list[int] = field(default_factory=list)


def precisa_categoria(tx: Transacao) -> bool:
    if tx.categoria_id is not None or tx.suspeita_de is not None:
        return False
    return tx.tipo == "gasto" or (tx.tipo == "receita" and eh_estorno(tx.descricao))


def _sugestao(descricao: str, categorias: dict[str, str]) -> str | None:
    """Palavra-chave que aponta para uma categoria que o usuário tem (com a grafia dele).

    Compara sem acento e sem caixa: "Saude" do usuário recebe a sugestão "Saúde".
    """
    sugerida = sugerir_categoria(descricao)
    return categorias.get(sem_acento(sugerida)) if sugerida else None


def ingerir(sessao: Session, itens: Iterable[TransacaoNormalizada]) -> ResultadoIngestao:
    res = ResultadoIngestao()
    regras = sessao.scalars(select(RegraCategorizacao)).all()
    categorias = {sem_acento(n): n for n in sessao.scalars(select(Categoria.nome))}
    vistos: set[tuple[str, str]] = set()
    for t in itens:
        chave = (t.fonte, t.id_externo)
        existe = sessao.scalar(
            select(Transacao.id).where(
                Transacao.fonte == t.fonte, Transacao.id_externo == t.id_externo
            )
        )
        if chave in vistos or existe is not None:
            res.repetidas += 1
            continue
        vistos.add(chave)

        estab = normalizar_estabelecimento(t.descricao)
        tipo = classificar_tipo(t, estab, regras)
        pessoa = parece_pessoa(t.descricao, estab)
        # Só sugestão (mostrada na pergunta de categoria): quem decide é o usuário.
        dica = t.dica_categoria or (None if pessoa else _sugestao(t.descricao, categorias))
        tx = Transacao(
            fonte=t.fonte,
            id_externo=t.id_externo,
            data=t.data,
            valor=t.valor,
            descricao=t.descricao,
            estabelecimento=estab,
            tipo=tipo,
            conta=t.conta,
            parcela=t.parcela,
            dica_categoria=dica,
            pendente=t.pendente,
            pessoa=pessoa,
            categoria_id=categorizar(estab, regras) if tipo in ("gasto", "receita") else None,
            suspeita_de=achar_suspeita(sessao, t, estab),
        )
        sessao.add(tx)
        sessao.flush()
        res.novas.append(tx.id)
        if tx.suspeita_de is not None:
            res.suspeitas.append(tx.id)
        if precisa_categoria(tx):
            res.sem_categoria.append(tx.id)
    sessao.commit()
    return res
