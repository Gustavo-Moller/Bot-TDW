# Bot TDW

<div align="center">
  <img src="assets/banner.svg" alt="Bot TDW banner" width="100%" />
  <p>Bot de moderacao, logs e automacoes para Discord.</p>
  <p><strong>Feito por Champas</strong></p>
</div>

## Visao geral
Bot focado em moderacao e auditoria do servidor, com logs detalhados e automacoes para manter a comunidade organizada.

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

## Configuracao rapida
1) Instale dependencias: `python -m pip install -r requirements.txt`
2) Copie `.env.example` para `.env` e preencha `DISCORD_TOKEN` e `PANEL_SECRET`.
3) Rode o bot: `python main.py`
4) Abra o painel em `http://PANEL_HOST:PANEL_PORT` e configure canais/cargos por guild.

## Deploy (Vertra)
- Configure no `.env`: `VERTRA_APP_ID` e `VERTRA_API_KEY`.
- Comando unico (sync + build + deploy): `python tools/vertra_release.py --clean --root`
- Separado:
  - Sync: `python tools/sync_vertra_upload.py --clean --root`
  - Build: `python tools/build_vertra_zip.py`
  - Deploy: `python tools/vertra_deploy.py --no-build`
- O `tools/vertra_deploy.py` carrega o `.env` automaticamente.
- `vertra_upload/` e `vertra_upload.zip` sao gerados e nao devem ir para o git.

## Comandos
| Comando | Descricao |
| --- | --- |
| `/help` | Menu de ajuda com formatos e obrigatorios. |
| `/health` | Status, latencia e tempo de resposta. |
| `/perfil` | Mostra dados do usuario. |
| `/castigo` | Sem escrever e sem falar (opcional com tempo). |
| `t-mutar` | Sem falar (opcional com tempo). |
| `/unmute` | Remove castigo ou mute. |
| `/kick` | Expulsa um usuario (motivo obrigatorio). |
| `/ban` | Banir com motivo obrigatorio e apagar mensagens (0-7 dias). |
| `/unban` | Desbanir um usuario pelo ID (motivo obrigatorio). |
| `/addcargo` | Adiciona cargo ao usuario. |
| `/removercargo` | Remove cargo do usuario. |
| `/setusername` | Altera o nome do bot. |
| `/setavatar` | Altera o avatar do bot. |
| `/setbanner` | Altera o banner do bot (requer Nitro). |
| `/lock` | Bloqueia a entrada no canal de voz. |
| `/unlock` | Desbloqueia a entrada no canal de voz. |
| `/nuke` | Recria o canal e apaga mensagens. |
| `/limpar` | Limpa mensagens do canal. |
| `/limparall` | Apaga todas as mensagens do canal (em lotes). |
| `/purge` | Apaga suas mensagens no canal (quantidade opcional). |
| `/tempo-call` | Mostra o tempo acumulado em call. |
| `/top-call` | Mostra o top 5 de tempo em call. |

## Estrutura de configuracao
- `config.py`: configuracao geral e defaults para novas guilds.
- `db/`: banco SQLite e repositorios de configuracao por guild.
- `panel/`: painel web (FastAPI) com login e formulario por guild.
- `data/`: banco SQLite e arquivos locais (ignorado pelo git).
- `tools/`: scripts de deploy para a Vertra.
- `vertra_upload/`: pasta gerada para upload (ignorada pelo git).
