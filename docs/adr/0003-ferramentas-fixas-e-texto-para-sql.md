# 0003. Ferramentas fixas como padrão; texto para SQL como alternativa medida

**Situação:** aceita.

## Contexto

Há duas formas de transformar uma pergunta em consulta:

1. **Ferramentas fixas:** a IA escolhe entre 7 funções prontas (`gasto_total`, `comparar_periodos`…) e preenche os parâmetros, que são validados.
2. **Texto para SQL:** a IA escreve o SELECT.

As ferramentas são mais seguras e previsíveis, mas só respondem o que foi previsto. O texto para SQL responde perguntas novas, mas o SQL pode estar errado (somar o tipo errado, errar o período) e precisa de mais proteção.

## Decisão

- **As ferramentas fixas são o caminho padrão do bot.**
- **O texto para SQL existe como alternativa** (`ai/texto_sql.py`), com as mesmas checagens de saída e as proteções do ADR 0004.
- **A escolha é medida, não opinada:** `evals/respostas.py` roda as mesmas perguntas nos dois modos e confere se o valor certo aparece na resposta final. O gabarito é calculado pelo motor, não digitado.

## Consequências

- **Ganha:** uma comparação com números para justificar a escolha, e um caminho pronto para perguntas que as ferramentas não cobrem.
- **Perde:** dois caminhos para manter. Se o texto para SQL não ganhar com folga nos evals, ele continua fora do bot.

Os resultados ficam em `evals/resultados/*-respostas-*.md` e no README.

## Resultados

**Ollama `qwen3:14b` no PC local, 2026-12-01** (14 perguntas de valor, 3 pedidos de conselho):

| | Ferramentas fixas | Texto para SQL |
|---|---|---|
| Valor certo na resposta | 93% | 0% |
| Valor errado | 7% | 14% |
| Tempo esgotado (240 s) | 0% | 86% |
| Recusa certa | 100% | 100% |

- **O eval encontrou um defeito:** a IA recebia centavos e precisava converter para reais. Corrigido no código, o acerto das ferramentas subiu de 29% para 93%.
- **Para o texto para SQL o resultado não é conclusivo**, porque o modelo local é lento demais. Mesmo assim, as duas respostas que voltaram estavam erradas.
- **A decisão se mantém:** as ferramentas seguem como caminho padrão. Falta rodar o mesmo eval com Claude e Groq para fechar a comparação.
