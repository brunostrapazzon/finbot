# Deploy numa VM grátis do Google Cloud

O bot é um único container sem nenhuma porta aberta: ele usa *long polling* para falar com o Telegram, então só faz conexões de saída. A VM só precisa aceitar SSH.

> Este guia ainda não foi executado do começo ao fim. Na primeira vez, corrija aqui o que for diferente.

## 1. Criar a VM

1. Em [console.cloud.google.com](https://console.cloud.google.com), crie um projeto e ative o faturamento. O cartão é exigido mesmo no free tier.
2. Em **Faturamento → Orçamentos e alertas**, crie um orçamento de **US$ 1** com alerta por e-mail em 50% e 100%.
3. Em **Compute Engine → Instâncias de VM → Criar instância**:
   - Região: `us-central1`, `us-west1` ou `us-east1`. Só essas entram no free tier.
   - Tipo de máquina: `e2-micro`.
   - Disco: *standard persistent disk* de até 30 GB, Debian ou Ubuntu LTS.
   - Firewall: **não** marque HTTP nem HTTPS.
4. Em **Rede VPC → Firewall**, confirme que só existe entrada para a porta 22 (`default-allow-ssh`). Para restringir mais, limite a regra ao seu IP.

## 2. Acesso por chave SSH

Gere uma chave no seu PC, se ainda não tiver:

```powershell
ssh-keygen -t ed25519 -C finbot-vm
```

Cole o conteúdo de `~/.ssh/id_ed25519.pub` em **Compute Engine → Metadados → Chaves SSH**. Depois, já na VM, desligue o login por senha: em `/etc/ssh/sshd_config`, deixe `PasswordAuthentication no` e rode `sudo systemctl restart ssh`.

## 3. Instalar Docker na VM

```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER   # saia e entre de novo para valer
```

## 4. Subir o bot

```bash
git clone <url do repositório> finbot && cd finbot
mkdir -p data
```

Copie o `.env` do seu PC para a VM. Ele nunca passa pelo git.

```powershell
scp .env usuario@IP_DA_VM:~/finbot/.env
```

Na VM:

```bash
chmod 600 .env
docker compose up -d --build
docker compose logs -f        # Ctrl+C sai dos logs sem parar o bot
```

Para conferir, mande `/start` para o bot no Telegram.

## 5. Atualizar

```bash
cd ~/finbot && git pull && docker compose up -d --build
```

Ao reiniciar, o bot envia os resumos que ficaram pendentes.

## 6. Backups

O bot copia o banco todo dia às 03:00 para `data/backups/finbot-AAAA-MM-DD.db` e mantém os últimos `BACKUP_MANTER` (14 por padrão). Para trazer uma cópia para o PC:

```powershell
scp usuario@IP_DA_VM:~/finbot/data/backups/finbot-2026-11-25.db .
```

Para restaurar:

```bash
docker compose stop
cp data/backups/finbot-AAAA-MM-DD.db data/finbot.db
docker compose start
```

Os backups ficam no mesmo disco da VM. Se a VM for perdida, eles vão junto. Copie um para fora de vez em quando.

## 7. Logs

- `docker compose logs --since 24h`: logs das últimas 24 horas. Eles não trazem valores nem descrições de transações.
- Procure por `llm falhou` (provedor de IA fora), `sync pluggy` (sincronização) e `update ignorado` (alguém que não é você mandou mensagem ao bot).
