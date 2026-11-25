# Assistente financeiro pessoal: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Um bot de Telegram mono-usuário que importa as transações do Inter (Pluggy, OFX, lançamento manual), calcula totais, limites e metas definidos pelo usuário, envia resumos agendados e responde perguntas usando um LLM que só chama ferramentas e redige.

**Architecture:** Um processo Python. Adaptadores entregam `TransacaoNormalizada`, a ingestão grava no SQLite, e um motor determinístico (SQL) calcula tudo. A camada de IA fica atrás de `LLMProvider`, com fallback Claude → Groq → template fixo. O bot usa long polling, e o JobQueue do `python-telegram-bot` faz o agendamento.

**Tech Stack:** Python 3.12, uv, ruff, pytest (+ pytest-asyncio, respx, time-machine), SQLAlchemy 2, pydantic-settings, python-telegram-bot[job-queue] ≥ 21, httpx, ofxparse, anthropic, openai (para Groq e Ollama, que são compatíveis com OpenAI), PyYAML, Docker.

**Spec:** `docs/design/2026-11-24-assistente-financeiro-design.md`. Leia junto com este plano. Os números de seção citados abaixo (§N) são de lá.

## Global Constraints

- Python 3.12. Fuso `America/Sao_Paulo`. Moeda BRL.
- Valores sempre em **centavos inteiros**, negativo = saída (§6, §9).
- A IA nunca calcula números nem resolve datas: todo valor vem do motor, e todo período chega à ferramenta como identificador (`dia_atual`, `ontem`, `semana_atual`, `semana_anterior`, `mes_atual`, `mes_anterior`, `mes:AAAA-MM`, `semana:AAAA-MM-DD`).
- A IA não aconselha. Pedido de conselho → ferramenta `fora_do_escopo` → resposta com o que o bot faz (§2).
- Para o LLM vão só agregados ou o resultado da ferramenta. Nunca número de conta, CPF ou a lista crua de transações (§10, §12).
- Fallback `LLM_PROVIDERS=claude,groq` (ordem do `.env`) → template fixo. Logar o provedor que atendeu. Gemini fica de fora (§12).
- Segredos só no `.env` (no `.gitignore` antes do primeiro commit). `*.db` também no `.gitignore`. Nenhum dado real no repositório. Logs sem valores nem descrições reais.
- Bot só responde ao `TELEGRAM_CHAT_ID` configurado.
- Pagamento de fatura e transferência interna não contam como gasto. Parcela conta no mês em que cai. Estorno abate a categoria do mesmo estabelecimento (§9).
- Categorias, limites, metas e horários começam vazios ou com padrão desligado e são criados pelo usuário (§7). "Sem categoria" nunca vira categoria inventada.

## Review Focus

1. **Data do Pluggy em UTC perto da meia-noite.** Uma compra às 23:30 em São Paulo vem como dia seguinte em UTC. A data gravada tem que ser a local. Teste na Task 13.
2. **Transação pendente do Pluggy.** Uma `PENDING` que depois vira `POSTED` pode trocar de id, e aí seria contada duas vezes. Só ingerir `POSTED`. Teste na Task 13.
3. **Importar o mesmo OFX duas vezes, ou um OFX que cobre um período já trazido pelo Pluggy.** A segunda importação gera zero transações novas, e a sobreposição gera suspeitas, não duplicatas. Testes nas Tasks 5 e 6.
4. **Ciclo `dia_fixo` em 29, 30 ou 31 com fevereiro; mudança de ciclo.** O dia é ajustado para o último dia do mês, sem lacuna nem sobreposição entre ciclos, e os períodos passados são recalculados. Teste na Task 4.
5. **Chat não autorizado:** outra pessoa, um grupo onde alguém adicionou o bot ou um callback de botão vindo de outro chat. Tudo é ignorado e logado sem conteúdo. Teste na Task 10.

---

## Estrutura de arquivos

```
pyproject.toml  .gitignore  .env.example  Dockerfile  compose.yaml
src/finbot/
  __main__.py            # monta e roda o bot
  config.py              # Settings (.env)
  dinheiro.py            # centavos <-> texto
  periodos.py            # identificador de período -> Intervalo, usando o ciclo
  db/models.py  db/session.py
  sources/base.py        # TransacaoNormalizada
  sources/ofx.py  sources/manual.py  sources/pluggy.py
  ingest/classificar.py  ingest/categorizar.py  ingest/dedup.py  ingest/pipeline.py
  engine/consultas.py    # funções de consulta (também são as ferramentas da IA)
  engine/resumos.py      # monta o dict de cada resumo
  ai/provider.py  ai/claude.py  ai/openai_compat.py  ai/cadeia.py
  ai/ferramentas.py      # esquemas + despacho para engine.consultas
  ai/redacao.py  ai/template.py
  bot/auth.py  bot/onboarding.py  bot/comandos.py  bot/categorizacao.py
  bot/conversa.py  bot/importar.py  bot/agenda.py
  backup.py
scripts/seed.py
evals/casos.yaml  evals/run.py  evals/resultados/
tests/fixtures/{inter_exemplo.ofx, pluggy_transacoes.json}
tests/...                # espelha src/finbot
docs/deploy.md
```

---

## Fase 0: base

