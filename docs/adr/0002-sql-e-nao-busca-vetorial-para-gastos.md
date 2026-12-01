# 0002. SQL, e não busca vetorial, para perguntas sobre gastos

**Situação:** aceita.

## Contexto

Perguntas como "quanto gastei com mercado em outubro?" pedem uma **agregação exata** sobre dados estruturados: filtrar por categoria e período e somar. Busca vetorial (RAG) encontra trechos parecidos com a pergunta, mas não soma nem filtra com precisão.

## Decisão

- Perguntas sobre **os dados do usuário** (gastos, saldos, limites) são respondidas com **SQL** sobre as transações.
- **RAG** fica para perguntas sobre **documentos** ("como funciona o rotativo do cartão?"), com citação da fonte. Esse trabalho está planejado e ainda não foi implementado.

## Alternativas descartadas

- **Indexar as transações num banco vetorial e perguntar ao LLM:** ele erraria somas e misturaria períodos, sem como verificar.

## Consequências

- **Ganha:** respostas exatas, testáveis e baratas, sem embeddings para os dados do usuário.
- **Perde:** a pergunta precisa virar uma consulta. Isso é feito por ferramentas fixas ou por texto para SQL (ADR 0003).
