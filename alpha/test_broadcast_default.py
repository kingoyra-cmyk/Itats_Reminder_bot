import unittest
from v2.core import Bot
from cryptography.fernet import Fernet

class BroadcastDefaults(unittest.TestCase):
    def test_signup_stop_resume_and_rejoin(self):
        b = Bot(":memory:", Fernet.generate_key(), "admin")
        self.addCleanup(b.db.close)
        b.command("tg","123","/start")
        self.assertEqual(len(b.recipients()),1)
        b.command("tg","123","/stop")
        b.command("tg","123","/resume")
        self.assertEqual(b.recipients(),[])
        b.command("tg","123","/ikut")
        self.assertEqual(len(b.recipients()),1)
