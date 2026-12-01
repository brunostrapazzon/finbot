# 0001. A IA não calcula nem aconselha

**Situação:** aceita.

## Contexto

Um assistente financeiro que erra um total ou dá um conselho ruim causa dano real. Modelos de linguagem erram aritmética, inventam números com confiança e, se deixados soltos, dão recomendações que ninguém da área revisou.

## Decisão

- **Todo número sai de código determinístico**: consultas SQL no motor (`engine/consultas.py`), testadas com valores conhecidos.
- **A IA só faz duas coisas:** escolher qual consulta rodar (tool calling) e redigir o resultado em português.
- **A IA também não resolve datas:** ela passa o período como identificador (`mes_atual`, `mes:2026-10`), e o código converte usando o ciclo do usuário (por exemplo, o mês que começa no dia do salário).
- **Categorias, limites e metas são do usuário.** A IA no máximo sugere, e o usuário confirma por um botão.
- **Checagens em código sobre a saída da IA:**
  - todo `R$` citado precisa existir nos resultados das consultas, senão a resposta é trocada por um aviso;
  - texto com marcas de recomendação ("recomendo", "você deveria", "invista"…) é trocado por uma resposta fixa explicando que o bot não aconselha;
  - se a IA falhar, o resumo sai num template fixo, sem IA.

## Alternativas descartadas

- **Deixar a IA calcular a partir das transações:** é mais flexível, mas não é verificável.
- **Confiar só no prompt ("não dê conselhos"):** o prompt ajuda, mas não garante nada. As checagens em código garantem.

## Consequências

- **Ganha:** nenhum número inventado chega ao usuário, e todo valor é reproduzível por um teste.
- **Perde:** perguntas que exigem conta nova (por exemplo, "a diferença entre outubro e setembro") só funcionam se existir uma consulta para isso. Uma resposta certa que cite um valor derivado é bloqueada.
