"""Versão de cada prompt de sistema: os 8 primeiros caracteres do SHA-256 do texto.

- Os resultados dos evals registram essas versões: dá para saber com qual prompt cada
  número foi medido.
- evals/prompts.json guarda as versões atuais. Um teste falha se um prompt mudar sem o
  registro ser atualizado (python -m evals.prompts --atualizar). Assim, mudar um prompt vira
  uma decisão explícita, que pede rodar os evals de novo.
"""

import hashlib


def versao(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:8]


def versoes() -> dict[str, str]:
    # Import local: evita ciclo entre este módulo e os que definem os prompts.
    from finbot.ai.categorizar import SISTEMA_CATEGORIA
    from finbot.ai.conversa import SISTEMA_CONVERSA, SISTEMA_PLANEJAMENTO
    from finbot.ai.redacao import SISTEMA_RESUMO
    from finbot.ai.roteador import SISTEMA_ROTEADOR
    from finbot.ai.texto_sql import SISTEMA_SQL

    return {
        "categorizacao": versao(SISTEMA_CATEGORIA),
        "conversa": versao(SISTEMA_CONVERSA),
        "planejamento": versao(SISTEMA_PLANEJAMENTO),
        "resumo": versao(SISTEMA_RESUMO),
        "roteador": versao(SISTEMA_ROTEADOR),
        "texto_sql": versao(SISTEMA_SQL),
    }


def linha_de_versoes() -> str:
    """Linha para o rodapé dos resultados dos evals."""
    return "Versões dos prompts: " + ", ".join(f"{k} `{v}`" for k, v in versoes().items())
