# Bot Discord

Bot de moderacao, logs, automacoes e painel web para Discord.

## Visao geral

Bot focado em moderacao e auditoria do servidor, com logs detalhados e automacoes para manter a comunidade organizada.

## Painel web atual

- O backend principal continua em `panel/` (FastAPI).
- O frontend principal agora e o React em `../painel-discord`.
- O build do React e copiado para `panel/static/react_app/` e servido pelo proprio backend Python.
- Rotas principais do painel SPA:
  - `/login`
  - `/servers`
  - `/access`
  - `/server/{guild_id}/{section}`
- Rotas antigas como `/dashboard` e `/guild/{guild_id}` continuam existindo como ponte para o frontend novo quando o build SPA estiver presente.

## Recursos principais

- Comandos de moderacao: castigo, t-mutar, unmute, kick, ban, unban, addcargo, removercargo.
- Comandos do bot: setusername, setavatar, setbanner (requer Nitro).
- Comandos de canal/voz: lock, unlock, nuke.
- Comandos de mensagens: limpar, limparall, purge (apaga suas mensagens).
- Tempo em call: tempo-call e top-call.
- Perfil do usuario via /perfil.
- Health check com latencia do bot e do SQLite.
- Logs de entrada/saida, cargos, boosts e canais.
- Logs de mensagens editadas/apagadas e URLs detectadas.
- Logs de comandos e tempo em call.
- Logs de voz (entrar/sair/mover/desconectar) com auditoria.
- Contador de membros atualizado no topico do canal.
- Gestao VIP com validade, expiracao automatica e revogacao de beneficios.
- Painel VIP com listagem, busca, sincronizacao e acoes administrativas.
- Compra VIP via Mercado Pago (Pix + QR Code), webhook e log dedicado.
- Painel de compra VIP estatico no canal configurado (sem depender de slash).
- Embeds personalizadas com envio/atualizacao no mesmo post.

## Configuracao rapida

1. Instale dependencias: `python -m pip install -r requirements.txt`
2. Copie `.env.example` para `.env` e preencha `DISCORD_TOKEN` e `PANEL_SECRET`.
3. (Opcional Mercado Pago) preencha `MP_ACCESS_TOKEN`, `MP_WEBHOOK_SECRET`, `MP_WEBHOOK_URL` e `MP_ENV`.
4. (Opcional, recomendado para o painel novo) sincronize o frontend React:
   - `python tools/sync_react_panel.py`
   - Isso gera o build em `../painel-discord/dist` e copia para `panel/static/react_app/`.
5. Rode a aplicacao:
   - `python main.py` (bot + painel)
6. Abra o painel em `http://PANEL_HOST:PANEL_PORT/login` e configure canais/cargos por guild.
7. Em producao, mantenha `DEBUG=false` e `PANEL_TRUST_PROXY_HEADERS=false` (ative apenas se proxy confiavel estiver configurado).

### Alternar ambiente (.env)

- Aplicar modo local seguro:
  - `python tools/switch_env_mode.py --mode local`
- Aplicar modo producao:
  - `python tools/switch_env_mode.py --mode production --public-url https://painel.seudominio.com`
- O script ajusta automaticamente:
  - `PANEL_COOKIE_SECURE`
  - `PANEL_PUBLIC_URL`
  - `PANEL_OPEN_ADMIN_BOOTSTRAP`
  - `MP_ALLOW_UNSIGNED_WEBHOOKS`

### Comando unico de producao

- Ajusta `.env` para producao e roda release:
  - `python tools/deploy_release.py --public-url https://painel.seudominio.com`
- Apenas ajustar `.env` (sem deploy):
  - `python tools/deploy_release.py --public-url https://painel.seudominio.com --skip-release`

## Deploy (Vertra)

- Configure no `.env`: `VERTRA_APP_ID` e `VERTRA_API_KEY`.
- Comando unico (sync + build + deploy): `python tools/vertra_release.py --clean --root`
- Separado:
  - React panel: `python tools/sync_react_panel.py`
  - Sync: `python tools/sync_vertra_upload.py --clean --root`
  - Build: `python tools/build_vertra_zip.py`
  - Deploy: `python tools/vertra_deploy.py --no-build`
- O `tools/vertra_deploy.py` carrega o `.env` automaticamente.
- `vertra_upload/` e `vertra_upload.zip` sao gerados e nao devem ir para o git.
- O `tools/vertra_release.py` ja chama `tools/sync_react_panel.py` antes de gerar o upload.

### Startup robusto no Vertra (sem erro de aspas/caminho)

- Use este comando unico no Vertra:
  - `python tools/vertra_bootstrap.py`
