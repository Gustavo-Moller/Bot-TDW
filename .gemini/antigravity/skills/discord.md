---
name: discord-bot-patterns
description: "Padrões de desenvolvimento para o bot Discord (discord.py) deste projeto. Cobre comandos, banco de dados, UI e utilitários."
---

# Padrões de Desenvolvimento do Bot

Este projeto utiliza `discord.py` com uma arquitetura específica. Siga estes padrões para manter consistência.

## 1. Comandos (Slash Commands)

Todos os comandos devem ser slash commands (`app_commands`).

### Estrutura Básica

```python
import discord
from discord import app_commands
from app.bot_instance import bot
from app.utils import command_logger, safe_defer
from app.commands.guard_helpers import get_ready_config
from app.commands.interaction_helpers import ensure_guild_interaction

@bot.tree.command(name="exemplo", description="Descrição do comando")
@app_commands.describe(arg="Descrição do argumento")
@command_logger("exemplo")
async def exemplo(interaction: discord.Interaction, arg: str) -> None:
    # 1. Obter configuração e verificar permissões/módulo
    guild_config = await get_ready_config(interaction, "nome_do_modulo")
    if guild_config is None:
        return  # Erro já enviado pelo helper

    # 2. Deferir (opcional, para operações longas)
    await safe_defer(interaction, ephemeral=True)

    # 3. Lógica do comando
    await interaction.followup.send(f"Olá {arg}!", ephemeral=True)
```

### Helpers Importantes

- **`get_ready_config(interaction, module)`**:
  - Busca `GuildConfig`.
  - Verifica se o módulo está ativado.
  - Verifica se o canal é permitido.
  - Retorna `None` (e responde ao usuário) se falhar.
- **`ensure_guild_interaction(interaction)`**: Garante que não é DM.
- **`safe_defer(interaction)`**: Faz defer sem erro se já respondido.
- **`command_logger("nome")`**: Decorator para logar uso e erros.

## 2. Banco de Dados (SQLite)

O acesso ao banco é feito via **Repositories** em `db/repositories/`.

### Estrutura de Repositório

```python
from db import database

def init_tabela() -> None:
    """Cria tabela se não existir."""
    database.execute('''
        CREATE TABLE IF NOT EXISTS tabela (
            id INTEGER PRIMARY KEY,
            texto TEXT NOT NULL
        )
    ''')

def create_item(texto: str) -> int:
    database.execute("INSERT INTO tabela (texto) VALUES (?)", (texto,))
    row = database.fetchone("SELECT last_insert_rowid()")
    return row[0] if row else 0
```

### Registro

1. Criar arquivo em `db/repositories/nome.py`.
2. Adicionar import em `db/repositories/__init__.py`.
3. Adicionar `init_tabela()` em `db/migrations.py`.

## 3. Interfaces (Views & Buttons)

Use `discord.ui.View` para interatividade. Views persistentes (que funcionam após reinício) devem ser registradas no `on_ready`.

### Criando View

```python
class MinhaView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)  # timeout=None para persistência

    @discord.ui.button(label="Clique", style=discord.ButtonStyle.primary, custom_id="minha_view_clique")
    async def clique(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Clicou!", ephemeral=True)
```

### Registrando Persistência

Em `app/events/core.py`:

```python
@bot.event
async def on_ready():
    # ...
    from app.commands.meu_modulo import MinhaView
    bot.add_view(MinhaView())
```

## 4. Utilitários Comuns (`app.utils`)

- `can_manage_messages(user, config)`: Verifica permissão de moderação.
- `user_tag(member)`: Retorna `User#1234` ou `User`.
- `format_roles(roles)`: Formata lista de cargos para exibição.

## 5. Checklist de Nova Feature

1.  **DB**: Criar tabela e funções CRUD em `db/repositories/`.
2.  **Migration**: Adicionar init no `db/migrations.py`.
3.  **Command**: Criar comando em `app/commands/` com structure padrão.
4.  **Register**: Importar comando em `app/commands/__init__.py`.
5.  **Events**: Se tiver View persistente, registrar em `app/events/core.py`.
6.  **Test**: Criar teste unitário em `tests/verify_feature.py`.
