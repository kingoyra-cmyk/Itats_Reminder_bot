import unittest
from unittest.mock import patch
import run_baileys
from demo import Bot, link, Fernet
import whatsapp as adapter


class Combined(unittest.TestCase):
    def setUp(self):
        self.bot = Bot(":memory:", Fernet.generate_key(), "99")
        self.addCleanup(self.bot.db.close)
        self.uid = link(self.bot, "123", "123@lid")
        self.sent = []

    def test_offline(self):
        self.bot.sync(self.uid, [dict(id="1", name="PBO", due=9999)], 0)
        for t in (0, 100, 200):
            self.bot.drain(lambda *x: self.sent.append(x), t, wa_ready=False)
        self.assertEqual([x[0] for x in self.sent], ["tg"])
        self.bot.drain(lambda *x: self.sent.append(x), 201)
        self.assertEqual([x[0] for x in self.sent], ["tg", "wa"])

    def test_attendance(self):
        link(self.bot, "456", "456@lid")
        snap = dict(tasks=[], attendance=[dict(mata_kuliah="PBO", batas="11 WIB", sudah_hadir=False)])
        for _ in range(2):
            self.bot.apply_snapshot(self.uid, snap, 0)
        self.bot.drain(lambda *x: self.sent.append(x), 0)
        self.assertEqual([x[1] for x in self.sent], ["123","123@lid"])
        self.assertIn("PBO", self.bot.command("wa","123@lid","/cek",0))
        self.assertNotIn("PBO", self.bot.command("tg","456","/cek",0))

    def test_stop(self):
        self.bot.command("wa", "123@lid", "STOP")
        self.assertEqual(self.bot.recipients(self.uid), [(self.uid,"tg","123")])

    def test_parse(self):
        html = '<table id="table_id"><tbody><tr><td>1</td><td>Basis Data</td><td>SQL</td><td>Belum</td><td></td><td></td><td>2027-01-01 12:00</td></tr></tbody></table>'
        first = adapter.parse_tasks(html)[0]
        second = adapter.parse_tasks(html.replace("Belum","Sudah"))[0]
        self.assertEqual(first["id"], second["id"])
        self.assertFalse(first["submitted"])
        self.assertTrue(second["submitted"])

    def test_refresh(self):
        self.bot.connect(self.uid, {"session_cookie":"old"})
        with patch.object(adapter.service, "check_tasks",return_value=(0,"fresh","new",False)), patch.object(
                adapter.service,"check_presensi",return_value=([],False)), patch.object(adapter.requests,"get") as get:
            get.return_value.status_code = 503
            self.bot.poll(adapter.fetch, 0)
        token = self.bot.q("SELECT session FROM users WHERE id=?", (self.uid,)).fetchone()[0]
        self.assertNotIn(b"fresh",token)
        self.assertIn(b"fresh",self.bot.box.decrypt(token))
