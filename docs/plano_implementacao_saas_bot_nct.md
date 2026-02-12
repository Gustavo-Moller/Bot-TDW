# Plano de Implementacao SaaS: Bot NCT

## 1. Visao geral e objetivo
O Bot NCT e um ecossistema completo de moderacao, gestao de comunidades e monetizacao (VIP/Mercado Pago), hoje em arquitetura de processo unico com persistencia local.

Objetivo da transformacao:
- Converter para modelo SaaS multi-tenant.
- Reduzir intervencao manual do desenvolvedor.
- Permitir onboarding self-service para comprador final no marketplace CodeX.

Pilares:
- Escalabilidade de dados (PostgreSQL).
- Licenciamento dinamico (OAuth Discord + hierarchy Buyer/Staff/Root).
- Setup Wizard de onboarding.
- Padronizacao de deploy com Docker.

---

## 2. Migracao de persistencia: SQLite -> PostgreSQL

### Diretriz arquitetural
- Descontinuar dependencia operacional do WAL do SQLite para producao.
- Adotar camada async com pool de conexoes:
  - Opcao A: SQLAlchemy Async + asyncpg (recomendada).
  - Opcao B: Tortoise-ORM.

### Refatoracao obrigatoria
- Ajustar `db/database.py` para engine/pool async.
- Refatorar `db/repositories/*` para queries async e isolamento de tenant.
- Criar migracoes versionadas para schema (Alembic se SQLAlchemy).

### Mapeamento SaaS
- `guild_configs`: PK por `guild_id`, indices por tenant e acesso rapido.
- `vip_payments`: associar `tenant_owner_id` e trilha de reconciliação.
- `vip_members`: expiração/revogacao por worker async.
- `engagement_xp`: indices compostos (`guild_id`, `user_id`) para alto volume.
- `custom_embeds`: coluna JSONB para maior flexibilidade.

---

## 3. Licenciamento e hierarquia de acesso

### Camadas de permissao
- Tenant-Owner: comprador (discord_id) com licenca ativa.
- Staff: acessos delegados pelo owner.
- Super-Admin: root do desenvolvedor (manutencao global).

### Implementacao tecnica
- Criar dependencia FastAPI para rotas `/guild/{guild_id}`:
  - valida sessao OAuth,
  - valida licenca ativa,
  - valida delegacao e permissao administrativa na guild.
- Manter `PANEL_ALLOWED_DISCORD_IDS` apenas como override root.

---

## 4. Setup Wizard (onboarding)

### Fluxo proposto
1. Permissoes e conectividade
- Validar escopos/permissoes do bot.
- Validar canais/categorias para logs e tickets.

2. Identidade
- Prefixo, idioma, cor default de embeds, cargos staff.

3. Modulos core
- Ativacao rapida de Suporte, Verificacao e XP.

4. Publicacao + cleanup
- Reenvio com upsert de suporte/verificacao.
- Exclusao automatica de duplicatas/obsoletas.

### Resultado esperado
- Servidor operacional com configuracao minima em poucos passos.

---

## 5. Containerizacao e consolidacao de ferramentas

### Docker
- `Dockerfile` multi-stage (imagem final enxuta).
- `docker-compose.yml` com:
  - app (bot + painel),
  - postgres,
  - volume persistente.

### Configuracao
- Priorizar `os.getenv` em todo `config.py`.
- Remover defaults hardcoded sensiveis para producao.
- Padronizar injeção de segredos (token Discord, MP webhook, OAuth).

### Ferramentas legadas
- Consolidar scripts de deploy atuais sob pipeline unico orientado a containers.

---

## 6. Diferenciais de valor (comercial)

### Engajamento
- XP por mensagem e voz com cooldown anti-abuso.
- Ranking de call com visao no painel.

### Monetizacao
- Checkout VIP via Mercado Pago (PIX + QR).
- Reconciliação automatica e revogacao/renovacao de cargos.

### Seguranca
- Verificacao via threads privadas.
- Anti-abuso para eventos massivos (kick/ban/delete role/delete channel).

---

## 7. Qualidade e pos-venda

### Quality gate de localizacao
- `tests/test_portuguese_text_guard.py` como gate obrigatorio para textos novos.

### Health checks pos-deploy
- Webhook MP: handshake e assinatura.
- Persistencia: leitura/escrita Postgres.
- Discord permissions: thread privada e logs.
- Suite automatizada: `tests/app` para tickets/VIP.

---

## 8. Roadmap de execucao (fases)

### Fase 1 - Fundacao SaaS (baixo risco)
- Preparar schema Postgres e migracoes iniciais.
- Adaptar camada de dados para pool async.
- Introduzir tenant context nas consultas criticas.

### Fase 2 - Licenciamento e onboarding (medio impacto)
- Implementar dependencia de licenca nas rotas de guild.
- Criar Setup Wizard com persistencia incremental.
- Publicacao automatica (upsert) no final do wizard.

### Fase 3 - Operacao em escala (alto impacto)
- Docker completo + compose + docs de operacao.
- Workers dedicados (expiracao VIP/reconciliacao/eventos).
- Hardening de observabilidade, alertas e logs estruturados.

---

## 9. Checklist de entrega para marketplace
- [ ] Deploy one-command com Docker Compose.
- [ ] Onboarding self-service funcional.
- [ ] Licenciamento dinamico ativo.
- [ ] Isolamento multi-tenant validado.
- [ ] Pagamentos VIP e webhook homologados.
- [ ] Testes criticos automatizados em CI.
- [ ] Documentacao de operacao e troubleshooting.

---

## 10. Nome e branding
- Nome oficial do produto neste plano: **Bot NCT**.
- Substituir gradualmente referencias a "NectAR" em:
  - templates do painel,
  - embeds padrao,
  - README e docs,
  - mensagens de log publicas.

Obs: a migracao de branding deve ser feita com cuidado para nao quebrar customizacoes existentes por guild.
