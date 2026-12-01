"""Comandos do usuário e texto livre (lançamento manual ou pergunta)."""

from sqlalchemy import func, select
from telegram import Update
from telegram.ext import Application, ContextTypes

from finbot.ai.roteador import rotear_por_regras
from finbot.ai.template import renderizar_template
from finbot.bot.categorizacao import criar_categoria_pendente, processar_resultado
from finbot.bot.tg import dados_usuario, mensagem, texto
from finbot.db.models import Categoria, Meta
from finbot.dinheiro import formatar, parse_valor
from finbot.engine import consultas
from finbot.engine.resumos import TipoResumo, fato_meta, montar_resumo
from finbot.ingest.pipeline import ingerir
from finbot.ml.previsao import prever_saldo
from finbot.relogio import hoje
from finbot.sources.manual import ErroLancamento, parse_lancamento

TEXTO_AJUDA = (
    "O que eu faço:\n"
    "• Registro gastos: mande 'almoço 32', 'uber 18,90 ontem' ou 'tv 1200 em 12x'\n"
    "• /desfazer: apaga o último lançamento manual\n"
    "• /pendentes: gastos que ainda estão sem categoria\n"
    "• /sincronizar: busca agora as transações do banco\n"
    "• /resumo dia|semana|mes: resumo do período atual\n"
    "• /categoria nova Nome · /categorias\n"
    "• /limite Categoria 800 · /limite Categoria remover\n"
    "• /meta gasto Categoria 300 · /meta economia 500 · /metas\n"
    "• /previsao: estimativa do saldo no fim do mês\n"
    "• /acoes: mudanças propostas esperando sua confirmação\n"
    "• /importar: mande o extrato do banco em .ofx ou .csv\n"
    "• /config: ciclo do mês, horários e % de alerta\n"
    "• Perguntas: 'quanto gastei com mercado esse mês?'\n"
    "Não dou conselho financeiro: só mostro os números e as regras que você definiu."
)

RESUMOS: dict[str, tuple[TipoResumo, str]] = {
    "dia": ("diario", "dia_atual"),
    "semana": ("semanal", "semana_atual"),
    "mes": ("mensal", "mes_atual"),
    "mês": ("mensal", "mes_atual"),
}