- O script:
  - encontra `requirements.txt` automaticamente
  - instala dependencias
  - inicia `main.py`

## PostgreSQL (fase SaaS)

- Variaveis novas:
  - `APP_RUN_MODE` (`all|bot|panel`)
  - `DATABASE_URL`
  - `DB_ENABLE_POSTGRES_BETA`
  - `LICENSE_ENFORCE_TENANCY`
  - `DB_POOL_SIZE`
  - `DB_MAX_OVERFLOW`
  - `DB_POOL_TIMEOUT_SECONDS`
  - `DB_POOL_RECYCLE_SECONDS`
- O runtime atual exige `DATABASE_URL` PostgreSQL valido.
- Migracoes versionadas (Alembic):
  - `python tools/db_upgrade.py`
  - (requer `DATABASE_URL` apontando para PostgreSQL)

## API de Tenancy (staff delegada)

- Listar staff delegada de uma guild:
  - `GET /api/tenancy/{guild_id}/staff`
- Delegar acesso staff:
  - `POST /api/tenancy/{guild_id}/staff/grant`
  - body: `{ "discord_user_id": 123, "csrf_token": "..." }`
- Revogar acesso staff:
  - `POST /api/tenancy/{guild_id}/staff/revoke`
  - body: `{ "discord_user_id": 123, "csrf_token": "..." }`

## Status operacional

- Página pública: `GET /status`
- API de checks: `GET /api/status/checks`

## Comandos

| Comando         | Descricao                                                   |
| --------------- | ----------------------------------------------------------- |
| `/help`         | Menu de ajuda com formatos e obrigatorios.                  |
| `/health`       | Status, latencia e tempo de resposta.                       |
| `/perfil`       | Mostra dados do usuario.                                    |
| `/castigo`      | Sem escrever e sem falar (opcional com tempo).              |
| `t-mutar`       | Sem falar (opcional com tempo).                             |
| `/unmute`       | Remove castigo ou mute.                                     |
| `/kick`         | Expulsa um usuario (motivo obrigatorio).                    |
| `/ban`          | Banir com motivo obrigatorio e apagar mensagens (0-7 dias). |
| `/unban`        | Desbanir um usuario pelo ID (motivo obrigatorio).           |
| `/addcargo`     | Adiciona cargo ao usuario.                                  |
| `/removercargo` | Remove cargo do usuario.                                    |
| `/setusername`  | Altera o nome do bot.                                       |
| `/setavatar`    | Altera o avatar do bot.                                     |
| `/setbanner`    | Altera o banner do bot (requer Nitro).                      |
| `/lock`         | Bloqueia a entrada no canal de voz.                         |
| `/unlock`       | Desbloqueia a entrada no canal de voz.                      |
| `/nuke`         | Recria o canal e apaga mensagens.                           |
| `/limpar`       | Limpa mensagens do canal.                                   |
| `/limparall`    | Apaga todas as mensagens do canal (em lotes).               |
| `/purge`        | Apaga suas mensagens no canal (quantidade opcional).        |
| `/tempo-call`   | Mostra o tempo acumulado em call.                           |
| `/top-call`     | Mostra o top 5 de tempo em call.                            |

## Estrutura de configuracao

- `config.py`: configuracao geral e defaults para novas guilds.
- `db/`: banco SQLite e repositorios de configuracao por guild.
- `panel/`: backend do painel web (FastAPI), APIs e arquivos estaticos do React embutido.
- `panel/static/react_app/`: build publicado do frontend React.
- `data/`: banco SQLite e arquivos locais (ignorado pelo git).
- `tools/`: scripts de deploy para a Vertra.
- `vertra_upload/`: pasta gerada para upload (ignorada pelo git).

## Checklist SaaS (pos-deploy)

- Pagina por guild: `GET /onboarding/{guild_id}/checklist`
- API por guild: `GET /api/onboarding/{guild_id}/checklist`
- Itens validados:
  - Banco de dados ativo
  - Credenciais Mercado Pago no ambiente
  - Configuracao de compra VIP da guild
  - Permissoes do bot para enviar formulario de suporte
  - Permissoes do bot para enviar formulario de verificacao
  - Owner da licenca (tenant) definido
- Corrigir duplicados de publicacao por modulo:
  - `POST /guild/{guild_id}/publish-sync/fix`
  - body: `{ "module": "support|insta_verification|rules|booster|influencer|notifications", "csrf_token": "..." }`
- Para corrigir todos os modulos em lote:
  - `POST /guild/{guild_id}/publish-sync/fix`
  - body: `{ "module": "all", "csrf_token": "..." }`
