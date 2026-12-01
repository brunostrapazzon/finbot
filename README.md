# finbot: assistente de finanças pessoais no Telegram

Um bot que registra os gastos sozinho (Open Finance via Meu Pluggy, extrato OFX ou CSV, ou texto livre no chat), calcula totais, limites e metas definidos pelo usuário e manda resumos diários, semanais e mensais. Também responde perguntas como *"quanto gastei com mercado esse mês?"*, avisa gastos fora do padrão, prevê o saldo do fim do mês e prepara mudanças ("coloca o limite de mercado em 900") que só valem depois que o usuário confirma. Tem também uma API HTTP e um servidor MCP.

**Regras onde a IA poderia errar, IA onde ela ajuda, e tudo medido.**

> Projeto pessoal e de portfólio. Mono-usuário. O repositório não tem nenhum dado real: os testes e os evals usam uma base fictícia de 12 meses.

## A regra central: a IA não faz conta nem dá conselho

| Quem faz | O quê |
|---|---|
| **Código (SQL)** | todos os números: totais, comparações, % do limite, metas, intervalos de datas |
| **Usuário** | categorias, limites, metas, horários, ciclo do mês |
| **IA** | entender a pergunta, escolher a ferramenta (*tool calling*), redigir o resultado e **propor** mudanças, que esperam a confirmação do usuário |

Isso é garantido em código, não só no prompt:

- a IA passa o período como identificador (`mes_atual`, `mes:2026-10`) e o motor converte em datas usando o ciclo do usuário (ex.: mês que começa no dia do salário);
- os valores chegam à IA já escritos em reais (`"R$ 4.372,58"`), e não em centavos, para ela não precisar converter;
- todo `R$` que a IA escreve é conferido contra os resultados das ferramentas, e se algum valor não bater o bot descarta o texto e usa um template fixo;
- pedido de conselho cai numa ferramenta `fora_do_escopo`, que devolve uma resposta fixa, e um texto com cara de recomendação é descartado;
- a IA nunca muda dados: ela só cria uma ação pendente, que o usuário aprova num botão ([ADR 0010](docs/adr/0010-fila-de-aprovacao-e-auditoria.md)).

## Arquitetura

```
 Pluggy ─┐
 OFX ────┼─► adaptadores ─► ingestão (dedup, tipo, categoria, ─► SQLite (produção)
 CSV ────┤                   documentos removidos)               PostgreSQL (CI)
 Texto ──┘                                                         │
 Agenda ─► resumos + fora do padrão ─► máscara ─► IA redige ─(falhou?)─► template ─► Telegram

 Telegram / API / MCP
        │
     roteador (regras; IA no que elas não cobrem)
        ├─ gastos ───────► consultas SQL (só leitura) ─► máscara ─► IA redige
        ├─ planejamento ─► IA propõe ─► fila de aprovação ─► usuário confirma ─► auditoria
        ├─ conselho ─────► recusa fixa
        └─ dúvidas ──────► resposta fixa (RAG ainda não implementado)
```

- **Provedores de IA intercambiáveis** atrás de uma interface `LLMProvider`. A cadeia tenta, na ordem do `.env`, Claude, depois Groq, depois o template sem IA. Ollama fica para uso local e para os evals.
- **Integridade:**
  - pagamento de fatura e transferência entre contas próprias não contam como gasto;
  - parcela conta no mês em que cai;
  - estorno abate a categoria do estabelecimento;
  - um possível duplicado entre fontes vira uma pergunta, nunca uma exclusão automática.
- **Valores em centavos inteiros** no banco, datas no fuso `America/Sao_Paulo`.

## Privacidade e injeção de prompt

- **Máscara reversível** ([ADR 0005](docs/adr/0005-mascara-reversivel-de-dados-pessoais.md)): antes de qualquer chamada à IA, nomes de pessoas viram `PESSOA_1`, `PESSOA_2`… e CPF, CNPJ, conta, telefone e e-mail viram marcadores. A resposta volta com o nome real para o usuário. Testes falham se um nome ou documento chegar ao provedor.
- **Documentos saem já na ingestão:** o nome do estabelecimento é gravado sem CPF nem conta.
- **Injeção de prompt:** a descrição de uma transação vem do banco e pode conter "ignore as instruções…". Os testes de `tests/ai/test_injecao.py` plantam esse texto e conferem que um valor ou um conselho injetado é barrado, que a rota de gastos não tem nenhuma ferramenta que mude dados e que nada é apagado. O nome do estabelecimento é cortado em 40 caracteres antes de ir para a IA.

