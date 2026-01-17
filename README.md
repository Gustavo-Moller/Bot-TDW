# Bot TDW

<div align="center">
  <img src="assets/banner.svg" alt="Bot TDW banner" width="100%" />
  <p>Bot de moderacao, logs e automacoes para Discord.</p>
  <p><strong>Feito por Champas</strong></p>
</div>

## Visao geral
Bot focado em moderacao e auditoria do servidor, com logs detalhados e automacoes para manter a comunidade organizada.

## Recursos principais
- Comandos de moderacao: castigo, mutar, unmute, kick, ban, unban, addcargo, removercargo.
- Comandos de canal/voz: lock, unlok, nuke.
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
2) Coloque o token em `config_local.py` ou defina `DISCORD_TOKEN`.
3) Ajuste IDs e flags em `config.py` (inclui canal de comandos por ID ou nome).
4) Rode o bot: `python main.py`

## Comandos
| Comando | Descricao |
| --- | --- |
| `/help` | Menu de ajuda com formatos e obrigatorios. |
| `/health` | Status, latencia e tempo de resposta. |
| `/perfil` | Mostra dados do usuario. |
| `/castigo` | Sem escrever e sem falar (opcional com tempo). |
| `/mutar` | Sem falar (opcional com tempo). |
| `/unmute` | Remove castigo ou mute. |
| `/kick` | Expulsa um usuario (motivo obrigatorio). |
| `/ban` | Banir com motivo obrigatorio e apagar mensagens (0-7 dias). |
| `/unban` | Desbanir um usuario pelo ID (motivo obrigatorio). |
| `/addcargo` | Adiciona cargo ao usuario. |
| `/removercargo` | Remove cargo do usuario. |
| `/lock` | Bloqueia a entrada no canal de voz. |
| `/unlok` | Desbloqueia a entrada no canal de voz. |
| `/nuke` | Recria o canal e apaga mensagens. |
| `/limpar` | Limpa mensagens do canal. |
| `/limparall` | Apaga todas as mensagens do canal (em lotes). |
| `/purge` | Apaga suas mensagens no canal (quantidade opcional). |
| `/tempo-call` | Mostra o tempo acumulado em call. |
| `/top-call` | Mostra o top 5 de tempo em call. |

## Estrutura de configuracao
- `config.py`: configuracao geral do servidor.
- `config_local.py`: segredos locais (ignorado pelo git).
- `data/`: banco SQLite e arquivos locais (ignorado pelo git).