async def ajuda(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await mensagem(update).reply_text(TEXTO_AJUDA)


async def _responder(update: Update, texto: str) -> None:
    await mensagem(update).reply_text(texto)


def _sem_categoria_msg(e: consultas.CategoriaInexistente) -> str:
    existentes = ", ".join(e.existentes) or "nenhuma ainda (crie com /categoria nova Nome)"
    return f"{e.nome} não existe. Categorias: {existentes}."


async def categoria(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    if len(args) < 2 or args[0].lower() != "nova":
        await _responder(update, "Uso: /categoria nova Nome")
        return
    nome = " ".join(args[1:]).strip()[:40]
    with context.bot_data["db"]() as s:
        if s.scalar(select(Categoria).where(func.lower(Categoria.nome) == nome.lower())):
            await _responder(update, f"A categoria {nome} já existe.")
            return
        s.add(Categoria(nome=nome))
        s.commit()
    await _responder(update, f"Categoria criada: {nome}")


async def categorias(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with context.bot_data["db"]() as s:
        cats = s.scalars(select(Categoria).order_by(Categoria.nome)).all()
        if not cats:
            await _responder(update, "Nenhuma categoria ainda. Crie com /categoria nova Nome")
            return
        linhas = [
            f"• {c.nome}" + (f" (limite {formatar(c.limite_mensal)})" if c.limite_mensal else "")
            for c in cats
        ]
    await _responder(update, "Categorias:\n" + "\n".join(linhas))


async def limite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    uso = "Uso: /limite Categoria 800 · /limite Categoria remover"
    if len(args) < 2:
        await _responder(update, uso)
        return
    nome, valor_txt = " ".join(args[:-1]), args[-1]
    try:
        valor = None if valor_txt.lower() == "remover" else parse_valor(valor_txt)
    except ValueError:
        await _responder(update, uso)
        return
    with context.bot_data["db"]() as s:
        try:
            cat = consultas.buscar_categoria(s, nome)
        except consultas.CategoriaInexistente as e:
            await _responder(update, _sem_categoria_msg(e))
            return
        cat.limite_mensal = valor
        s.commit()
        texto = (
            f"Limite de {cat.nome}: {formatar(valor)} por mês."
            if valor
            else f"Limite de {cat.nome} removido."
        )
    await _responder(update, texto)


async def meta(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    uso = "Uso: /meta gasto Categoria 300 · /meta economia 500"
    tipo = args[0].lower() if args else ""
    try:
        if tipo == "economia" and len(args) == 2:
            valor, cat = parse_valor(args[1]), None
        elif tipo == "gasto" and len(args) >= 3:
            valor, cat = parse_valor(args[-1]), " ".join(args[1:-1])
        else:
            raise ValueError
    except ValueError:
        await _responder(update, uso)
        return
    with context.bot_data["db"]() as s:
        if cat is None:
            m = Meta(descricao=f"guardar {formatar(valor)}", tipo="economia", valor=valor)
        else:
            try:
                c = consultas.buscar_categoria(s, cat)
            except consultas.CategoriaInexistente as e:
                await _responder(update, _sem_categoria_msg(e))
                return
            m = Meta(
                descricao=f"{c.nome} até {formatar(valor)}",
                tipo="gasto_maximo",
                valor=valor,
                categoria_id=c.id,
            )
        s.add(m)
        s.commit()
        await _responder(update, f"Meta criada: {m.descricao} (por mês).")


async def metas(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with context.bot_data["db"]() as s:
        status = consultas.status_metas(s, "mes_atual", hoje())
    if not status:
        await _responder(
            update, "Nenhuma meta. Crie com /meta gasto Categoria 300 ou /meta economia 500"
        )
        return
    await _responder(update, "Metas do mês:\n" + "\n".join(f"• {fato_meta(m)}" for m in status))


def texto_previsao(p: dict) -> str:
    if p["previsto"] is None:
        return "Ainda não há meses anteriores para prever o saldo do fim do mês."
    linhas = [
        f"Saldo do mês até ontem: {formatar(p['saldo_ate_ontem'])}",
        f"Previsão para o fim do mês: {formatar(p['previsto'])}",
        f"É uma estimativa feita com os últimos {p['meses']} meses, não uma garantia.",
    ]
    if p["erro_medio"] is not None:
        linhas.append(
            "Prevendo os meses passados do mesmo jeito, ela errou em média "
            f"{formatar(p['erro_medio'])}."
        )
    return "\n".join(linhas)


async def previsao(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with context.bot_data["db"]() as s:
        p = prever_saldo(s, hoje())
    await _responder(update, texto_previsao(p))


async def texto_do_resumo(app: Application, resumo: dict) -> str:
    """Redação pela IA quando configurada (Task 15); senão o template fixo."""
    redigir = app.bot_data.get("redigir")
    if redigir:
        return await redigir(resumo)
    return renderizar_template(resumo)


async def resumo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    arg = (context.args or ["mes"])[0].lower()
    if arg not in RESUMOS:
        await _responder(update, "Uso: /resumo dia|semana|mes")
        return
    tipo, pid = RESUMOS[arg]
    with context.bot_data["db"]() as s:
        r = montar_resumo(s, tipo, hoje(), periodo_id=pid)
    texto = await texto_do_resumo(context.application, r)
    await mensagem(update).reply_text(texto, parse_mode="HTML")


def _confirmacao(itens) -> str:
    t = itens[0]
    desc = t.descricao  # resposta em texto puro: sem escape HTML
    if len(itens) == 1:
        return f"Anotado: {desc} {formatar(-t.valor)} em {t.data:%d/%m}."
    return f"Anotado: {desc} em {len(itens)}x de {formatar(-t.valor)}, a partir de {t.data:%d/%m}."


async def texto_livre(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if "nova_cat_para" in dados_usuario(context):
        await criar_categoria_pendente(update, context)
        return
    conversa = context.bot_data.get("conversa")
    # "coloca o limite de mercado em 900" tem um número, mas não é um gasto: se uma regra do
    # roteador reconhece o pedido, ele vai para a conversa antes de virar lançamento.
    if conversa and rotear_por_regras(texto(update)) is not None:
        await conversa(update, context)
        return
    itens = parse_lancamento(texto(update), hoje())
    if isinstance(itens, ErroLancamento):
        if conversa:
            await conversa(update, context)
        else:
            await _responder(update, TEXTO_AJUDA)
        return
    with context.bot_data["db"]() as s:
        res = ingerir(s, itens)
    await _responder(update, _confirmacao(itens))
    await processar_resultado(context.application, res)


async def desfazer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Apaga o último lançamento manual inteiro (todas as parcelas do mesmo lote)."""
    from finbot.db.models import Transacao

    with context.bot_data["db"]() as s:
        ultima = s.scalar(
            select(Transacao).where(Transacao.fonte == "manual").order_by(Transacao.id.desc())
        )
        if ultima is None:
            await _responder(update, "Nenhum lançamento manual para desfazer.")
            return
        lote = ultima.id_externo.split("-")[0]
        txs = s.scalars(
            select(Transacao).where(
                Transacao.fonte == "manual", Transacao.id_externo.startswith(f"{lote}-")
            )
        ).all() or [ultima]
        for t in txs:
            s.delete(t)
        s.commit()
        total = sum(-t.valor for t in txs)
        await _responder(update, f"Desfeito: {ultima.descricao} ({formatar(total)}).")