### Task 1: Projeto, configuração e repositório

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `src/finbot/__init__.py`, `src/finbot/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `Settings` (pydantic-settings, lê `.env`) com `telegram_token: SecretStr`, `telegram_chat_id: int`, `database_url: str = "sqlite:///data/finbot.db"`, `tz: str = "America/Sao_Paulo"`, `llm_providers: list[str] = []`, `anthropic_api_key: SecretStr | None`, `claude_model: str = "claude-haiku-5-5"`, `groq_api_key: SecretStr | None`, `groq_model: str | None`, `ollama_url: str = "http://localhost:11434/v1"`, `ollama_model: str | None`, `pluggy_client_id / pluggy_client_secret: SecretStr | None`, `pluggy_item_id: str | None`, `backup_dir: str = "data/backups"`, `backup_manter: int = 14`. Função `get_settings() -> Settings`.

- [ ] **Step 1:** `git init`. Escrever o `.gitignore` com `.env`, `*.db`, `data/`, `.venv/`, `__pycache__/` e `evals/resultados/*-real*`. Fazer o commit só do `.gitignore`, antes de qualquer outro arquivo.
- [ ] **Step 2:** `uv init --package --name finbot`, e depois `uv add` das dependências do Tech Stack e `uv add --dev ruff pytest pytest-asyncio respx time-machine`. No `pyproject.toml`, `requires-python = ">=3.12"`.
- [ ] **Step 3: Teste que falha**

```python
def test_le_chat_id_e_lista_de_provedores(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    monkeypatch.setenv("LLM_PROVIDERS", "claude,groq")
    s = Settings(_env_file=None)
    assert s.telegram_chat_id == 123 and s.llm_providers == ["claude", "groq"]

def test_sem_token_falha(monkeypatch):
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
```

- [ ] **Step 4:** `uv run pytest tests/test_config.py -v` → FAIL (import).
- [ ] **Step 5:** Implementar `config.py`. `LLM_PROVIDERS` é separado por vírgula (usar um validator `mode="before"`). Escrever o `.env.example` com todas as chaves, sem valores.
- [ ] **Step 6:** `uv run pytest -v && uv run ruff check .` → PASS.
- [ ] **Step 7:** Commit `chore: estrutura do projeto e configuração`.

---

## Fase 1: núcleo (sem rede)

### Task 2: Dinheiro

**Files:** Create `src/finbot/dinheiro.py`. Test `tests/test_dinheiro.py`.

**Interfaces:**
- Produces: `parse_valor(texto: str) -> int` (centavos, sempre positivo, `ValueError` se inválido). `formatar(centavos: int) -> str` (`"R$ 1.234,56"`, negativo como `"-R$ 32,00"`).

- [ ] **Step 1: Testes**

```python
@pytest.mark.parametrize("txt,esperado", [
    ("32", 3200), ("32,5", 3250), ("32,50", 3250), ("32.50", 3250),
    ("1.234,56", 123456), ("R$ 1.234,56", 123456), ("1234", 123400), ("0,99", 99),
])
def test_parse_valor(txt, esperado): assert parse_valor(txt) == esperado

@pytest.mark.parametrize("txt", ["", "abc", "1,2,3", "-5", "0"])
def test_parse_invalido(txt):
    with pytest.raises(ValueError): parse_valor(txt)

def test_formatar():
    assert formatar(123456) == "R$ 1.234,56"
    assert formatar(-3200) == "-R$ 32,00"
```

- [ ] **Step 2:** Rodar → FAIL.
- [ ] **Step 3:** Implementar. Regra para o ponto: `"32.50"` (ponto seguido de exatamente 2 dígitos no fim, sem vírgula) é decimal. Fora isso, o ponto é separador de milhar. Usar `Decimal`, nunca `float`.
- [ ] **Step 4:** Rodar → PASS. Commit `feat: parse e formatação de valores em centavos`.

### Task 3: Modelo de dados

**Files:** Create `src/finbot/db/models.py`, `src/finbot/db/session.py`. Test `tests/db/test_models.py`.

**Interfaces:**
- Produces (SQLAlchemy 2, `Mapped[...]`):
  - `Transacao`: `id`, `fonte: str` (`pluggy|ofx|manual`), `id_externo: str`, `data: date` (local), `valor: int`, `descricao: str`, `estabelecimento: str`, `categoria_id: int | None`, `tipo: str` (`gasto|receita|transferencia_interna|pagamento_fatura`), `conta: str`, `parcela: str | None` (ex.: `"3/12"`), `suspeita_de: int | None` (FK para `Transacao`), `criado_em: datetime`. `UniqueConstraint("fonte", "id_externo")`. Índice em `(data, tipo)`.
  - `Categoria`: `id`, `nome` (único, sem diferenciar maiúsculas), `limite_mensal: int | None`, `ativa: bool = True`.
  - `RegraCategorizacao`: `id`, `padrao: str` (estabelecimento normalizado), `categoria_id: int | None`, `tipo: str | None` (uma regra pode forçar o tipo, ex.: transferência interna).
  - `Meta`: `id`, `descricao`, `tipo: str` (`gasto_maximo|economia`), `valor: int`, `categoria_id: int | None`.
  - `Config` (linha única): `ciclo_tipo: str = "calendario"`, `ciclo_dia: int = 1`, `semana_inicio: int = 0` (0 = segunda), `alerta_pct: int = 80`, `resumo_diario / resumo_semanal / resumo_mensal: str | None` (`"HH:MM"`, `None` = desligado), `onboarding_ok: bool = False`, `alertas_enviados: str = "{}"` (JSON `{categoria_id: periodo_id}`).
  - `ResumoEnviado`: `tipo`, `periodo_id`, `enviado_em`. Único `(tipo, periodo_id)`.
  - `session.py`: `criar_engine(url: str) -> Engine`, `init_db(engine) -> None` (cria tabelas e a linha de `Config`), `SessionLocal` (sessionmaker).

- [ ] **Step 1: Testes** (SQLite em memória, fixture `sessao` em `tests/conftest.py`, reaproveitada por todas as tasks seguintes):
  - `test_unicidade_fonte_id_externo`: inserir duas vezes `("ofx","A1")` → `IntegrityError`. O par `("pluggy","A1")` é aceito.
  - `test_init_db_cria_config_padrao`: `Config` com `ciclo_tipo == "calendario"` e `alerta_pct == 80`, e `init_db` chamado duas vezes não duplica a linha.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS. **Step 5:** Commit `feat: modelo de dados`.

### Task 4: Períodos e ciclo

**Files:** Create `src/finbot/periodos.py`. Test `tests/test_periodos.py`.

**Interfaces:**
- Produces: `@dataclass(frozen=True) Ciclo(tipo: str, dia: int, semana_inicio: int)`. `@dataclass(frozen=True) Intervalo(inicio: date, fim: date, periodo_id: str)` (o `fim` é exclusivo). `resolver(periodo_id: str, hoje: date, ciclo: Ciclo) -> Intervalo` (`ValueError` se o id for inválido). `anterior(iv: Intervalo, ciclo: Ciclo) -> Intervalo`. `PERIODOS_VALIDOS` (a lista da Global Constraints, para os esquemas da IA). `ciclo_de(config: Config) -> Ciclo`.

- [ ] **Step 1: Testes**

```python
CAL = Ciclo("calendario", 1, 0); D5 = Ciclo("dia_fixo", 5, 0); D31 = Ciclo("dia_fixo", 31, 0)

def test_mes_atual_calendario():
    assert resolver("mes_atual", date(2026,11,25), CAL)[:2] == (date(2026,11,1), date(2026,12,1))
def test_mes_atual_dia_fixo_antes_do_dia():
    assert resolver("mes_atual", date(2026,11,3), D5)[:2] == (date(2026,10,5), date(2026,11,5))
def test_mes_nomeado_dia_fixo():
    assert resolver("mes:2026-10", date(2026,11,25), D5)[:2] == (date(2026,10,5), date(2026,11,5))
def test_dia_31_em_fevereiro_sem_lacuna():
    fev = resolver("mes:2026-02", date(2026,3,10), D31)
    mar = resolver("mes:2026-03", date(2026,3,10), D31)
    assert fev.inicio == date(2026,2,28) and fev.fim == mar.inicio == date(2026,3,31)
def test_semana_inicio_domingo():
    iv = resolver("semana_atual", date(2026,11,25), Ciclo("calendario",1,6))  # 25/11/2026 é quarta
    assert (iv.inicio, iv.fim) == (date(2026,11,22), date(2026,11,29))
def test_ontem_e_anterior():
    iv = resolver("mes_atual", date(2026,1,10), CAL)
    assert anterior(iv, CAL)[:2] == (date(2025,12,1), date(2026,1,1))
    assert resolver("ontem", date(2026,1,1), CAL)[:2] == (date(2025,12,31), date(2026,1,1))
def test_id_invalido():
    with pytest.raises(ValueError): resolver("ano_passado", date(2026,1,1), CAL)
```

(`Intervalo` precisa ser indexável, ou os testes comparam `(iv.inicio, iv.fim)`. Escolha uma das duas formas e use em todo lugar.)

- [ ] **Step 2:** Rodar → FAIL.
- [ ] **Step 3:** Implementar. Regra do dia fixo: o ciclo do mês M começa em `min(dia, último_dia(M))`, e `mes:AAAA-MM` é o ciclo que **começa** em M. Mudar o ciclo não toca em transações, porque tudo é recalculado a cada consulta (§6).
- [ ] **Step 4:** Rodar → PASS. Commit `feat: resolução de períodos com ciclo configurável`.

### Task 5: Transação normalizada e ingestão

**Files:** Create `src/finbot/sources/base.py`, `src/finbot/ingest/{classificar,categorizar,dedup,pipeline}.py`. Test `tests/ingest/test_pipeline.py`.

**Interfaces:**
- Consumes: modelos (Task 3).
- Produces:
  - `@dataclass TransacaoNormalizada(fonte, id_externo, data: date, valor: int, descricao: str, conta: str, parcela: str | None = None, dica_tipo: str | None = None, dica_categoria: str | None = None)`
  - `normalizar_estabelecimento(descricao: str) -> str`: tudo maiúsculo, sem acentos, sem prefixos de meio de pagamento (`PIX ENVIADO`, `COMPRA NO DEBITO`, `PAG*`, `IFD*` etc.), sem datas, códigos e sufixos de cidade nem a parcela (`3/12`). A lista de prefixos fica numa constante no módulo.
  - `classificar_tipo(t, regras) -> str`: (1) uma regra com `tipo` que casa com o estabelecimento ganha; (2) senão `dica_tipo` do adaptador; (3) senão padrões de fatura (`PAGAMENTO FATURA`, `PAG FATURA`, `PAGTO FATURA`) → `pagamento_fatura`; (4) senão o sinal do valor (`<0` → `gasto`, `>0` → `receita`). Estorno é `receita`.
  - `categorizar(estabelecimento, regras) -> int | None`: só por regra do usuário (casamento exato do padrão, depois "contém"). A `dica_categoria` nunca vira `categoria_id`: ela só é guardada para aparecer como sugestão no botão.
  - `achar_suspeita(sessao, t) -> int | None`: transação de **outra** fonte com o mesmo valor, data a ±1 dia e estabelecimento igual ou contido.
  - `ingerir(sessao, itens: list[TransacaoNormalizada]) -> ResultadoIngestao(novas: list[int], repetidas: int, suspeitas: list[int], sem_categoria: list[int])`. As repetidas (mesmo `(fonte, id_externo)`) são puladas. As suspeitas são gravadas com `suspeita_de` preenchido e **não contam** nas consultas até o usuário decidir (Task 11).

- [ ] **Step 1: Testes**
  - `test_reingestao_nao_duplica`: ingerir a mesma lista duas vezes → na segunda vez, `novas == []` e `repetidas == len(lista)`.
  - `test_fatura_nao_e_gasto`: `"PAGAMENTO FATURA INTER"`, -150000 → `tipo == "pagamento_fatura"`.
  - `test_regra_de_tipo_vence`: regra `padrao="FULANO DA SILVA", tipo="transferencia_interna"` + `"PIX ENVIADO FULANO DA SILVA"` → `transferencia_interna`.
  - `test_estorno_herda_categoria_do_estabelecimento`: regra `IFOOD → Delivery`, estorno `"ESTORNO IFOOD"` +3200 → `tipo == "receita"`, categoria Delivery.
  - `test_dica_do_pluggy_nao_vira_categoria`: `dica_categoria="Food"`, sem regra → `categoria_id is None` e o id aparece em `sem_categoria`.
  - `test_manual_e_pluggy_mesma_compra_vira_suspeita`: manual `ALMOCO RESTAURANTE X` -3200 no dia 10 + pluggy `RESTAURANTE X` -3200 no dia 10 → o segundo entra em `suspeitas`.
  - `test_normalizar_remove_parcela_e_prefixo`: `"COMPRA NO CREDITO MAGAZINE LUIZA 03/12"` → `"MAGAZINE LUIZA"`.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS. **Step 5:** Commit `feat: ingestão com deduplicação, tipo e categorização`.

### Task 6: Adaptador OFX

**Files:** Create `src/finbot/sources/ofx.py`, `tests/fixtures/inter_exemplo.ofx` (**fictício**, mas no mesmo formato do OFX real do Inter: SGML, cabeçalho e encoding iguais, com nomes e valores trocados). Test `tests/sources/test_ofx.py`.

**Interfaces:**
- Produces: `ler_ofx(conteudo: bytes, conta: str) -> list[TransacaoNormalizada]` (`fonte="ofx"`, `id_externo=FITID`, `valor` em centavos, `data` = data local do `DTPOSTED`).

- [ ] **Step 1:** Exportar o OFX real do Inter (checklist do dia 1, item 6), olhar a estrutura e escrever a fixture fictícia com: 1 compra, 1 Pix recebido, 1 pagamento de fatura, 1 caractere acentuado na descrição. **O OFX real não entra no repositório.**
- [ ] **Step 2: Testes**: 4 transações. A compra com `valor < 0` em centavos exatos. O acento é lido sem erro de encoding. `ler_ofx` seguido de `ingerir` duas vezes → a segunda vez dá 0 novas.
- [ ] **Step 3:** Rodar → FAIL. **Step 4:** Implementar com `ofxparse`. Se ele falhar com o arquivo do Inter, decodificar com o `CHARSET` do cabeçalho antes. **Step 5:** Rodar → PASS. Commit `feat: importação de OFX`.

### Task 7: Lançamento manual por texto

**Files:** Create `src/finbot/sources/manual.py`. Test `tests/sources/test_manual.py`.

**Interfaces:**
- Produces: `parse_lancamento(texto: str, hoje: date) -> list[TransacaoNormalizada] | ErroLancamento(motivo: str)`. `fonte="manual"`, `id_externo=uuid4().hex`, `conta="dinheiro"`, valor negativo.

- [ ] **Step 1: Testes**
  - `"almoço 32"` → 1 transação, -3200, descrição `"almoço"`, data de hoje.
  - `"uber 18,90 ontem"` → data de ontem.
  - `"mercado 250,00 12/11"` → data 12/11 do ano de `hoje`. Se a data ficar no futuro, usar o ano anterior.
  - `"tv 1200 em 12x"` → 12 transações de -10000, parcelas `"1/12"`…`"12/12"`, datas mês a mês a partir de hoje. `"100 em 3x"` → parcelas 3333, 3333 e 3334 (a última absorve o resto).
  - `"32"` e `"almoço"` → `ErroLancamento`.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar com regex: `<descrição> <valor> [em Nx] [ontem|DD/MM]`. O valor passa por `parse_valor`. **Step 4:** Rodar → PASS. Commit `feat: lançamento manual por texto`.

### Task 8: Motor de consultas

**Files:** Create `src/finbot/engine/consultas.py`. Test `tests/engine/test_consultas.py`.

**Interfaces:**
- Consumes: `resolver`, `anterior`, `ciclo_de` (Task 4), modelos.
- Produces (todas recebem `sessao, periodo_id: str, hoje: date` primeiro, e devolvem dicts só com tipos JSON, valores em centavos):
  - `gasto_total(..., categoria: str | None = None, estabelecimento: str | None = None) -> {"periodo": {...}, "total": int, "qtd": int}`
  - `gasto_por_categoria(...) -> {"periodo", "categorias": [{"categoria": str, "total": int}], "sem_categoria": int}` (ordenado decrescente; "sem categoria" vem separado)
  - `comparar_periodos(..., categoria: str | None = None) -> {"atual": int, "anterior": int, "variacao_pct": float | None, "por_categoria": [{"categoria", "atual", "anterior", "variacao_pct"}]}`
  - `status_limites(...) -> [{"categoria", "gasto": int, "limite": int, "pct": int, "dias_restantes": int}]` (só categorias com limite)
  - `status_metas(...) -> [{"descricao", "tipo", "valor": int, "atual": int, "faltam": int, "atingida": bool}]`
  - `maiores_gastos(..., n: int = 5) -> [{"data", "estabelecimento", "valor": int, "categoria": str | None}]`
  - `entradas_saidas(...) -> {"entradas": int, "saidas": int, "saldo": int}`
  - O `"periodo"` do retorno é `{"id", "inicio", "fim"}`, para a IA citar as datas sem calcular nada.
  - `CategoriaInexistente(nome, existentes: list[str])` (exceção), lançada quando a `categoria` não existe.
- **Regras de soma:** gasto = `tipo == "gasto"` (valor negativo, retornado positivo) menos as `receita` **da mesma categoria** (estornos). `transferencia_interna`, `pagamento_fatura` e transações com `suspeita_de` preenchido ficam fora. Em `entradas_saidas`, as receitas sem categoria de gasto são entradas.

- [ ] **Step 1: Testes** (fixture com uma base pequena e conhecida: 3 categorias, Mercado com limite de 80000, ~15 transações, incluindo 1 fatura, 1 transferência interna, 1 estorno e 1 suspeita):
  - `test_fatura_transferencia_e_suspeita_fora_do_total`
  - `test_estorno_abate_categoria`
  - `test_limite_pct_e_dias_restantes`: Mercado 64000/80000 → `pct == 80`, e `dias_restantes` é calculado pelo ciclo.
  - `test_variacao_com_anterior_zero_e_none`
  - `test_categoria_inexistente_lista_as_existentes`
  - `test_mesma_consulta_com_ciclo_diferente`: mudar `Config.ciclo_tipo` para `dia_fixo` dia 5 muda o total de `mes_atual` como esperado.
  - `test_meta_economia`: `entradas - saidas` contra o valor da meta.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar em SQL agregado (`func.sum`, `group_by`), sem carregar transações em Python. **Step 4:** Rodar → PASS. Commit `feat: motor de consultas`.

### Task 9: Resumos e template fixo

**Files:** Create `src/finbot/engine/resumos.py`, `src/finbot/ai/template.py`. Test `tests/engine/test_resumos.py`, `tests/ai/test_template.py`.

**Interfaces:**
- Consumes: Task 8.
- Produces: `montar_resumo(sessao, tipo: Literal["diario","semanal","mensal"], hoje: date) -> dict` com o conteúdo da §8:
  - o diário cobre `ontem` (por causa do sync diário do Pluggy, §3)
  - o semanal cobre `semana_anterior`
  - o mensal cobre `mes_anterior`
  - campos `"tipo"`, `"periodo"`, `"sem_dados": bool`, e os blocos de cada tipo (`"total"`, `"maiores"`, `"alertas"`, `"por_categoria"`, `"comparacao"`, `"limites"`, `"metas"`, `"entradas_saidas"`, `"sem_categoria_lista"`)
  - `"fatos"`: lista de frases prontas, geradas por código, só a partir das regras do usuário (§7), por exemplo `"Mercado: R$ 640,00 de R$ 800,00 (80%) com 9 dias para acabar o mês."`
- Produces: `renderizar_template(resumo: dict) -> str` (texto em HTML do Telegram, sem IA, usado no fallback).

- [ ] **Step 1: Testes:** sem transações → `sem_dados is True`, e o template diz "Nada sincronizado para <data>.". O mensal tem `entradas_saidas` e a lista sem categoria. O texto dos `fatos` bate com o exemplo da §7 para a base da Task 8. O template não tem nenhum número que não esteja no dict (comparar cada `R$` do texto com `formatar` dos valores do dict).
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS. Commit `feat: resumos estruturados e template sem IA`.

---

## Fase 2: bot

### Task 10: Esqueleto do bot, allowlist e onboarding

**Files:** Create `src/finbot/__main__.py`, `src/finbot/bot/{auth,onboarding}.py`. Test `tests/bot/test_auth.py`, `tests/bot/test_onboarding.py`.

**Interfaces:**
- Produces: `montar_app(settings, sessionmaker) -> telegram.ext.Application` (guarda o `sessionmaker` em `app.bot_data["db"]`). `autorizado(update, chat_id: int) -> bool`, registrado como `TypeHandler` no grupo `-1` que lança `ApplicationHandlerStop` para chats não autorizados e loga só `chat_id` e o tipo do update. Onboarding com `ConversationHandler` em `/start` e `/config`: ciclo (botões "Calendário" / "Dia fixo" → dia 1–31), semana (segunda/domingo), horários (diário/semanal/mensal: `HH:MM` ou "desligado"), % de alerta. No fim grava `Config` e `onboarding_ok=True`.

- [ ] **Step 1: Testes** (construir objetos `Update` com `Update.de_json` e um bot fake; não chamar a API do Telegram):
  - `test_mensagem_de_outro_chat_e_ignorada_e_logada_sem_texto` (caplog: o texto da mensagem não aparece no log)
  - `test_callback_de_outro_chat_e_ignorado`
  - `test_grupo_e_ignorado` (`chat.type == "group"`, mesmo que algum id coincida)
  - `test_onboarding_grava_config`: chamar os handlers dos estados em sequência → `Config(ciclo_tipo="dia_fixo", ciclo_dia=5, resumo_diario="08:00", alerta_pct=80, onboarding_ok=True)`
  - `test_horario_invalido_pede_de_novo` (`"25:00"`, `"8h"`)
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. O `__main__` chama `init_db` e `app.run_polling()`. **Step 4:** Rodar → PASS.
- [ ] **Step 5: Teste manual:** com o `.env` real, `uv run python -m finbot`, mandar `/start` pelo celular e completar o onboarding. Pedir para outra conta mandar mensagem ao bot → nenhuma resposta.
- [ ] **Step 6:** Commit `feat: bot com allowlist e configuração inicial`.

### Task 11: Comandos, categorização, lançamento manual e importação de OFX

**Files:** Create `src/finbot/bot/{comandos,categorizacao,importar}.py`. Test `tests/bot/test_comandos.py`, `tests/bot/test_categorizacao.py`, `tests/bot/test_importar.py`.

**Interfaces:**
- Consumes: Tasks 5, 6, 7, 8, 9.
- Produces:
  - Comandos: `/categoria nova <nome>`, `/categorias`, `/limite <categoria> <valor|remover>`, `/meta gasto <categoria> <valor>`, `/meta economia <valor>`, `/metas`, `/resumo [dia|semana|mes]`, `/ajuda`.
  - `perguntar_categorias(context, resultado: ResultadoIngestao) -> None`: para cada id em `sem_categoria`, manda uma mensagem com o estabelecimento, o valor, a sugestão (`dica_categoria`, marcada como "sugestão") e botões inline com as categorias, "+ Nova" e "Transferência minha". `callback_data` = `"cat:<transacao_id>:<categoria_id|nova|ti>"`. Ao escolher, cria a `RegraCategorizacao` para o estabelecimento e aplica a regra às outras transações sem categoria do mesmo estabelecimento.
  - `perguntar_suspeitas(context, ids)`: botões "É a mesma (manter só uma)" / "São diferentes". Na primeira opção, apaga a transação **manual** do par (ou a de OFX, se o par for OFX × Pluggy); a de origem automática é mantida. Na segunda, limpa `suspeita_de`.
  - Texto livre: se `parse_lancamento` der certo → grava e confirma. Se der `ErroLancamento` → vai para a conversa com a IA (Task 15). Até a Task 15 existir, responde `/ajuda`.
  - Documento `.ofx` recebido → `ler_ofx` → `ingerir` → resposta "N novas, M repetidas, K para revisar" → perguntas.
  - `bot/categorizacao.py` exporta `processar_resultado(context, resultado)`, que chama as duas perguntas acima. A Task 13 usa essa função.

- [ ] **Step 1: Testes:**
  - `test_escolher_categoria_cria_regra_e_aplica_nas_irmas`
  - `test_limite_em_categoria_inexistente_lista_existentes`
  - `test_suspeita_mesma_remove_a_manual`
  - `test_ofx_duas_vezes_responde_zero_novas`
  - `test_callback_data_cabe_em_64_bytes` (limite do Telegram)
  - `test_lancamento_parcelado_confirma_12_parcelas`
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS.
- [ ] **Step 5: Teste manual:** criar 2 categorias, mandar "almoço 32", importar o OFX real (o bot pergunta as categorias) e rodar `/resumo mes`.
- [ ] **Step 6:** Commit `feat: comandos, categorização por botões e importação de OFX`.

### Task 12: Agenda de resumos e alertas

**Files:** Create `src/finbot/bot/agenda.py`. Test `tests/bot/test_agenda.py`.

**Interfaces:**
- Consumes: Task 9 (`montar_resumo`, `renderizar_template`), Task 15 (`redigir`), quando existir. Até lá usa o template.
- Produces:
  - `agendar(app) -> None`: lê a `Config` e cria `run_daily` (diário, todo dia), semanal (no dia de início da semana) e mensal (no dia de início do ciclo; nos dias 29–31, o job roda todo dia e só envia se `hoje == inicio do ciclo`), no fuso `America/Sao_Paulo`. Deve ser chamada de novo quando o `/config` muda os horários.
  - `enviar_resumo(app, tipo, hoje) -> bool`: idempotente por `ResumoEnviado(tipo, periodo_id)`.
  - `enviar_pendentes(app, agora: datetime) -> list[str]`: na inicialização, envia os resumos cujo horário já passou e que não estão em `ResumoEnviado` para o período mais recente.
  - `checar_alertas(sessao, hoje) -> list[str]`: categorias que cruzaram `alerta_pct` no período atual e ainda não foram avisadas nesse período (`Config.alertas_enviados`). Chamada depois de cada ingestão.

- [ ] **Step 1: Testes** (time-machine para fixar o relógio):
  - `test_resumo_nao_e_enviado_duas_vezes`
  - `test_pendente_apos_reinicio_e_enviado`: diário às 08:00, o processo sobe às 10:00 sem registro → envia. Sobe às 07:00 → não envia.
  - `test_alerta_uma_vez_por_periodo`
  - `test_resumo_desligado_nao_agenda`
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS. Commit `feat: resumos agendados, pendentes e alertas de limite`.

---

## Fase 3: Pluggy

### Task 13: Adaptador e sync do Pluggy

**Files:** Create `src/finbot/sources/pluggy.py`, `tests/fixtures/pluggy_transacoes.json`. Modify `src/finbot/bot/agenda.py` (job de sync). Test `tests/sources/test_pluggy.py`.

**Interfaces:**
- Produces: `ClientePluggy(client_id, client_secret, http: httpx.AsyncClient)` com `async autenticar()`, `async contas(item_id) -> list[dict]`, `async transacoes(conta_id, desde: date, ate: date) -> list[dict]` (todas as páginas) e `async status_item(item_id) -> str`. `converter(tx: dict, conta: dict, tz: ZoneInfo) -> TransacaoNormalizada | None` (`None` para pendente). `async sincronizar(sessao, cliente, item_id, hoje) -> ResultadoIngestao` (janela de `hoje - 7 dias` até `hoje`, porque as repetidas já são puladas). `ConexaoExpirada` (exceção).

- [ ] **Step 1: Conferir a API na documentação oficial** com Context7 ou docs.pluggy.ai, sem confiar na memória. Anotar no topo do módulo, com o link: o endpoint de autenticação e o header da key; a paginação de `/transactions`; o nome e o sinal do campo de valor para conta corrente e para cartão de crédito; os campos de status (`PENDING`/`POSTED`), de parcela (número/total) e de categoria sugerida; o formato de `date` (timezone); os status de item que indicam reconexão. Montar `pluggy_transacoes.json` a partir dos exemplos da documentação, com dados fictícios.
- [ ] **Step 2: Testes** (respx para o HTTP):
  - `test_data_utc_perto_da_meia_noite_vira_data_local`: `2026-11-11T02:30:00Z` → `date(2026,11,10)`
  - `test_pendente_e_ignorada`
  - `test_parcela_preenchida`: `"3/12"`, valor da parcela
  - `test_compra_no_cartao_e_saida_negativa` (de acordo com o sinal anotado no Step 1)
  - `test_paginacao_busca_todas`
  - `test_item_expirado_lanca_conexao_expirada`
  - `test_sync_duas_vezes_nao_duplica`
- [ ] **Step 3:** Rodar → FAIL. **Step 4:** Implementar. Um job diário de sync (horário fixo, 06:00) chama `sincronizar`, depois `processar_resultado` (Task 11) e `checar_alertas` (Task 12). Se der `ConexaoExpirada`, manda uma mensagem com o link meu.pluggy.ai e a instrução de reconectar, uma vez por dia. Erros de rede são logados e o job tenta de novo no dia seguinte.
- [ ] **Step 5:** Rodar → PASS. **Teste manual:** sync real com `PLUGGY_*` no `.env` e conferir 3 transações contra o app do Inter (data, valor, sinal).
- [ ] **Step 6:** Commit `feat: sincronização diária com o Meu Pluggy`.

---

## Fase 4: IA

### Task 14: Provedores de LLM e cadeia de fallback

**Files:** Create `src/finbot/ai/{provider,claude,openai_compat,cadeia}.py`. Test `tests/ai/test_cadeia.py`, `tests/ai/test_provedores.py`.

**Interfaces:**
- Produces:
  - `Ferramenta(nome: str, descricao: str, parametros: dict)` (JSON Schema)
  - `ChamadaFerramenta(nome: str, argumentos: dict)`
  - `RespostaLLM(texto: str | None, chamadas: list[ChamadaFerramenta], provedor: str, latencia_ms: int)`
  - `class LLMProvider(Protocol): nome: str; async def gerar(self, sistema: str, mensagens: list[dict], ferramentas: list[Ferramenta] | None = None) -> RespostaLLM`
  - `ProvedorClaude(api_key, modelo)` (SDK `anthropic`, async) e `ProvedorOpenAICompat(nome, base_url, api_key, modelo)` (SDK `openai`: Groq em `https://api.groq.com/openai/v1`, Ollama em `settings.ollama_url`)
  - `ErroProvedor(provedor, motivo: Literal["cota","auth","timeout","outro"])`
  - `CadeiaLLM(provedores: list[LLMProvider])` com `async gerar(...) -> RespostaLLM` (tenta em ordem, loga `provedor` e `motivo`, e lança `SemProvedor` se todos falharem). `montar_cadeia(settings) -> CadeiaLLM` (provedores sem key são pulados).
  - O formato interno das mensagens é o da Anthropic (`role`, `content` com blocos `tool_use`/`tool_result`). `ProvedorOpenAICompat` converte na ida e na volta.

- [ ] **Step 1: Conferir na documentação atual** (skill `claude-api` para o Claude; docs do Groq) o formato de tool use, o modelo do Groq com tool calling (gravar no `.env.example` como comentário, não como padrão no código) e os códigos de erro de cota (429) e de key inválida/revogada (401/403). **Ler a política de dados do Groq antes de usar dados reais** (§12). Se ela permitir treino com os dados da API, avisar o Bruno antes de seguir.
- [ ] **Step 2: Testes** (provedores fake na cadeia; respx para os SDKs):
  - `test_cai_para_o_proximo_em_429`
  - `test_key_revogada_cai_para_o_proximo` (401)
  - `test_todos_falham_lanca_sem_provedor`
  - `test_log_tem_provedor_e_nao_tem_conteudo`
  - `test_openai_compat_converte_tool_call_para_chamada_ferramenta`
  - `test_timeout_de_20s_vira_erro_timeout`
- [ ] **Step 3:** Rodar → FAIL. **Step 4:** Implementar. **Step 5:** Rodar → PASS. Commit `feat: provedores de LLM com fallback`.

### Task 15: Ferramentas, conversa e redação de resumos

**Files:** Create `src/finbot/ai/{ferramentas,redacao}.py`, `src/finbot/bot/conversa.py`. Modify `bot/comandos.py` (o texto livre que falha no parse vai para a conversa) e `bot/agenda.py` (resumo via `redigir`). Test `tests/ai/test_ferramentas.py`, `tests/ai/test_redacao.py`, `tests/bot/test_conversa.py`.

**Interfaces:**
- Consumes: Task 8 (cada consulta é uma ferramenta), Task 14.
- Produces:
  - `FERRAMENTAS: list[Ferramenta]`: uma para cada função de `engine.consultas` (com `periodo_id` como `enum` de `PERIODOS_VALIDOS` mais `pattern` para `mes:`/`semana:`, e a categoria como `enum` montado na hora com as categorias do usuário), mais `pedir_esclarecimento(pergunta: str)` e `fora_do_escopo(motivo: Literal["conselho","outro"])`.
  - `executar(sessao, chamada: ChamadaFerramenta, hoje) -> dict` (valida os argumentos; `CategoriaInexistente` vira `{"erro": ..., "existentes": [...]}`).
  - `async responder(sessao, cadeia, pergunta: str, hoje) -> str`: no máximo 3 rodadas de ferramenta. Se não houver chamada nem texto, ou se der `SemProvedor`, responde com o texto de `/ajuda`. `fora_do_escopo` → resposta fixa (sem gerar texto) que explica o que o bot faz.
  - `SISTEMA_CONVERSA` e `SISTEMA_RESUMO` (prompts, texto livre do implementador, respeitando a §7 e os anti-objetivos: não aconselhar; citar só números do resultado; não calcular).
  - `async redigir(cadeia, resumo: dict) -> str`: manda **só** o dict do resumo, sem a lista de transações (exceto `maiores`, que leva estabelecimento e valor). Faz uma checagem de números: cada valor `R$` do texto gerado tem que existir no dict. Se falhar, ou se der `SemProvedor`, usa `renderizar_template`.

- [ ] **Step 1: Testes** (provedor fake roteirizado):
  - `test_pergunta_chama_ferramenta_e_responde_com_numero_do_motor`
  - `test_pedido_de_conselho_usa_fora_do_escopo_e_nao_chama_consulta`
  - `test_categoria_inexistente_volta_para_o_modelo_com_existentes`
  - `test_limite_de_3_rodadas`
  - `test_redacao_com_numero_inventado_cai_no_template` (o fake devolve `"R$ 999,99"`)
  - `test_mensagem_para_llm_nao_tem_descricoes_brutas` (inspecionar o que o fake recebeu)
  - `test_sem_provedor_responde_ajuda`
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS.
- [ ] **Step 5: Teste manual:** perguntar ao bot "quanto gastei com mercado esse mês?", "devo investir em ações?" e "e no anterior?". A terceira, sem contexto, deve gerar um pedido de esclarecimento.
- [ ] **Step 6:** Commit `feat: conversa com ferramentas e redação de resumos pela IA`.

---

## Fase 5: evals, deploy e portfólio

### Task 16: Seed fictício e evals

**Files:** Create `scripts/seed.py`, `evals/casos.yaml`, `evals/run.py`. Test `tests/evals/test_run.py`.

**Interfaces:**
- Consumes: Tasks 3, 14, 15.
- Produces:
  - `scripts/seed.py --db <url> --hoje AAAA-MM-DD`: cria uma base determinística (seed fixa do `random`, ~4 meses, 8 categorias com limites, regras, 2 metas, faturas, transferências, estornos, parcelas). Nenhum nome real.
  - `evals/casos.yaml`: lista de `{id, pergunta, hoje, esperado: {ferramenta: str, argumentos: dict}}`, ~30 casos (§16), incluindo ≥ 4 de `fora_do_escopo` e ≥ 3 de `pedir_esclarecimento`. Os argumentos esperados usam identificadores de período.
  - `python -m evals.run --provider claude|groq|ollama [--modelo X] [--min-acerto 0.8]`: roda só a **primeira chamada de ferramenta** de cada caso contra o seed e grava `evals/resultados/AAAA-MM-DD-<provider>.md` com % de ferramenta certa, % de argumentos certos, % de recusas corretas, latência média e p95, e taxa de erro/429. Sai com código 1 se o acerto de ferramenta ficar abaixo de `--min-acerto`.
  - `comparar(esperado: dict, obtido: ChamadaFerramenta | None) -> tuple[bool, bool]` (ferramenta certa, argumentos certos). A comparação de argumentos ignora a ordem e diferença de maiúsculas em `categoria`.

- [ ] **Step 1: Testes:** `comparar` (igual; categoria em outra caixa; argumento a mais; ferramenta errada; `None` vs `fora_do_escopo`). `run` com um provedor fake → a tabela Markdown tem as 6 métricas e o código de saída é 1 abaixo do limite.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS.
- [ ] **Step 5:** Escrever os 30 casos com perguntas do jeito que você falaria. Rodar `--provider groq`. Rodar `--provider ollama` com o Ollama local e `--provider claude` quando houver key.
- [ ] **Step 6:** Commit `feat: base fictícia e evals de escolha de ferramenta` (com os resultados de evals, que só usam o seed).

### Task 17: Docker, backup e deploy

**Files:** Create `Dockerfile`, `compose.yaml`, `src/finbot/backup.py`, `docs/deploy.md`. Modify `bot/agenda.py` (job de backup). Test `tests/test_backup.py`.

**Interfaces:**
- Produces: `fazer_backup(db_path: Path, destino: Path, manter: int, hoje: date) -> Path` (usa a API `sqlite3.Connection.backup`, grava `finbot-AAAA-MM-DD.db` e apaga os mais antigos além de `manter`). Job diário às 03:00.

- [ ] **Step 1: Testes:** o backup abre como um SQLite válido com o mesmo número de transações. Com `manter=3` e 5 backups, sobram os 3 mais novos. Dois backups no mesmo dia → um arquivo.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Rodar → PASS.
- [ ] **Step 5:** `Dockerfile`: `python:3.12-slim`, uv, usuário não-root, `CMD ["python","-m","finbot"]`. `compose.yaml`: volume `./data:/app/data`, `env_file: .env`, `restart: unless-stopped`, sem `ports`. Conferir com `docker compose up --build` local: o bot responde e `data/` recebe o `.db`.
- [ ] **Step 6:** `docs/deploy.md` (seguir a skill `zizi-skills:infrastructure`): criar uma `e2-micro` em us-central1 (ou outra região grátis da §12), alerta de orçamento em US$ 1, SSH só por chave, firewall sem portas de entrada além do 22, instalar Docker, copiar o `.env` por `scp`, `docker compose up -d`, como ver os logs e como restaurar um backup. Executar o passo a passo uma vez e corrigir o documento no que divergir.
- [ ] **Step 7:** Commit `feat: Docker, backup diário e guia de deploy`.

### Task 18: Revisão de segurança e README

**Files:** Modify o que a revisão apontar. Create `README.md` e `docs/` (via `makeDoc`).

- [ ] **Step 1:** Rodar a skill `zizi-skills:security-and-hardening` sobre o repositório inteiro. Rodar um scanner de segredos no histórico (`gitleaks detect`) → 0 achados.
- [ ] **Step 2:** `git grep -iE "cpf|[0-9]{5}-[0-9]"` e uma olhada manual nas fixtures → nenhum dado real.
- [ ] **Step 3:** `makeDoc` para o README (arquitetura, decisões, tabela de evals mais recente, como rodar com o seed). Commit `docs: README e documentação`.

---

## Ordem e dependências

As Tasks 1–9 são sequenciais e não dependem de rede: o núcleo inteiro fica testado sem nenhuma conta externa. As Tasks 10–12 precisam só do token do Telegram. A Task 13 precisa do Pluggy (faça a conexão no dia 1, mesmo que a task venha depois). As Tasks 14 e 15 precisam da key do Groq. A Task 16 depende da 15, a 17 pode vir depois da 12, e a 18 é a última.