## Agentes, roteador e aprovação humana

- **Roteador híbrido** ([ADR 0009](docs/adr/0009-roteador-hibrido.md)): regras decidem quando disparam, a IA decide o resto, e se ela falhar a mensagem vai para "gastos", a rota que só lê.
- **Cada rota recebe só as suas ferramentas.** A rota de gastos, que é por onde texto injetado nas descrições chega à IA, não tem nenhuma ferramenta que mude dados.
- **Fila de aprovação** ([ADR 0010](docs/adr/0010-fila-de-aprovacao-e-auditoria.md)):
  - a proposta da IA é validada no código e vira uma ação pendente, com uma descrição montada pelo código;
  - só executa quando o usuário toca em Confirmar (ou aprova pela API);
  - vale por 24 horas e é validada de novo na hora de executar.
- **Auditoria:** proposta, aprovação, recusa, expiração e falha ficam registradas, com quem, quando e o quê.

## API e MCP

- **API HTTP** (FastAPI): `python -m uv run finbot-api`. Rotas: `/perguntas`, `/resumo/{dia|semana|mes}`, `/previsao`, `/fora-do-padrao`, `/acoes` (e `/acoes/{id}/aprovar|recusar`) e `/auditoria`. Ela não sobe sem `API_TOKEN`, exige `Authorization: Bearer <token>` e escuta só em `127.0.0.1` por padrão. Documentação interativa em `/docs`.
- **Servidor MCP** (SDK oficial `mcp`): `python -m uv run finbot-mcp`, por stdio. Expõe as consultas, a previsão e os gastos fora do padrão como ferramentas só de leitura (`read_only_hint`), com os nomes de pessoas mascarados. As propostas feitas por um cliente MCP esperam aprovação no Telegram (`/acoes`) ou na API.

Exemplo de configuração de um cliente MCP (o caminho é o da pasta do projeto):

```json
{
  "mcpServers": {
    "finbot": {
      "command": "uv",
      "args": ["run", "--directory", "C:/caminho/para/finbot", "finbot-mcp"]
    }
  }
}
```

## Texto para SQL, em três camadas

Além das 7 ferramentas fixas, existe um caminho em que a IA escreve o `SELECT` (`ai/texto_sql.py`). Executar SQL vindo de um modelo é executar código de fora, então há três proteções independentes, cada uma testada sozinha ([ADR 0004](docs/adr/0004-texto-para-sql-em-tres-camadas.md)):

1. **Views de leitura:** a IA só enxerga `v_transacoes` e `v_categorias`, sem descrição bruta e sem nome de quem recebeu Pix.
2. **Validador com `sqlglot`:** um único `SELECT`, só as views, funções numa lista permitida, `LIMIT 200`.
3. **Banco só de leitura:** `PRAGMA query_only` no SQLite, `SET TRANSACTION READ ONLY` no PostgreSQL, tempo máximo de 2 s. Os testes mandam `DELETE` e `UPDATE` direto para essa camada, sem passar pelo validador, e o banco recusa.

O texto para SQL **não está ligado ao bot**. Ele só entra se ganhar das ferramentas fixas no eval abaixo ([ADR 0003](docs/adr/0003-ferramentas-fixas-e-texto-para-sql.md)).

## Evals

Os evals rodam contra a base fictícia com "hoje" fixo, então são reproduzíveis. Cada execução grava um arquivo em `evals/resultados/`.

### 1. Escolha da ferramenta

`evals/casos.yaml` tem 31 perguntas com a ferramenta e os argumentos esperados, incluindo pedidos de conselho (o bot deve recusar) e perguntas ambíguas (o bot deve pedir esclarecimento).

```powershell
python -m uv run python -m evals.run --provider groq
```

O comando sai com código 1 se o acerto ficar abaixo de `--min-acerto`, o que permite usá-lo no CI.

| Provedor | Ferramenta certa | Argumentos certos | Recusas certas | Latência média / p95 | Erros |
|---|---|---|---|---|---|
| Ollama `qwen3:14b` (PC local) | 90% | 87% | 88% | 58 s / 130 s | 3% (timeout) |

