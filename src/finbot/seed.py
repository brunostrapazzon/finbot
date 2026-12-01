"""Base fictícia e determinística (12 meses) para demo, evals e o repositório público.

Nenhum nome real: estabelecimentos e pessoas são inventados.
Uso: python -m finbot.seed --db sqlite:///data/demo.db --hoje 2026-11-25
"""

import argparse
import random
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from finbot.db.models import Categoria, Meta, RegraCategorizacao, Transacao
from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.ingest.pipeline import ingerir
from finbot.sources.base import TransacaoNormalizada

CATEGORIAS = {
    "Mercado": 80000,
    "Delivery": 30000,
    "Transporte": 25000,
    "Lazer": 40000,
    "Restaurantes": 50000,
    "Casa": 150000,
    "Assinaturas": 10000,
    "Saúde": None,
}
# estabelecimento -> (categoria, valor mínimo, valor máximo em reais, vezes por mês)
GASTOS = {
    "MERCADO BOA COMPRA": ("Mercado", 40, 320, 5),
    "HORTIFRUTI DO BAIRRO": ("Mercado", 15, 60, 3),
    "IFOOD": ("Delivery", 25, 90, 6),
    "UBER TRIP": ("Transporte", 12, 45, 8),
    "POSTO ESTRELA": ("Transporte", 80, 200, 1),
    "CINEMA CENTRAL": ("Lazer", 30, 80, 2),
    "BAR DO PORTO": ("Lazer", 40, 150, 2),
    "RESTAURANTE SABOR CASEIRO": ("Restaurantes", 30, 70, 5),
    "CONDOMINIO FICTICIO": ("Casa", 650, 650, 1),
    "ENERGIA FICTICIA SA": ("Casa", 120, 220, 1),
    "STREAMING FICTICIO": ("Assinaturas", 39.9, 39.9, 1),
    "MUSICA FICTICIA": ("Assinaturas", 21.9, 21.9, 1),
    "FARMACIA SAUDE MAIS": ("Saúde", 20, 120, 1),
}
SEM_REGRA = ["PADARIA NOVA ERA", "LOJA DE PRESENTES ALFA", "BANCA DO ZE"]
# Pix mensal para uma pessoa fictícia (diarista): exercita a máscara de privacidade.
PIX_PESSOA = ("PIX ENVIADO JOAO EXEMPLO", "JOAO EXEMPLO", "Casa", 300)

# Gabarito da detecção de anomalias (Fase 7): gastos fora do padrão, plantados de propósito.
# (meses atrás, dia, descrição, valor em reais)
ANOMALIAS = [
    (9, 14, "RESTAURANTE SABOR CASEIRO", 890.00),
    (7, 9, "UBER TRIP", 380.00),
    (5, 20, "MERCADO BOA COMPRA", 1950.00),
    (3, 8, "JOALHERIA BRILHO FICTICIA", 2400.00),
    (2, 17, "BAR DO PORTO", 1200.00),
    (1, 22, "POSTO ESTRELA", 900.00),
]
PREFIXO_ANOMALIA = "seed-anom-"


def _centavos(reais: float) -> int:
    return int(round(reais * 100))


