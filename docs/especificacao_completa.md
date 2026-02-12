# Especificacao Tecnica Completa - Bot NectAR

## 1) Stack e arquitetura
- Linguagem principal: Python.
- Bot: `discord.py` (comandos slash, eventos, views persistentes e automacoes).
- Painel: FastAPI + Jinja2 + Tailwind (CDN) + Lucide + Chart.js.
- Banco: SQLite (`data/bot.db`) com modo WAL e repositorios em `db/repositories`.
- Configuracao central: `config.py` + `.env`.
- Entrada da aplicacao: `main.py` (inicia DB, bot e painel no mesmo processo).

## 2) O que o bot faz hoje (funcionalidades)
- Moderacao: castigo, mute/unmute, kick, ban/unban, add/remove cargo, lock/unlock/nuke, limpar/purge.
- Logs: entrada/saida, mensagens editadas/apagadas, URLs, voz, comandos, acoes de moderacao.
- Sistema VIP:
  - cargos VIP por servidor,
  - validade/expiracao automatica,
  - reconciliacao e revogacao de beneficios,
  - painel de membros VIP,
  - checkout Mercado Pago (PIX/QR) + webhook.
- Tickets de suporte:
  - abertura por menu,
  - thread privada,
  - assumir ticket,
  - fechar ticket,
  - opcao de travar resposta so para quem assumiu,
  - bloqueio fora do horario comercial configurado.
- Verificacao Instagram:
  - formulario com botao,
  - thread privada,
  - staff de verificacao,
  - fechar ticket,
  - bloqueio por horario (opcional).
- Anti-abuso:
  - anti-spam,
  - anti-link com whitelist de dominios,
  - protecoes anti-kick/ban/delete role/delete channel,
  - anti-bot e validacoes extras.
- Sistema de XP:
  - XP por mensagem e por voz, com cooldown e pontos configuraveis.
- Extras:
  - ranking de tempo em call,
  - sugestoes,
  - giveaways,
  - recrutamento,
  - contador de membros no topico de canal,
  - repost/reacao Instagram (conforme config).

## 3) O que o painel web faz hoje
- Login OAuth Discord (com validacao de permissoes admin em guilds).
- Dashboard de servidores visiveis ao usuario logado.
- Pagina de configuracao por guild, com abas:
  - Visao geral,
  - Basico,
  - Canais,
  - Boas-vindas,
  - Tempos,
  - Admins,
  - Suporte,
  - Modulos,
  - Slash Cmds,
  - Permissoes,
  - VIP,
  - Seguranca,
  - Embeds,
  - Avancado.
- Embeds configuraveis (texto, imagem, cor) para varias areas.
- "Acoes rapidas" para:
  - editar embed de suporte/verificacao,
  - reenviar formulario de suporte/verificacao.
- Reenvio com logica de upsert:
  - edita a mensagem mais recente do bot com o mesmo `custom_id`,
  - remove duplicatas antigas automaticamente.
- Envio automatico de suporte/verificacao quando campos relevantes mudam (sem precisar clicar manualmente, exceto quando botao manual e usado).

## 4) Dados persistidos por guild (modelo)
- `GuildConfig` guarda:
  - canais/categorias/cargos,
  - permissoes por comando,
  - modulos habilitados,
  - anti-spam/anti-link/anti-raid,
  - suporte/verificacao (canais, staff, horarios, regras),
  - VIP (cargos, settings, pagamentos),
  - XP,
  - member topic (template + mapa de emojis numericos),
  - embeds e cores padrao.
- Tambem ha tabelas/registro para:
  - pagamentos VIP,
  - membros VIP ativos/inativos,
  - custom embeds enviados,
  - estados auxiliares de recursos (tickets, logs, etc.).

## 5) Seguranca e controle de acesso
- Sessao com `SessionMiddleware` (secret + tempo de sessao).
- CSRF token nos formularios do painel.
- Limites de tentativas no login OAuth.
- Restricao de acesso por listas (`PANEL_ALLOWED_DISCORD_IDS`, etc.).
- Verificacao de assinatura no webhook Mercado Pago.
- Checagem de permissao no Discord antes de acoes criticas.

## 6) Testes e qualidade
- Suite de testes em `tests/app` e `tests/panel`.
- Cobertura inclui:
  - tickets (inclusive horario),
  - webhook assinatura,
  - pagamentos VIP,
  - anti-link/dominios,
  - persistencia de guild,
  - validacao de upload de embed,
  - controle de acesso do painel.
- Existe guarda para texto PT-BR (`tests/test_portuguese_text_guard.py`).

## 7) Deploy e operacao
- Scripts de deploy/release:
  - `tools/vertra_deploy.py`,
  - `tools/vertra_release.py`,
  - `tools/deploy_release.py`,
  - `tools/sync_vertra_upload.py`,
  - `tools/switch_env_mode.py`.
- Fluxo suportado: ajustar `.env` (local/prod) + build/upload para Vertra.
- Pasta `vertra_upload/` e artefato de deploy.
- `tools/n8n/` atualmente esta praticamente vazio (sem workflow ativo salvo no estado atual).

## 8) UX/visual atual do painel
- Tema escuro com layout lateral fixo + conteudo central.
- Cartoes glass, botoes de acoes rapidas, barra de salvar fixa no rodape.
- Responsivo (menu lateral mobile com toggle).
- Uso de avatar/banner do servidor e avatar do usuario logado no layout.

## 9) Resumo executivo
O projeto ja e um ecossistema completo: bot de moderacao + painel de gestao + VIP com pagamento + tickets de suporte/verificacao + camada de seguranca + automacoes de manutencao.

## 10) Fluxo do painel (passo a passo)
1. Usuario acessa `/dashboard`.
2. Se nao autenticado, e redirecionado para `/login`.
3. Login via OAuth Discord:
   - painel valida `state` anti-CSRF,
   - troca `code` por token,
   - busca usuario e guilds do Discord,
   - libera acesso apenas se usuario estiver permitido nas regras do painel.
4. Dashboard lista apenas os servidores visiveis para o usuario.
5. Ao abrir um servidor (`/guild/{guild_id}`), o painel carrega:
   - configuracao persistida da guild,
   - canais, cargos, categorias, emojis e comandos.
6. Usuario edita abas (Basico, Canais, VIP, Seguranca, Suporte, etc.) e clica em **Salvar Alteracoes**.
7. Backend valida dados (IDs, limites, horarios, formatos) e persiste no SQLite.
8. Se a alteracao impacta formularios/embeds de suporte ou verificacao:
   - o painel pode reenviar automaticamente,
   - ou via botao manual de "Reenviar formulario".
9. Reenvio usa upsert de mensagem:
   - atualiza a mensagem mais recente do bot com mesmo `custom_id`,
   - remove mensagens duplicadas antigas.
10. Quando o usuario interage no Discord (select/botao):
   - suporte cria thread privada de ticket,
   - verificacao cria thread privada de verificacao,
   - regras de horario/staff/permissoes sao aplicadas conforme configuracao salva.
11. Painel VIP:
   - configura cargos, preco e parametros de pagamento,
   - webhook Mercado Pago atualiza status,
   - bot aplica/revoga beneficios automaticamente.
12. Auditoria operacional:
   - logs de acesso ao painel,
   - logs de eventos no Discord,
   - testes cobrindo fluxos criticos (tickets, webhook, permissao, persistencia).
