# 0011. Categorização: palavras-chave e IA só sugerem; quem decide é o usuário

**Situação:** aceita.

## Contexto

O plano pede categorização com regras para os casos óbvios e IA para o resto, medida num conjunto de referência de ao menos 200 transações: regras sozinhas x IA sozinha x regras + IA, em acurácia e custo.

O bot já tinha uma regra forte: **só regras criadas pelo usuário definem categoria**. Uma categoria errada contamina todos os totais, limites e resumos sem ninguém perceber.

## Decisão

- **Conjunto de referência** (`evals/categorizacao.yaml`): 200 descrições fictícias no estilo de extrato, 100 para ajuste e 100 para teste, com as convenções de rótulo escritas antes de rotular (padaria é Mercado, academia é Saúde, pet é Outros…).
- **Palavras-chave** (`ingest/palavras_chave.py`): uma lista ordenada de padrões para os casos óbvios. A ordem importa: "UBER EATS" é entrega antes de ser corrida.
- **IA** (`ai/categorizar.py`), só para o que as palavras-chave não resolvem:
  - em lotes de 25, com saída estruturada (`enum` com as categorias);
  - o código confere cada item, e o que faltar ou vier fora da lista vira "Outros";
  - documentos são mascarados e o texto é cortado em 40 caracteres antes de ir para a IA.
- **No bot, tudo isso é só sugestão.** A palavra-chave preenche a "sugestão" mostrada na pergunta de categoria, e só se o usuário tiver uma categoria com aquele nome. A categoria só é gravada quando o usuário escolhe, e a escolha vira uma regra para o lugar.

## Resultado

| Método | Acurácia no teste | Custo por 1.000 transações |
|---|---|---|
| Só palavras-chave (cobrem 91%; o resto vira Outros) | 98% | 0 chamadas |
| Só IA (Ollama `qwen3:14b`, local) | 67% | 40 chamadas |
| Palavras-chave + IA no resto (Ollama) | 91% | 10 chamadas |

**Esse número é otimista:** as regras e o conjunto de teste foram escritos pela mesma pessoa, que já tinha visto os exemplos. O roteador mostrou o tamanho desse viés (98% no conjunto que guiou as regras, 42% em mensagens novas; ADR 0009). O teste que vale é com transações reais rotuladas pelo usuário, fora do repositório.

A IA local errou de forma sistemática: farmácias, lojas de roupa, livrarias e cosméticos viraram "Mercado". Parte disso é que o prompt não traz as convenções de rótulo (no bot, as categorias são do usuário e não há convenção fixa), mas "farmácia é Mercado" é erro mesmo. No que as palavras-chave não cobrem, o "Outros" acertou mais que os palpites da IA, e a combinação ficou abaixo das regras sozinhas.

Isso confirma a decisão: **no bot, a IA não grava categoria.** Falta medir com um modelo maior: `python -m evals.categorizacao --provider claude`.

## Consequências

- **Ganha:** menos toques para categorizar, sem nenhuma categoria gravada sem o usuário.
- **Perde:** a sugestão só aparece para categorias com os nomes da lista (Mercado, Transporte…). Uma categoria com outro nome ("Comida") não recebe sugestão.