def popular(sessao: Session, hoje: date, semente: int = 42, meses: int = 12) -> None:
    rnd = random.Random(semente)
    ids = {}
    for nome, limite in CATEGORIAS.items():
        c = Categoria(nome=nome, limite_mensal=limite)
        sessao.add(c)
        sessao.flush()
        ids[nome] = c.id
    for estab, (cat, *_) in GASTOS.items():
        sessao.add(RegraCategorizacao(padrao=estab, categoria_id=ids[cat]))
    sessao.add(RegraCategorizacao(padrao="PESSOA FICTICIA", tipo="transferencia_interna"))
    sessao.add(RegraCategorizacao(padrao=PIX_PESSOA[1], categoria_id=ids[PIX_PESSOA[2]]))
    sessao.add_all(
        [
            Meta(descricao="guardar R$ 1.000,00", tipo="economia", valor=100000),
            Meta(
                descricao="Delivery até R$ 250,00",
                tipo="gasto_maximo",
                valor=25000,
                categoria_id=ids["Delivery"],
            ),
        ]
    )
    sessao.commit()

    inicio = date(hoje.year, hoje.month, 1)
    for _ in range(meses - 1):
        inicio = (inicio - timedelta(days=1)).replace(day=1)

    itens: list[TransacaoNormalizada] = []
    n = 0

    def add(d: date, valor: int, desc: str, conta="corrente", **kw):
        nonlocal n
        if d > hoje:
            return
        n += 1
        itens.append(TransacaoNormalizada("pluggy", f"seed-{n:05d}", d, valor, desc, conta, **kw))

    mes = inicio
    while mes <= hoje:
        dias = 28
        add(mes.replace(day=5), 650000, "SALARIO EMPRESA FICTICIA LTDA")
        add(mes.replace(day=10), -_centavos(rnd.uniform(1800, 2600)), "PAGAMENTO FATURA CARTAO")
        add(mes.replace(day=6), -100000, "PIX ENVIADO PESSOA FICTICIA")
        add(mes.replace(day=15), -_centavos(PIX_PESSOA[3]), PIX_PESSOA[0])
        for estab, (_, vmin, vmax, vezes) in GASTOS.items():
            for _ in range(vezes):
                dia = mes.replace(day=rnd.randint(1, dias))
                conta = "cartao" if rnd.random() < 0.6 else "corrente"
                add(dia, -_centavos(rnd.uniform(vmin, vmax)), estab, conta)
        for estab in SEM_REGRA:
            if rnd.random() < 0.7:
                add(mes.replace(day=rnd.randint(1, dias)), -_centavos(rnd.uniform(8, 60)), estab)
        if rnd.random() < 0.5:
            add(
                mes.replace(day=rnd.randint(1, dias)),
                _centavos(rnd.uniform(20, 50)),
                "ESTORNO IFOOD",
                "cartao",
            )
        mes = (mes.replace(day=28) + timedelta(days=4)).replace(day=1)

    # uma compra parcelada em 10x a partir do primeiro mês
    for i in range(10):
        d = inicio.replace(day=15)
        for _ in range(i):
            d = (d.replace(day=28) + timedelta(days=4)).replace(day=15)
        add(d, -45000, f"LOJA DE MOVEIS FICTICIA {i + 1}/10", "cartao", parcela=f"{i + 1}/10")

    mes_atual = date(hoje.year, hoje.month, 1)
    for i, (meses_atras, dia_do_mes, desc, reais) in enumerate(ANOMALIAS, start=1):
        m = mes_atual
        for _ in range(meses_atras):
            m = (m - timedelta(days=1)).replace(day=1)
        d = m.replace(day=dia_do_mes)
        if d <= hoje:
            itens.append(
                TransacaoNormalizada(
                    "pluggy", f"{PREFIXO_ANOMALIA}{i:02d}", d, -_centavos(reais), desc, "cartao"
                )
            )

    ingerir(sessao, itens)


def ids_anomalias(sessao: Session) -> list[int]:
    """Ids das anomalias plantadas: o gabarito para avaliar a detecção."""
    return list(
        sessao.scalars(
            select(Transacao.id).where(
                Transacao.fonte == "pluggy", Transacao.id_externo.startswith(PREFIXO_ANOMALIA)
            )
        )
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Cria uma base fictícia para demo e evals.")
    ap.add_argument("--db", default="sqlite:///data/demo.db")
    ap.add_argument("--hoje", type=date.fromisoformat, default=date.today())
    a = ap.parse_args()
    engine = criar_engine(a.db)
    init_db(engine)
    with sessionmaker_para(engine)() as s:
        popular(s, a.hoje)
    print(f"Base fictícia criada em {a.db}")


if __name__ == "__main__":
    main()
