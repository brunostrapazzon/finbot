"""Perguntas depois de cada ingestão: possíveis duplicados e gastos sem categoria.

Quem decide é o usuário. Cada escolha de categoria vira uma regra para o estabelecimento.
"""

import re
from html import escape
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, ContextTypes

from finbot.bot.tg import callback, dados_callback, dados_usuario, mensagem, texto
from finbot.db.models import Categoria, RegraCategorizacao, Transacao
from finbot.dinheiro import formatar
from finbot.ingest.pipeline import ResultadoIngestao, precisa_categoria

# Ao juntar duplicados, mantém a fonte automática mais confiável.
# Perguntas por vez: uma rajada grande bate no limite de mensagens do Telegram.
MAX_PERGUNTAS = 8
PRIORIDADE_FONTE = {"pluggy": 3, "ofx": 2, "csv": 2, "manual": 1}


def _dm(tx: Transacao) -> str:
    return tx.data.strftime("%d/%m")


def _plural(n: int) -> str:
    return f"{n} transação" if n == 1 else f"{n} transações"


def _teclado_categorias(sessao: Session, tid: int) -> InlineKeyboardMarkup:
    cats = sessao.scalars(
        select(Categoria).where(Categoria.ativa.is_(True)).order_by(Categoria.nome)
    ).all()
    botoes = [InlineKeyboardButton(c.nome[:30], callback_data=f"cat:{tid}:{c.id}") for c in cats]
    linhas = [botoes[i : i + 2] for i in range(0, len(botoes), 2)]
    linhas.append(
        [
            InlineKeyboardButton("+ Nova", callback_data=f"cat:{tid}:nova"),
            InlineKeyboardButton("Transferência minha", callback_data=f"cat:{tid}:ti"),
        ]
    )
    linhas.append([InlineKeyboardButton("Pular", callback_data=f"cat:{tid}:pular")])
    return InlineKeyboardMarkup(linhas)


async def perguntar_categorias(app: Application, ids: list[int]) -> None:
    if not ids:
        return
    chat_id = app.bot_data["settings"].telegram_chat_id
    with app.bot_data["db"]() as s:
        por_estab: dict[str, list[Transacao]] = {}
        for tx in s.scalars(select(Transacao).where(Transacao.id.in_(ids)).order_by(Transacao.id)):
            por_estab.setdefault(tx.estabelecimento, []).append(tx)
        lote = list(por_estab.items())[:MAX_PERGUNTAS]
        resto = len(por_estab) - len(lote)
        for estab, txs in lote:
            tx = txs[0]
            rotulo = "Estorno" if tx.tipo == "receita" else "Gasto novo"
            texto = f"{rotulo}: <b>{escape(estab or tx.descricao)}</b> · {formatar(abs(tx.valor))}"
            texto += f" em {_dm(tx)}"
            if len(txs) > 1:
                texto += f" (+{len(txs) - 1} do mesmo lugar)"
            if tx.dica_categoria:
                texto += f" (sugestão: {escape(tx.dica_categoria)})"
            texto += "\nQual a categoria?"
            await app.bot.send_message(
                chat_id, texto, parse_mode="HTML", reply_markup=_teclado_categorias(s, tx.id)
            )
    if resto > 0:
        await app.bot.send_message(
            chat_id,
            f"Mais {resto} lugares sem categoria. Responda estes e mande /pendentes "
            "para ver os próximos.",
        )


def ids_sem_categoria(sessao: Session) -> list[int]:
    """Transações que ainda esperam uma escolha de categoria (para /pendentes)."""
    candidatas = sessao.scalars(
        select(Transacao)
        .where(
            Transacao.categoria_id.is_(None),
            Transacao.suspeita_de.is_(None),
            Transacao.tipo.in_(("gasto", "receita")),
        )
        .order_by(Transacao.id)
    )
    return [t.id for t in candidatas if precisa_categoria(t)]


async def pendentes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with context.bot_data["db"]() as s:
        ids = ids_sem_categoria(s)
    if not ids:
        await mensagem(update).reply_text("Nada sem categoria. Tudo em dia.")
        return
    await perguntar_categorias(context.application, ids)


async def perguntar_suspeitas(app: Application, ids: list[int]) -> None:
    chat_id = app.bot_data["settings"].telegram_chat_id
    with app.bot_data["db"]() as s:
        for tid in ids:
            tx = s.get(Transacao, tid)
            orig = s.get(Transacao, tx.suspeita_de) if tx and tx.suspeita_de else None
            if orig is None:
                continue
            texto = (
                f"Possível duplicado: <b>{escape(tx.estabelecimento)}</b>\n"
                f"• {formatar(abs(tx.valor))} em {_dm(tx)} ({tx.fonte})\n"
                f"• {formatar(abs(orig.valor))} em {_dm(orig)} ({orig.fonte})\n"
                "É o mesmo gasto?"
            )
            teclado = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "É a mesma (manter só uma)", callback_data=f"dup:{tid}:mesma"
                        )
                    ],
                    [InlineKeyboardButton("São diferentes", callback_data=f"dup:{tid}:diferentes")],
                ]
            )
            await app.bot.send_message(chat_id, texto, parse_mode="HTML", reply_markup=teclado)


