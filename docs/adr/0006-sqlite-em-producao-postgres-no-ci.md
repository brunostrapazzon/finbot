# 0006. SQLite em produção, PostgreSQL suportado e testado no CI

**Situação:** aceita.

## Contexto

O bot tem um usuário e um processo, numa VM pequena (e2-micro, 1 GB de RAM). O SQLite atende isso, tem backup trivial (`sqlite3.backup`) e não precisa de um serviço a mais. Mas o plano prevê RAG com pgvector, e as vagas pedem PostgreSQL.

## Decisão

- **O código é portável:**
  - unicidade do nome da categoria por índice em `lower(nome)`, no lugar do `COLLATE NOCASE` do SQLite;
  - o `PRAGMA` só é registrado quando o banco é SQLite;
  - o texto para SQL tem um caminho só de leitura para cada banco.
- **Migrations com Alembic**, e o bot aplica as migrations ao iniciar. Um teste falha se as migrations e os modelos divergirem.
- **O CI roda a suíte inteira duas vezes:** em SQLite e num PostgreSQL 17 de verdade, com a imagem oficial fixada por digest.
- **A produção segue em SQLite** até o RAG precisar do pgvector. Aí a VM ganha o PostgreSQL no `compose.yaml`, e o backup passa para `pg_dump`.

## Alternativas descartadas

- **Postgres embutido pelo pip (`pgserver`):** um só mantenedor, sem release desde 2024 e com binários embutidos. Não passou na checagem de dependência.
- **Migrar a produção para Postgres agora:** mais um serviço na VM, sem ganho para um usuário só.

## Consequências

- **Ganha:** a troca para Postgres vira uma mudança de `DATABASE_URL`, já testada.
- **Perde:** comportamentos que só aparecem no Postgres só são verificados no CI, não na máquina local.
