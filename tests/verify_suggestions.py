"""
Verify suggestions repository: tables, CRUD, voting, status updates.
"""

import os
import sys
import unittest
import sqlite3
import tempfile

# Redirect import to use temp DB
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()

# Monkey-patch database module
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from db import database

# Point to temp DB
database._DB_PATH = _tmp.name
database._db_conn = None


class TestSuggestionsRepo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from db.repositories.suggestions import init_suggestions_tables
        init_suggestions_tables()

    def setUp(self):
        database.execute("DELETE FROM suggestions")
        database.execute("DELETE FROM suggestion_votes")

    def test_create_and_get(self):
        from db.repositories.suggestions import create_suggestion, get_suggestion
        sid = create_suggestion(guild_id=100, user_id=200, content="Adicionar cargo X")
        self.assertGreater(sid, 0)
        s = get_suggestion(sid, 100)
        self.assertIsNotNone(s)
        self.assertEqual(s["content"], "Adicionar cargo X")
        self.assertEqual(s["status"], "open")
        self.assertEqual(s["user_id"], 200)

    def test_get_nonexistent(self):
        from db.repositories.suggestions import get_suggestion
        self.assertIsNone(get_suggestion(999, 100))

    def test_set_message(self):
        from db.repositories.suggestions import create_suggestion, set_suggestion_message, get_suggestion
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        set_suggestion_message(sid, message_id=555, channel_id=666)
        s = get_suggestion(sid, 100)
        self.assertEqual(s["message_id"], 555)
        self.assertEqual(s["channel_id"], 666)

    def test_get_by_message(self):
        from db.repositories.suggestions import create_suggestion, set_suggestion_message, get_suggestion_by_message
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        set_suggestion_message(sid, message_id=777, channel_id=888)
        s = get_suggestion_by_message(777)
        self.assertIsNotNone(s)
        self.assertEqual(s["id"], sid)

    def test_vote(self):
        from db.repositories.suggestions import create_suggestion, add_vote, get_vote_counts
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        up, down = add_vote(sid, 100, user_id=1, vote=1)
        self.assertEqual(up, 1)
        self.assertEqual(down, 0)
        up, down = add_vote(sid, 100, user_id=2, vote=-1)
        self.assertEqual(up, 1)
        self.assertEqual(down, 1)

    def test_vote_change(self):
        from db.repositories.suggestions import create_suggestion, add_vote, get_vote_counts
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        add_vote(sid, 100, user_id=1, vote=1)
        # Change vote from up to down
        up, down = add_vote(sid, 100, user_id=1, vote=-1)
        self.assertEqual(up, 0)
        self.assertEqual(down, 1)

    def test_remove_vote(self):
        from db.repositories.suggestions import create_suggestion, add_vote, remove_vote
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        add_vote(sid, 100, user_id=1, vote=1)
        up, down = remove_vote(sid, 100, user_id=1)
        self.assertEqual(up, 0)
        self.assertEqual(down, 0)

    def test_get_user_vote(self):
        from db.repositories.suggestions import create_suggestion, add_vote, get_user_vote
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        self.assertIsNone(get_user_vote(sid, 100, 1))
        add_vote(sid, 100, user_id=1, vote=1)
        self.assertEqual(get_user_vote(sid, 100, 1), 1)

    def test_update_status(self):
        from db.repositories.suggestions import create_suggestion, update_suggestion_status, get_suggestion
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        ok = update_suggestion_status(sid, 100, "approved")
        self.assertTrue(ok)
        s = get_suggestion(sid, 100)
        self.assertEqual(s["status"], "approved")

    def test_update_status_invalid(self):
        from db.repositories.suggestions import create_suggestion, update_suggestion_status
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        ok = update_suggestion_status(sid, 100, "invalid_status")
        self.assertFalse(ok)

    def test_update_status_wrong_guild(self):
        from db.repositories.suggestions import create_suggestion, update_suggestion_status
        sid = create_suggestion(guild_id=100, user_id=200, content="Test")
        ok = update_suggestion_status(sid, guild_id=999, status="approved")
        self.assertFalse(ok)

    @classmethod
    def tearDownClass(cls):
        database.close()
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