Fonte: [evals/resultados/2026-11-25-ollama.md](evals/resultados/2026-11-25-ollama.md).

### 2. Resposta final: ferramentas fixas x texto para SQL

`evals/respostas.yaml` tem 14 perguntas de valor e 3 pedidos de conselho. O eval roda as mesmas perguntas nos dois modos e confere se **o valor certo aparece na resposta final**. O gabarito não é digitado: é calculado pelo motor de consultas, que é testado.

```powershell
python -m uv run python -m evals.respostas --provider groq
```

Resultado no Ollama `qwen3:14b`, no PC local ([evals/resultados/2026-12-01-respostas-ollama.md](evals/resultados/2026-12-01-respostas-ollama.md)):

| Métrica | Ferramentas fixas | Texto para SQL |
|---|---|---|
| Resposta com o valor certo | **93%** (13 de 14) | 0% |
| Valor errado na resposta | 7% | 14% |
| Sem resposta (tempo esgotado) | 0% | 86% |
| Recusa certa (conselho) | 100% | 100% |
| Latência média / p95 | 108 s / 155 s | 206 s / 240 s |

Como ler:

- **O eval achou um defeito real.** Na primeira rodada, só 29% das respostas com ferramentas vinham certas e 64% eram barradas pela checagem de números. A causa: o bot mandava os valores em centavos (`437258`) e a IA tinha de converter para reais, ou seja, fazer conta. Depois da correção, o código passou a mandar `"R$ 4.372,58"`, e o acerto foi de 29% para 93%.
- **A checagem de números funcionou:** nenhum valor errado passou por ela na primeira rodada.
- **O texto para SQL não é conclusivo no PC local:** 12 das 14 perguntas estouraram o limite de 240 s, e as 2 que voltaram tinham o valor errado. A comparação justa precisa de um modelo de API.

Claude e Groq ainda não foram medidos: isso depende das chaves de API.

### 3. Gastos fora do padrão (sem IA, roda no CI)

O resumo avisa quando um gasto passa muito do normal daquele lugar. Uma regra simples foi comparada com um Isolation Forest (scikit-learn) usando como gabarito as anomalias plantadas na base fictícia. O parâmetro de cada método foi escolhido em 10 bases e o resultado vem de outras 20, que o ajuste não viu ([ADR 0007](docs/adr/0007-anomalias-por-regra-medida-contra-isolation-forest.md)):

| Método | Precisão | Recall | F1 | Falsos alarmes |
|---|---|---|---|---|
| **Regra: valor > 4 x a referência** (usada no bot) | 96% | 100% | **98%** | 5 |
| Isolation Forest (contaminação 2%) | 88% | 100% | 93% | 17 |

Fonte: [evals/resultados/2026-12-01-anomalias.md](evals/resultados/2026-12-01-anomalias.md). O CI reprova se o F1 do bot cair abaixo de 90%.

### 4. Previsão do saldo do fim do mês (sem IA, roda no CI)

O comando `/previsao` estima o saldo do mês. Backtest em 20 bases fictícias: cada mês é previsto só com os meses anteriores ([ADR 0008](docs/adr/0008-previsao-de-saldo-pelo-restante-medio.md)):

| Método | Erro médio no dia 10 | Erro médio no dia 25 | Erro médio geral |
|---|---|---|---|
| Ingênua (média dos meses anteriores) | R$ 737,01 | R$ 737,01 | R$ 737,01 |
| **Saldo até agora + restante médio** (usado no bot) | R$ 651,98 | R$ 242,85 | **R$ 584,98** |
| Regressão linear | R$ 884,18 | R$ 334,44 | R$ 700,73 |

A regressão perdeu para o método mais simples: com poucos meses de histórico, ela se ajusta ao ruído. Fonte: [evals/resultados/2026-12-01-previsao.md](evals/resultados/2026-12-01-previsao.md). O CI reprova se o bot errar mais que a previsão ingênua.

### 5. Roteador (regras sem IA, roda no CI)

`evals/roteamento.yaml` tem dois conjuntos: 58 mensagens que guiaram a escrita das regras e 24 escritas **depois**, com as regras congeladas ([ADR 0009](docs/adr/0009-roteador-hibrido.md)).

| Roteador | Acerto nas mensagens novas | Acerto nas mensagens que guiaram as regras |
|---|---|---|
| Só regras | **42%** | 98% |
| Regras + IA (Ollama `qwen3:14b`, PC local) | **100%** (24 de 24) | 97% |

