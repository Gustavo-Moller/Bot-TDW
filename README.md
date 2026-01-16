# Bot TDW

<div align="center">
  <img src="assets/banner.svg" alt="Bot TDW banner" width="100%" />
  <p>Bot de moderação, logs e automações para Discord.</p>
  <p><strong>Feito por Champas</strong></p>
</div>

## Visão geral
Bot focado em moderação e auditoria do servidor, com logs detalhados e automações para manter a comunidade organizada.

## Recursos principais
- Slash commands de moderação: castigo, mutar, unmute, kick, lock, unlok, ban, unban, limpar e limparall.
- Slash commands de tempo em call: tempo-call e top-call.
- Health check com latência do bot e do SQLite.
- Logs de entrada/saída, cargos, boosts e canais.
- Logs de mensagens editadas/apagadas e URLs detectadas.
- Logs de comandos e tempo em call.
- Logs de voz (entrar/sair/mover/desconectar) com auditoria.
- Contador de membros atualizado no tópico do canal.

## Configuração rápida
1) Instale dependências: `python -m pip install -r requirements.txt`
2) Coloque o token em `config_local.py` ou defina `DISCORD_TOKEN`.
3) Ajuste IDs e flags em `config.py`.
4) Rode o bot: `python main.py`

## Comandos
| Comando | Descrição |
| --- | --- |
| `/help` | Mostra o menu de ajuda com formatos e obrigatórios. |
| `/health` | Mostra status, latência e tempo de resposta. |
| `/castigo` | Sem escrever e sem falar (opcional com tempo). |
| `/mutar` | Sem falar (opcional com tempo). |
| `/unmute` | Remove castigo ou mute. |
| `/kick` | Expulsa um usuário do servidor (motivo obrigatório). |
| `/lock` | Bloqueia o canal de voz (call atual ou canal informado). |
| `/unlok` | Desbloqueia o canal de voz (call atual ou canal informado). |
| `/ban` | Banir com motivo obrigatório e apagar mensagens (0-7 dias). |
| `/unban` | Desbanir um usuário pelo ID (motivo obrigatório). |
| `/limpar` | Limpa mensagens do canal. |
| `/limparall` | Apaga todas as mensagens do canal (em lotes). |
| `/tempo-call` | Mostra o tempo acumulado em call. |
| `/top-call` | Mostra o top 5 de tempo em call. |

## Estrutura de configuração
- `config.py`: configuração geral do servidor.
- `config_local.py`: segredos locais (ignorado pelo git).
- `data/`: banco SQLite e arquivos locais (ignorado pelo git).