async def processar_resultado(app: Application, res: ResultadoIngestao) -> None:
    """Hook único depois de qualquer ingestão (OFX, manual, Pluggy)."""
    await perguntar_suspeitas(app, res.suspeitas)
    await perguntar_categorias(app, res.sem_categoria)
    apos = app.bot_data.get("apos_ingestao")
    if apos:
        await apos(app)


def _upsert_regra(sessao: Session, padrao: str, **campos) -> None:
    regra = sessao.scalar(select(RegraCategorizacao).where(RegraCategorizacao.padrao == padrao))
    if regra is None:
        sessao.add(RegraCategorizacao(padrao=padrao, **campos))
    else:
        for k, v in campos.items():
            setattr(regra, k, v)


def _pendentes(estab: str):
    return (
        Transacao.estabelecimento == estab,
        Transacao.categoria_id.is_(None),
        Transacao.tipo.in_(("gasto", "receita")),
    )


def aplicar_categoria(sessao: Session, estab: str, categoria_id: int) -> int:
    _upsert_regra(sessao, estab, categoria_id=categoria_id, tipo=None)
    n = cast(
        CursorResult[Any],
        sessao.execute(
            sql_update(Transacao).where(*_pendentes(estab)).values(categoria_id=categoria_id)
        ),
    ).rowcount
    sessao.commit()
    return n


def marcar_transferencia(sessao: Session, estab: str) -> int:
    _upsert_regra(sessao, estab, categoria_id=None, tipo="transferencia_interna")
    n = cast(
        CursorResult[Any],
        sessao.execute(
            sql_update(Transacao).where(*_pendentes(estab)).values(tipo="transferencia_interna")
        ),
    ).rowcount
    sessao.commit()
    return n


async def ao_escolher_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = callback(update)
    await q.answer()
    _, tid, escolha = dados_callback(q).split(":", 2)
    with context.bot_data["db"]() as s:
        tx = s.get(Transacao, int(tid))
        if tx is None:
            await q.edit_message_text("Essa transação não existe mais.")
            return
        estab = tx.estabelecimento
        nome = estab or tx.descricao  # mensagens sem parse_mode: texto puro, sem escape
        if escolha == "pular":
            await q.edit_message_text(f"Ok, {nome} ficou sem categoria.")
        elif escolha == "nova":
            dados_usuario(context)["nova_cat_para"] = tx.id
            await q.edit_message_text(f"Qual o nome da nova categoria para {nome}?")
        elif escolha == "ti":
            n = marcar_transferencia(s, estab)
            await q.edit_message_text(
                f"✓ {nome}: transferência entre contas suas, não conta como gasto ({_plural(n)})."
            )
        else:
            cat = s.get(Categoria, int(escolha))
            if cat is None:
                await q.edit_message_text("Essa categoria não existe mais.")
                return
            n = aplicar_categoria(s, estab, cat.id)
            await q.edit_message_text(f"✓ {nome} → {cat.nome} ({_plural(n)}).")


async def criar_categoria_pendente(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Resposta de texto depois do botão '+ Nova'."""
    nome = texto(update).strip()[:40]
    if not re.search(r"\w", nome):
        await mensagem(update).reply_text("Manda um nome com letras ou números para a categoria.")
        return  # continua esperando o nome
    tid = dados_usuario(context).pop("nova_cat_para")
    with context.bot_data["db"]() as s:
        tx = s.get(Transacao, tid)
        cat = s.scalar(select(Categoria).where(func.lower(Categoria.nome) == nome.lower()))
        if cat is None:
            cat = Categoria(nome=nome)
            s.add(cat)
            s.flush()
        if tx is None:
            s.commit()
            await mensagem(update).reply_text(f"Categoria criada: {cat.nome}.")
            return
        n = aplicar_categoria(s, tx.estabelecimento, cat.id)
        await mensagem(update).reply_text(
            f"Categoria criada: {cat.nome}. {tx.estabelecimento} → {cat.nome} ({_plural(n)})."
        )


async def ao_resolver_duplicado(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = callback(update)
    await q.answer()
    _, tid, escolha = dados_callback(q).split(":", 2)
    with context.bot_data["db"]() as s:
        tx = s.get(Transacao, int(tid))
        orig = s.get(Transacao, tx.suspeita_de) if tx and tx.suspeita_de else None
        if tx is None or orig is None:
            await q.edit_message_text("Isso já foi resolvido.")
            return
        if escolha == "mesma":
            manter, apagar = sorted((tx, orig), key=lambda t: PRIORIDADE_FONTE.get(t.fonte, 0))[
                ::-1
            ]
            manter.suspeita_de = None
            s.execute(
                sql_update(Transacao)
                .where(Transacao.suspeita_de == apagar.id, Transacao.id != manter.id)
                .values(suspeita_de=manter.id)
            )
            s.delete(apagar)
            s.commit()
            restante = manter
            await q.edit_message_text(f"✓ Mantive só a do {manter.fonte}.")
        else:
            tx.suspeita_de = None
            s.commit()
            restante = tx
            await q.edit_message_text("✓ Mantive as duas.")
        pendente = [restante.id] if precisa_categoria(restante) else []
    await perguntar_categorias(context.application, pendente)
