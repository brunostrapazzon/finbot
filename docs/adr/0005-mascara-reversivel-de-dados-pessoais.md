# 0005. Máscara reversível de dados pessoais antes de qualquer chamada à IA

**Situação:** aceita.

## Contexto

Descrições de Pix e TED trazem nome de pessoa e, às vezes, CPF, conta e telefone. Esses dados não precisam ir para um provedor de IA externo. Ao mesmo tempo, o usuário quer ler "Pix para Maria", e não "Pix para alguém".

## Decisão

- **Na ingestão** (`ingest/classificar.py`):
  - CPF, CNPJ, conta, telefone e e-mail são removidos do nome do estabelecimento **antes** de tirar a pontuação. Antes, "123.456.789-09" virava "123 456 789 09" e escapava da máscara; um teste de integração achou isso.
  - Cada transação guarda `pessoa`: se é Pix ou TED para alguém que não tem cara de empresa.
- **Antes de chamar a IA** (`ai/privacidade.Mascara`):
  - nomes de pessoa viram `PESSOA_1`, `PESSOA_2`…;
  - documentos viram marcadores (`[CPF]`, `[CONTA]`…);
  - nomes de estabelecimento são cortados em 40 caracteres, o que também limita texto injetado.
- **Na resposta**, o código troca `PESSOA_1` de volta pelo nome real antes de mostrar ao usuário.
- **Testes falham** se qualquer nome, CPF ou conta chegar ao provedor.

## Alternativas descartadas

- **Apagar os nomes de vez:** protege, mas a resposta perde o sentido para o usuário.
- **Confiar no provedor:** dado pessoal que não precisa sair, não sai.

## Consequências

- **Ganha:** o provedor nunca vê nome nem documento, e o usuário continua lendo nomes.
- **Perde:** a heurística de "parece pessoa" pode errar. Na dúvida, um Pix para empresa sem sufixo (LTDA, ME…) é tratado como pessoa, o que só esconde mais. A pergunta digitada pelo próprio usuário não passa pela máscara.
