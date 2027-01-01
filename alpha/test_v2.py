import unittest
from demo import link, Bot, Fernet, Expired
from v2.priority import label


class Multi(unittest.TestCase):
    def setUp(self):
        self.b = b = Bot(":memory:", Fernet.generate_key(), "admin")
        self.addCleanup(b.db.close)
        self.a = link(b, "a", "wa")
        self.j = link(b, "j", "wj")
        b.q("DELETE FROM queue WHERE event LIKE 'wa_welcome:%'")
        self.task = dict(id="1", name="SQL", due=9000)
        self.sent = []

    def deliver(self, now=0):
        self.b.drain(lambda *args: self.sent.append(args), now, 1000)
        return [x[1] for x in self.sent]

    def test_same_task(self):
        for u in [self.a, self.j, self.a]:
            self.b.sync(u, [self.task], 0)
        self.b.reminders(0)
        self.assertEqual(self.deliver(), ["a", "wa", "j", "wj"])

    def test_isolation(self):
        b = self.b
        b.connect(self.a, "secret-A")
        b.connect(self.j, "secret-J")
        b.connect(self.j, "secret-J2")
        self.assertNotIn(
            b"secret-A", b.q("select session from users where id=1").fetchone()[0]
        )

        def fetch(u, s):
            if s == "secret-J2":
                raise Expired
            if s != "secret-A":
                raise ValueError()
            return [self.task]

        b.poll(fetch, 0)
        self.assertEqual(self.deliver(), ["a", "wa", "j", "wj"])
        self.assertIn("SQL", self.sent[0][-1])
        self.assertIn("berakhir", self.sent[-1][-1])
        b.command("tg", "j", "/logout")
        self.assertIn("SQL", b.command("wa", "wa", "/tugas", 0))

    def test_broadcast(self):
        b = self.b
        self.assertNotIn("/kirim", b.command("tg", "a", "/broadcast hello"))
        draft = b.command("tg", "admin", "/broadcastwa halo")
        b.command("tg", "j", "/stop")
        cmd = draft.splitlines()[-1]
        b.command("tg", "admin", cmd)
        b.command("tg", "admin", cmd)
        self.assertEqual(self.deliver(), ["wa"])

    def test_retry(self):
        self.b.sync(self.a, [self.task], 0)

        def send(ch, a, t):
            if ch == "wa":
                raise TimeoutError()
            self.sent.append((ch, a, t))

        self.b.drain(send, 0)
        self.assertEqual(self.deliver(30), ["a", "wa"])

    def test_submit(self):
        self.b.sync(self.a, [self.task], 0)
        self.b.sync(self.a, [dict(self.task, submitted=True)], 10)
        self.assertFalse(self.deliver(100))

    def test_link(self):
        b = self.b
        code = b.command("tg", "x", "/hubungkanwa", 0).split()[-1]
        confirm = b.command("wa", "wx", "/taut " + code, 1).split()[-1]
        for user, c, t in [("x", code, 2), ("y", confirm, 2), ("x", confirm, 302)]:
            self.assertIn(
                "tidak berlaku", b.command("tg", user, "/konfirmasiwa " + c, t)
            )

    def test_priority(self):
        for hours,expected in [(0,"Lewat tenggat"),(.99,"Mendesak"),(1,"High"),
                               (23.99,"High"),(24,"Medium"),(72,"Medium"),(72.01,"Low")]:
            self.assertEqual(label(hours), expected)

    def test_deadline_order_across_channels(self):
        tasks=[dict(id=str(i),name=name,due=hours*3600) for i,(name,hours) in
               enumerate([("Later",90),("Soon",3),("First",0.5),("Middle",48)])]
        self.b.sync(self.a,tasks,0)
        for channel,addr in [("tg","a"),("wa","wa")]:
            result=self.b.command(channel,addr,"/prioritas",0)
            self.assertEqual([line.split()[0] for line in result.splitlines()],
                             ["Mendesak","High","Medium","Low"])
            self.assertNotIn("First",self.b.command(channel,addr,"/prioritas",1800))

    def test_200(self):
        for i in range(200):
            u = link(self.b, str(i), str(i) + "wa")
            self.b.sync(u, [self.task], 0)
        self.assertEqual(len(set(self.deliver())), 400)

    def test_reminder(self):
        self.b.sync(self.a, [self.task], 0)
        self.deliver()
        self.sent.clear()
        self.b.reminders(6001)
        self.b.reminders(6002)
        self.assertEqual(self.deliver(6002), ["a", "wa"])
