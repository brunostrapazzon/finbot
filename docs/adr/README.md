# Registros de decisão (ADRs)

Cada arquivo registra uma decisão: o contexto, o que foi decidido, as alternativas e o que se ganha e se perde. Uma decisão nova que substitui outra ganha um arquivo novo, e o antigo é marcado como "substituído".

| # | Decisão | Situação |
|---|---|---|
| [0001](0001-ia-nao-calcula-nem-aconselha.md) | A IA não calcula nem aconselha: só escolhe a consulta e redige | Aceita |
| [0002](0002-sql-e-nao-busca-vetorial-para-gastos.md) | SQL, e não busca vetorial, para perguntas sobre gastos | Aceita |
| [0003](0003-ferramentas-fixas-e-texto-para-sql.md) | Ferramentas fixas como padrão; texto para SQL como alternativa medida | Aceita |
| [0004](0004-texto-para-sql-em-tres-camadas.md) | Texto para SQL protegido em três camadas independentes | Aceita |
| [0005](0005-mascara-reversivel-de-dados-pessoais.md) | Máscara reversível de dados pessoais antes de qualquer chamada à IA | Aceita |
| [0006](0006-sqlite-em-producao-postgres-no-ci.md) | SQLite em produção, PostgreSQL suportado e testado no CI | Aceita |
| [0007](0007-anomalias-por-regra-medida-contra-isolation-forest.md) | Gastos fora do padrão: regra simples, escolhida contra o Isolation Forest num eval | Aceita |
| [0008](0008-previsao-de-saldo-pelo-restante-medio.md) | Previsão do saldo do fim do mês pelo restante médio, e não por regressão | Aceita |
| [0009](0009-roteador-hibrido.md) | Roteador híbrido: regras quando disparam, IA no resto, "gastos" como padrão seguro | Aceita |
| [0010](0010-fila-de-aprovacao-e-auditoria.md) | A IA só propõe: fila de aprovação humana e auditoria para toda mudança de dados | Aceita |
| [0011](0011-categorizacao-regras-sugerem-usuario-decide.md) | Categorização: palavras-chave e IA só sugerem; quem decide é o usuário | Aceita |
