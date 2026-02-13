"""
Verify giveaways repository: tables, CRUD, entries, winner selection.
"""

import os
import sys
import unittest
import tempfile
import time

# Redirect import to use temp DB
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config

from db import database

# Force isolated SQLite file for this test module.
config.DATABASE_URL = f"sqlite:///{_tmp.name}"
config.DB_FORCE_SQLITE = True
config.DB_ENABLE_POSTGRES_BETA = False
database._db_conn = None
database._db_backend = None
database._db_engine = None


class TestGiveawaysRepo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from db.repositories.giveaways import init_giveaways_tables
        init_giveaways_tables()

    def setUp(self):
        database.execute("DELETE FROM giveaways")
        database.execute("DELETE FROM giveaway_entries")

    def test_create_and_get(self):
        from db.repositories.giveaways import create_giveaway, get_giveaway
        ends = time.time() + 3600
        gid = create_giveaway(guild_id=100, host_id=200, prize="Nitro", winners_count=1, ends_at=ends)
        self.assertGreater(gid, 0)
        g = get_giveaway(gid)
        self.assertIsNotNone(g)
        self.assertEqual(g["prize"], "Nitro")
        self.assertEqual(g["winners_count"], 1)
        self.assertFalse(g["ended"])
        self.assertFalse(g["cancelled"])

    def test_set_message(self):
        from db.repositories.giveaways import create_giveaway, set_giveaway_message, get_giveaway
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        set_giveaway_message(gid, message_id=555, channel_id=666)
        g = get_giveaway(gid)
        self.assertEqual(g["message_id"], 555)
        self.assertEqual(g["channel_id"], 666)

    def test_get_by_message(self):
        from db.repositories.giveaways import create_giveaway, set_giveaway_message, get_giveaway_by_message
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        set_giveaway_message(gid, message_id=777, channel_id=888)
        g = get_giveaway_by_message(777)
        self.assertIsNotNone(g)
        self.assertEqual(g["id"], gid)

    def test_add_entry(self):
        from db.repositories.giveaways import create_giveaway, add_entry, count_entries
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        ok = add_entry(gid, user_id=1)
        self.assertTrue(ok)
        self.assertEqual(count_entries(gid), 1)

    def test_duplicate_entry(self):
        from db.repositories.giveaways import create_giveaway, add_entry, count_entries
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        add_entry(gid, user_id=1)
        ok = add_entry(gid, user_id=1)
        self.assertFalse(ok)
        self.assertEqual(count_entries(gid), 1)

    def test_remove_entry(self):
        from db.repositories.giveaways import create_giveaway, add_entry, remove_entry, count_entries
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        add_entry(gid, user_id=1)
        ok = remove_entry(gid, user_id=1)
        self.assertTrue(ok)
        self.assertEqual(count_entries(gid), 0)

    def test_remove_nonexistent(self):
        from db.repositories.giveaways import create_giveaway, remove_entry
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        ok = remove_entry(gid, user_id=999)
        self.assertFalse(ok)

    def test_has_entered(self):
        from db.repositories.giveaways import create_giveaway, add_entry, has_entered
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        self.assertFalse(has_entered(gid, 1))
        add_entry(gid, user_id=1)
        self.assertTrue(has_entered(gid, 1))

    def test_get_entries(self):
        from db.repositories.giveaways import create_giveaway, add_entry, get_entries
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        add_entry(gid, user_id=1)
        add_entry(gid, user_id=2)
        add_entry(gid, user_id=3)
        entries = get_entries(gid)
        self.assertEqual(sorted(entries), [1, 2, 3])

    def test_pick_winners(self):
        from db.repositories.giveaways import create_giveaway, add_entry, pick_winners
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=2, ends_at=time.time() + 3600)
        for uid in range(1, 11):
            add_entry(gid, user_id=uid)
        winners = pick_winners(gid, 2)
        self.assertEqual(len(winners), 2)
        self.assertEqual(len(set(winners)), 2)  # No duplicates

    def test_pick_winners_limited(self):
        from db.repositories.giveaways import create_giveaway, add_entry, pick_winners
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=5, ends_at=time.time() + 3600)
        add_entry(gid, user_id=1)
        add_entry(gid, user_id=2)
        winners = pick_winners(gid, 5)
        self.assertEqual(len(winners), 2)  # Only 2 participants

    def test_pick_winners_none(self):
        from db.repositories.giveaways import create_giveaway, pick_winners
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        winners = pick_winners(gid, 1)
        self.assertEqual(len(winners), 0)

    def test_end_giveaway(self):
        from db.repositories.giveaways import create_giveaway, end_giveaway, get_giveaway
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        end_giveaway(gid)
        g = get_giveaway(gid)
        self.assertTrue(g["ended"])

    def test_cancel_giveaway(self):
        from db.repositories.giveaways import create_giveaway, cancel_giveaway, get_giveaway
        gid = create_giveaway(guild_id=100, host_id=200, prize="Test", winners_count=1, ends_at=time.time() + 3600)
        cancel_giveaway(gid)
        g = get_giveaway(gid)
        self.assertTrue(g["ended"])
        self.assertTrue(g["cancelled"])

    def test_active_giveaways(self):
        from db.repositories.giveaways import create_giveaway, get_active_giveaways
        # Past end time
        gid1 = create_giveaway(guild_id=100, host_id=200, prize="Past", winners_count=1, ends_at=time.time() - 10)
        # Future end time
        gid2 = create_giveaway(guild_id=100, host_id=200, prize="Future", winners_count=1, ends_at=time.time() + 3600)
        active = get_active_giveaways()
        active_ids = [g["id"] for g in active]
        self.assertIn(gid1, active_ids)  # Past end time = should be picked up
        self.assertNotIn(gid2, active_ids)  # Future = not yet

    def test_upsert_preserves_status_flags_and_updates_ends_at(self):
        from db.repositories.giveaways import (
            create_giveaway,
            end_giveaway,
            get_giveaway,
            upsert_giveaway_record,
        )
        gid = create_giveaway(
            guild_id=100,
            host_id=200,
            prize="Test",
            winners_count=1,
            ends_at=time.time() + 60,
        )
        end_giveaway(gid)
        after_end = get_giveaway(gid)
        self.assertTrue(after_end["ended"])
        new_ends_at = time.time() + 600
        upsert_giveaway_record(
            giveaway_id=gid,
            guild_id=100,
            channel_id=999,
            message_id=888,
            host_id=200,
            prize="Edited",
            winners_count=2,
            ends_at=new_ends_at,
            created_at=time.time(),
        )
        updated = get_giveaway(gid)
        self.assertTrue(updated["ended"])  # Must not reopen ended giveaways.
        self.assertFalse(updated["cancelled"])
        self.assertEqual(updated["channel_id"], 999)
        self.assertEqual(updated["message_id"], 888)
        self.assertEqual(updated["prize"], "Edited")
        self.assertEqual(updated["winners_count"], 2)
        self.assertAlmostEqual(float(updated["ends_at"]), float(new_ends_at), places=3)

    @classmethod
    def tearDownClass(cls):
        database.close()
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
