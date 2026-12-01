"""Views que o texto para SQL enxerga. A IA nunca consulta as tabelas cruas.

- v_transacoes: sem a descrição bruta (pode ter documentos), sem possíveis duplicados, e com o
  nome de quem recebeu um Pix trocado por "PIX PARA PESSOA".
- v_categorias: só as ativas.

A migration b2d4e6f8a0c1 cria as mesmas views; init_db (testes) usa este módulo.
"""

from sqlalchemy import Connection, Engine

VIEWS: dict[str, str] = {
    "v_transacoes": """
CREATE VIEW v_transacoes AS
SELECT t.id, t.data, t.valor, t.tipo, t.conta, t.parcela,
       c.nome AS categoria,
       CASE WHEN t.pessoa THEN 'PIX PARA PESSOA' ELSE t.estabelecimento END AS estabelecimento
FROM transacoes t
LEFT JOIN categorias c ON c.id = t.categoria_id
WHERE t.suspeita_de IS NULL
""",
    "v_categorias": """
CREATE VIEW v_categorias AS
SELECT nome, limite_mensal FROM categorias WHERE ativa
""",
}

ESQUEMA_PARA_IA = """\
v_transacoes(id, data DATE, valor INTEGER, tipo TEXT, conta TEXT, parcela TEXT,
             categoria TEXT, estabelecimento TEXT)
  - valor em CENTAVOS; negativo = saída. Ex.: -4590 = R$ 45,90 gasto.
  - tipo: 'gasto', 'receita', 'transferencia_interna' (não conta), 'pagamento_fatura' (não conta).
  - Para "quanto gastei": some valor dos tipos 'gasto' e 'receita' com categoria (estornos),
    e troque o sinal. Pagamento de fatura e transferência interna nunca entram.
  - categoria pode ser NULL (sem categoria).
v_categorias(nome TEXT, limite_mensal INTEGER)  -- limite em centavos, pode ser NULL
"""


def criar_views(conn: Connection) -> None:
    for nome, ddl in VIEWS.items():
        conn.exec_driver_sql(f"DROP VIEW IF EXISTS {nome}")
        conn.exec_driver_sql(ddl)


def criar_views_engine(engine: Engine) -> None:
    with engine.begin() as conn:
        criar_views(conn)
