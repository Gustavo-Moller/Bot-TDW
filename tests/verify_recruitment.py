"""
Verify recruitment/migration repository: tables, CRUD, invites, tracking.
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

from db import database

database._DB_PATH = _tmp.name
database._db_conn = None


class TestRecruitmentRepo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from db.repositories.recruitment import init_recruitment_tables
        init_recruitment_tables()

    def setUp(self):
        database.execute("DELETE FROM migrations")
        database.execute("DELETE FROM recruits")
        database.execute("DELETE FROM invite_tracker")

    # --- Migrations ---

    def test_create_migration(self):
        from db.repositories.recruitment import create_migration, get_migration
        mid = create_migration(100, 200, "Família X", 50, "Cidade Y")
        self.assertGreater(mid, 0)
        m = get_migration(mid)
        self.assertEqual(m["family_name"], "Família X")
        self.assertEqual(m["status"], "pending")

    def test_approve_migration(self):
        from db.repositories.recruitment import create_migration, update_migration_status, get_migration
        mid = create_migration(100, 200, "Família X", 50)
        update_migration_status(mid, "approved", approved_by=999)
        m = get_migration(mid)
        self.assertEqual(m["status"], "approved")
        self.assertEqual(m["approved_by"], 999)
        self.assertGreater(m["approved_at"], 0)

    def test_pending_list(self):
        from db.repositories.recruitment import create_migration, get_pending_migrations, update_migration_status
        create_migration(100, 200, "A", 10)
        mid2 = create_migration(100, 201, "B", 20)
        update_migration_status(mid2, "rejected")
        pending = get_pending_migrations(100)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["family_name"], "A")

    # --- Recruits ---

    def test_add_recruit(self):
        from db.repositories.recruitment import add_recruit, get_recruiter, count_recruits
        ok = add_recruit(100, recruiter_id=1, recruit_id=2, method="manual")
        self.assertTrue(ok)
        self.assertEqual(get_recruiter(100, 2), 1)
        self.assertEqual(count_recruits(100, 1), 1)

    def test_duplicate_recruit(self):
        from db.repositories.recruitment import add_recruit
        add_recruit(100, 1, 2, "manual")
        ok = add_recruit(100, 3, 2, "manual") # User 2 already recruited
        self.assertFalse(ok)

    def test_top_recruiters(self):
        from db.repositories.recruitment import add_recruit, get_top_recruiters
        add_recruit(100, 1, 10, "manual")
        add_recruit(100, 1, 11, "manual")
        add_recruit(100, 2, 12, "manual")
        
        top = get_top_recruiters(100)
        # Expecting [(1, 2), (2, 1)]
        self.assertEqual(top[0], (1, 2))
        self.assertEqual(top[1], (2, 1))

    # --- Invite Tracker ---

    def test_invite_tracking(self):
        from db.repositories.recruitment import update_invite_tracker, get_cached_invites, remove_invite_tracker
        update_invite_tracker(100, "ABC", 5, 1)
        cached = get_cached_invites(100)
        self.assertEqual(cached["ABC"]["uses"], 5)
        self.assertEqual(cached["ABC"]["inviter_id"], 1)
        
        # Update
        update_invite_tracker(100, "ABC", 6, 1)
        cached = get_cached_invites(100)
        self.assertEqual(cached["ABC"]["uses"], 6)
        
        # Remove
        remove_invite_tracker(100, "ABC")
        cached = get_cached_invites(100)
        self.assertNotIn("ABC", cached)

    @classmethod
    def tearDownClass(cls):
        database.close()
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
