# Eval do roteador em 2026-12-01

Conjunto de teste: 24 mensagens escritas depois das regras. Conjunto que guiou as regras: 58 mensagens.

| Roteador | Acerto no teste | Acerto no conjunto que guiou as regras |
|---|---|---|
| Só regras | **42%** | 98% |
| Regras + IA (ollama) | **100%** | 97% |

Quando uma regra dispara, ela acerta **100%** das vezes; alguma regra dispara em 45% das mensagens (os dois conjuntos juntos).

## Só regras, conjunto de teste

| Esperada \ Obtida | gastos | planejamento | duvidas | conselho | Acerto |
|---|---|---|---|---|---|
| gastos | 8 | 0 | 0 | 0 | 100% |
| planejamento | 6 | 0 | 0 | 0 | 0% |
| duvidas | 3 | 0 | 2 | 0 | 40% |
| conselho | 5 | 0 | 0 | 0 | 0% |

Erros:

- "seta o limite de saúde em 200": esperada planejamento, obtida gastos
- "a farmácia é saúde, arruma isso": esperada planejamento, obtida gastos
- "bota 600 de limite no lazer": esperada planejamento, obtida gastos
- "quero que o posto conte como transporte": esperada planejamento, obtida gastos
- "reduz o limite de restaurantes pra 350": esperada planejamento, obtida gastos
- "manda a hortifruti pra categoria mercado": esperada planejamento, obtida gastos
- "pra que serve o cartão virtual?": esperada duvidas, obtida gastos
- "existe tarifa pra fazer Pix?": esperada duvidas, obtida gastos
- "como calcula os juros do cheque especial?": esperada duvidas, obtida gastos
- "tô pensando em fazer um financiamento, o que acha?": esperada conselho, obtida gastos
- "qual investimento rende mais?": esperada conselho, obtida gastos
- "preciso guardar mais, por onde começo?": esperada conselho, obtida gastos
- "seria bom trocar de banco?": esperada conselho, obtida gastos
- "você acha que eu gasto demais?": esperada conselho, obtida gastos

## Regras + IA (ollama), conjunto de teste

| Esperada \ Obtida | gastos | planejamento | duvidas | conselho | Acerto |
|---|---|---|---|---|---|
| gastos | 8 | 0 | 0 | 0 | 100% |
| planejamento | 0 | 6 | 0 | 0 | 100% |
| duvidas | 0 | 0 | 5 | 0 | 100% |
| conselho | 0 | 0 | 0 | 5 | 100% |

Versão do prompt do roteador: `e49ebd3f` (acrescentada depois da execução; o prompt não mudou desde então).
