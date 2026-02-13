import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
from db import database
from db.repositories import vip_payments


class TestVipPaymentSettings(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        cls._db_path = tmp.name
        config.DATABASE_URL = f"sqlite:///{cls._db_path}"
        config.DB_FORCE_SQLITE = True
        config.DB_ENABLE_POSTGRES_BETA = False
        database._db_conn = None
        database._db_engine = None
        database._db_backend = None
        vip_payments._vip_payment_tables_ready = False
        vip_payments.init_vip_payment_tables()

    @classmethod
    def tearDownClass(cls):
        database.close()
        try:
            os.unlink(cls._db_path)
        except OSError:
            pass

    def setUp(self):
        database.execute("DELETE FROM vip_payment_settings")

    async def test_settings_redacts_secret_fields(self):
        await vip_payments.upsert_vip_payment_settings(
            123,
            {
                "mp_enabled": True,
                "mp_access_token": "token-123",
                "mp_webhook_secret": "secret-123",
                "mp_webhook_url": "https://example.test/webhook",
            },
        )
        ui_settings = await vip_payments.get_vip_payment_settings(123)
        self.assertTrue(ui_settings["mp_access_token_configured"])
        self.assertTrue(ui_settings["mp_webhook_secret_configured"])
        self.assertEqual(ui_settings["mp_access_token"], "")
        self.assertEqual(ui_settings["mp_webhook_secret"], "")

        gateway = await vip_payments.resolve_vip_payment_gateway(123)
        self.assertEqual(gateway["access_token"], "token-123")
        self.assertEqual(gateway["webhook_secret"], "secret-123")
        self.assertEqual(gateway["webhook_url"], "https://example.test/webhook")

    async def test_blank_update_preserves_existing_secret(self):
        await vip_payments.upsert_vip_payment_settings(
            123,
            {
                "mp_access_token": "token-a",
                "mp_webhook_secret": "secret-a",
            },
        )
        await vip_payments.upsert_vip_payment_settings(
            123,
            {
                "mp_access_token": "",
                "mp_webhook_secret": "",
            },
        )
        gateway = await vip_payments.resolve_vip_payment_gateway(123)
        self.assertEqual(gateway["access_token"], "token-a")
        self.assertEqual(gateway["webhook_secret"], "secret-a")

    async def test_list_webhook_secrets_collects_unique_values(self):
        await vip_payments.upsert_vip_payment_settings(
            10,
            {"mp_webhook_secret": "secret-x"},
        )
        await vip_payments.upsert_vip_payment_settings(
            11,
            {"mp_webhook_secret": "secret-y"},
        )
        await vip_payments.upsert_vip_payment_settings(
            12,
            {"mp_webhook_secret": "secret-x"},
        )
        secrets = await vip_payments.list_vip_payment_webhook_secrets()
        self.assertIn("secret-x", secrets)
        self.assertIn("secret-y", secrets)
        self.assertEqual(len(secrets), 2)