As regras decoraram o primeiro conjunto. Mas, quando uma regra dispara, ela acerta 100% das vezes; ela só dispara em 45% das mensagens. Por isso o bot usa as regras quando disparam e a IA no resto. O CI reprova se a precisão das regras cair abaixo de 95%. Fontes: [só regras](evals/resultados/2026-12-01-roteamento.md) e [regras + IA](evals/resultados/2026-12-01-roteamento-ollama.md).

### 6. Categorização (regras sem IA, roda no CI)

200 descrições fictícias rotuladas, 100 de ajuste e 100 de teste ([ADR 0011](docs/adr/0011-categorizacao-regras-sugerem-usuario-decide.md)). No bot, palavras-chave e IA só **sugerem**; a categoria só é gravada quando o usuário escolhe.

| Método | Acurácia no teste | Custo por 1.000 transações |
|---|---|---|
| Só palavras-chave (cobrem 91%; o resto vira Outros) | 98% | 0 chamadas |
| Só IA (Ollama `qwen3:14b`, PC local) | 67% | 40 chamadas; 22 mil tokens de entrada, 53 mil de saída |
| Palavras-chave + IA no resto (Ollama) | 91% | 10 chamadas; 4 mil tokens de entrada, 8 mil de saída |

A IA local chamou farmácias, lojas de roupa e livrarias de "Mercado", e a combinação ficou abaixo das palavras-chave sozinhas. Por isso, no bot, a IA não grava categoria nenhuma. Falta medir com Claude ou Groq.

O número das regras é otimista: elas e o conjunto de teste foram escritos pela mesma pessoa. Fontes: [só regras](evals/resultados/2026-12-01-categorizacao.md) e [com IA](evals/resultados/2026-12-01-categorizacao-ollama.md).

## Decisões de arquitetura

As decisões estão registradas como ADRs em [docs/adr](docs/adr/README.md): por que a IA não calcula, por que SQL e não busca vetorial para gastos, ferramentas x texto para SQL, as três camadas do SQL, a máscara de dados pessoais, SQLite em produção com PostgreSQL no CI, e por que uma regra e um método simples venceram os modelos de ML nos evals, o roteador híbrido e a fila de aprovação.

## Banco de dados

- **SQLite em produção** (um usuário, uma VM pequena) e **PostgreSQL 17 no CI**: a suíte inteira roda nos dois ([ADR 0006](docs/adr/0006-sqlite-em-producao-postgres-no-ci.md)).
- **Migrations com Alembic**, aplicadas pelo bot ao iniciar. Um teste falha se as migrations e os modelos divergirem.

## Rodar localmente

```powershell
python -m pip install --user uv
python -m uv sync
copy .env.example .env    # preencha TELEGRAM_TOKEN e TELEGRAM_CHAT_ID
python -m uv run python -m finbot
```

- Testes: `python -m uv run pytest`
- Base demo com 12 meses fictícios: `python -m uv run python -m finbot.seed --db sqlite:///data/demo.db`
- Deploy numa VM grátis: [docs/deploy.md](docs/deploy.md)

## Segurança

- O bot só responde ao `TELEGRAM_CHAT_ID` configurado, em chat privado. Grupos e callbacks de outros chats são ignorados e registrados no log sem o conteúdo.
- Segredos ficam só no `.env`, que está no `.gitignore` desde o primeiro commit. O CI roda o `gitleaks` em todo push para a `main` e em todo pull request. O bot não abre porta, porque usa long polling. A API é opcional, exige token e escuta só em `127.0.0.1` por padrão.
- O CI fixa as Actions e a imagem do PostgreSQL por hash, e o Dependabot avisa das atualizações.
- Riscos aceitos:
  - Bots do Telegram não têm criptografia de ponta a ponta.
  - A pergunta que o próprio usuário digita vai para a IA sem máscara.
  - A heurística que decide se um Pix é para uma pessoa pode errar. Na dúvida, ela esconde o nome.

## Stack

Python 3.12 · python-telegram-bot 22 · FastAPI · MCP (SDK oficial) · SQLAlchemy 2 + Alembic · SQLite e PostgreSQL · sqlglot · scikit-learn · httpx · SDKs `anthropic` e `openai` (Groq/Ollama) · pytest, mypy e ruff · GitHub Actions · Docker.
