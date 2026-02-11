
import unittest
import os
import sys
import sqlite3
import shutil
import asyncio

# Adiciona o diretório raiz ao path para importar modulos
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from db import database
from db import models
from db import repositories
from db.repositories import guild_config, blacklist, warns
import config

class TestSecurityFeatures(unittest.TestCase):
    def setUp(self):
        # MOCK DATABASE CONNECTION
        # Usar banco em memória para isolamento total
        # IMPORTANTE: Setar _db_conn, pois é a variável interna usada pelo módulo
        self.mock_conn = sqlite3.connect(":memory:", check_same_thread=False)
        database._db_conn = self.mock_conn
        
        # Cria tabelas necessárias
        guild_config.init_guild_config_table()
        blacklist.init_blacklist_table()
        warns.init_warns_table()

    def tearDown(self):
        if database._db_conn:
            database._db_conn.close()
        database._db_conn = None

    def test_guild_config_security_defaults(self):
        """Testa se os defaults de segurança (Anti-Bot, Warns) estão corretos ao criar config."""
        async def run_test():
            guild_id = 999111
            
            # Força o default no módulo de config para garantir o teste
            original = config.DEFAULT_ANTI_BOT_ENABLED
            config.DEFAULT_ANTI_BOT_ENABLED = False
            
            try:
                # Cria config default
                config_obj = await repositories.get_guild_config(guild_id)
                
                # Verifica Defaults
                self.assertFalse(config_obj.anti_bot_enabled, "Anti-Bot deve vir desativado por padrão")
                self.assertEqual(config_obj.warn_limit, 3, "Warn Limit default deve ser 3")
                self.assertEqual(config_obj.warn_action, "timeout", "Warn Action default deve ser timeout")
            finally:
                config.DEFAULT_ANTI_BOT_ENABLED = original
            
        asyncio.run(run_test())

    def test_guild_config_persistence(self):
        """Testa se alterações nas configs de segurança são salvas."""
        async def run_test():
            try:
                guild_id = 123456
                config_obj = await repositories.get_guild_config(guild_id)
                
                updates = {
                    "anti_bot_enabled": True,
                    "warn_limit": 5,
                    "warn_action": "ban"
                }
                
                # Update retorna o config atualizado
                updated = await repositories.update_guild_config(guild_id, updates)
                
                # Limpar cache para forçar leitura do DB
                if guild_id in guild_config._cache:
                    del guild_config._cache[guild_id]
                    
                new_config = await repositories.get_guild_config(guild_id)
                
                self.assertTrue(new_config.anti_bot_enabled)
                self.assertEqual(new_config.warn_limit, 5)
                self.assertEqual(new_config.warn_action, "ban")
            except Exception as e:
                print(f"Erro no teste de persistencia: {e}")
                raise
            
        asyncio.run(run_test())

    def test_blacklist_operations(self):
        """Testa adicionar, remover e checar blacklist."""
        guild_id = 100
        user_id = 999
        admin_id = 888
        reason = "Spammer"
        
        # Adiciona
        blacklist.add_blacklist(guild_id, user_id, reason, admin_id)
        
        # Verifica
        entry = blacklist.check_blacklist(guild_id, user_id)
        self.assertIsNotNone(entry)
        self.assertEqual(entry['reason'], reason)
        
        # Lista
        all_blacklisted = blacklist.list_blacklist(guild_id)
        self.assertEqual(len(all_blacklisted), 1)
        
        # Remove
        blacklist.remove_blacklist(guild_id, user_id)
        entry = blacklist.check_blacklist(guild_id, user_id)
        self.assertIsNone(entry)

    def test_warn_system_logic(self):
        """Testa contagem de warns e lógica de limite."""
        guild_id = 200
        user_id = 555
        admin_id = 888
        
        # Adiciona 1 Warn
        # add_warn retorna (id, total) agora
        warn_id, count = warns.add_warn(guild_id, user_id, admin_id, "Warn 1")
            
        self.assertEqual(count, 1)
        
        # Adiciona 2 Warn
        warn_id, count = warns.add_warn(guild_id, user_id, admin_id, "Warn 2")
        self.assertEqual(count, 2)
        
        # Adiciona 3 Warn
        warn_id, count = warns.add_warn(guild_id, user_id, admin_id, "Warn 3")
        self.assertEqual(count, 3)
        
        # Limpa warns
        warns.clear_warns(guild_id, user_id)
        count = warns.count_warns(guild_id, user_id)
        self.assertEqual(count, 0)


if __name__ == '__main__':
    unittest.main()
