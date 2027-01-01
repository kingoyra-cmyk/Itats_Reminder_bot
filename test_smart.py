import unittest
from datetime import datetime
from unittest.mock import patch
import smart_reminder as sr
import test_hybrid


class Cases(unittest.TestCase):
    setUp = test_hybrid.Hybrid.setUp
    main_cmd = test_hybrid.Hybrid.main_cmd
    main_request = test_hybrid.Hybrid.main_request
    wa = test_hybrid.Hybrid.wa

    def start(self, hour=8, minute=0, mode="personal"):
        self.main_cmd("/start",mode=mode)
        with self.bot.db:
            self.bot.q("UPDATE users SET wa='77777@lid' WHERE tg='123'")
        self.base = int(datetime(2032,1,10,hour,minute,tzinfo=sr.WIB).timestamp())
        self.snap = dict(attendance=[],tasks=[])
        self.payload = dict(op="sync",targets=["123"],mode="personal",snapshot=self.snap,
                            smart_names={"123":"Nia"},empty=True)

    def sync(self, minutes):
        self.now=self.base+minutes*60
        with patch("hybrid_backend.time.time",return_value=self.now):
            res=self.main_request(**self.payload)
            self.assertEqual(res.status_code,200)
            self.assertEqual(res.json["smart_handled"],["123"])
            return self.wa(op="pull",ready=True)["items"]

    def pending(self,minutes):
        due=datetime.fromtimestamp(self.base+minutes*60,sr.WIB)
        self.snap["attendance"]=[dict(mata_kuliah="PBO",batas=due.strftime("%d-%m-%Y, %H:%M WIB"),sudah_hadir=False)]

    def shared_first(self):
        self.start(mode="shared")
        self.payload["mode"]="shared"
        self.pending(240)
        self.snap["tasks"]=[dict(id="c"*12,name="Shared task",due=self.base+86400,submitted=False)]
        self.payload["empty"]=False
        with patch("hybrid_backend.time.time",return_value=self.base):
            self.assertEqual(self.main_request(**self.payload).json["smart_handled"],["123"])
        self.payload["mode"]="personal"
        self.snap.update(tasks=[],attendance=[])
        self.payload["empty"]=True

    def test_personal_sync_replaces_shared_feed_once(self):
        self.shared_first()
        with self.bot.db:
            self.bot.q("INSERT INTO queue(u,event,ch,addr,body) SELECT id,'bc:test','tg',tg,'hello' FROM users WHERE tg='123'")
        self.pending(180)
        self.snap["attendance"][0]["mata_kuliah"]="Basis Data"
        self.snap["tasks"]=[dict(id="d"*12,name="Personal task",due=self.base+86400,submitted=False)]
        self.payload["empty"]=False
        item,=self.sync(1)
        for phrase in ("Classroom pribadimu","Basis Data","Personal task","Nia"):
            self.assertIn(phrase,item["text"])
        self.assertNotIn("Shared task",item["text"])
        self.assertNotIn("PBO",item["text"])
        self.wa(op="ack",results=[dict(item,ok=True)])
        self.assertFalse(self.sync(2))
        self.assertEqual(self.main_request(**dict(self.payload,mode="shared")).json["smart_handled"],[])
        self.assertEqual(self.bot.q("SELECT state FROM queue WHERE event='bc:test'").fetchone()[0],"sent")
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE ch='tg' AND state='sent' AND event LIKE 'sr:%' AND (body LIKE '%Basis Data%' OR body LIKE '%Personal task%')").fetchone()[0],2)
        self.assertTrue(self.sync(161))

    def test_personal_command_then_empty_sync(self):
        self.shared_first()
        self.main_cmd("/status",mode="personal")
        self.assertFalse(self.bot.q("SELECT 1 FROM tasks").fetchone())
        self.assertFalse(self.bot.q("SELECT 1 FROM attendance").fetchone())
        self.snap["attendance"]=None
        self.assertFalse(self.sync(1))
        self.snap["attendance"]=[]
        item,=self.sync(2)
        self.assertIn("Tidak ada presensi tertunda",item["text"])
        self.assertIn("Belum ada tugas aktif",item["text"])

    def test_multi_target_cannot_switch_shared_feed(self):
        self.shared_first()
        res=self.main_request(**dict(self.payload,targets=["123","234"]))
        self.assertEqual(res.json["smart_handled"],[])
        self.assertEqual(self.bot.q("SELECT name FROM tasks").fetchone()[0],"Shared task")

    def request_manual(self,kind,minutes=1,target="all"):
        with patch("admin_panel.time.time",return_value=self.base+60*minutes):
            headers={"X-Admin":"1"}
            self.assertEqual(self.client.post("/login",json={"password":self.env["ADMIN_PASSWORD"]},headers=headers).status_code,200)
            return self.client.post("/api/action",json=dict(op="remind",kind=kind,target=target),headers=headers)

    def test_deadline_notice(self):
        for seconds, expected in [(3599,"Mendesak"),(3600,"High"),(86400,"Medium"),(259201,"Low")]:
            self.assertIn("Prioritas "+expected,sr.message("t","Nia","Tugas",100+seconds,100,"new"))
        self.assertNotIn("Prioritas",sr.message("t","Nia","Tugas",None,100,"new"))

    def test_manual_fresh_and_once(self):
        self.start()
        self.pending(720)
        self.check_once(0,"PBO")
        self.assertEqual(self.request_manual("a",target=999).json["count"],0)
        self.assertEqual(self.request_manual("a").json["count"],1)
        self.assertEqual(self.request_manual("a").json["count"],0)
        self.check_once(2,"PBO")
        self.assertEqual(self.request_manual("a",8).json["count"],1)
        self.snap["attendance"][0]["sudah_hadir"]=True
        self.assertFalse(self.sync(9))

    def test_manual_tasks_quiet_and_expiry(self):
        self.start()
        self.snap["tasks"]=[dict(id="d"*12,name="Basis Data",due=self.base+8*86400,submitted=False)]
        self.payload["empty"]=False
        self.check_once(0,"Basis Data")
        self.assertEqual(self.request_manual("x").status_code,400)
        self.assertEqual(self.request_manual("t").json["count"],1)
        self.check_once(2,"Basis Data")
        self.request_manual("t",8)
        self.assertFalse(self.sync(24))
        self.assertTrue(self.request_manual("t",900).json["quiet"])

    def test_health_admin_only(self):
        self.start()
        self.main_cmd("/start",uid=234)
        def report(**kw):
            self.wa(op="pull",separateTick=True,**kw)
            return self.bot.q("SELECT addr,body FROM queue WHERE event LIKE 'health:%' ORDER BY id").fetchall()
        self.assertEqual(len(report(ready=True)),1)
        self.assertEqual(len(report(ready=True)),1)
        self.assertEqual(len(report(ready=False,relayVersion=2)),1)
        for _ in range(2):
            rows=report(ready=False,relayVersion=2,needsPairing=True)
            self.assertEqual(len(rows),2)
            self.assertEqual({r[0] for r in rows},{"123"})
            self.assertIn("ditautkan ulang",rows[-1][1])
        report(ready=True,relayVersion=2)
        self.assertEqual(len(report(ready=False,relayVersion=2,needsPairing=True)),3)

    def check_once(self, minutes, phrase):
        item,=self.sync(minutes)
        self.assertIn(phrase,item["text"])
        self.assertIn("Halo, Nia!",item["text"])
        self.wa(op="ack",results=[dict(item,ok=True)])
        self.assertFalse(self.sync(minutes))
        with self.bot.db:
            self.bot.q("UPDATE queue SET state='sent' WHERE ch='tg' AND state='ready'")

    def test_attendance(self):
        self.start()
        self.pending(300)
        for t,phrase in [(0,"DIBUKA"),(60,"4 jam"),(180,"2 jam"),(240,"1 jam"),(270,"30 menit"),(290,"10 menit")]:
            self.check_once(t,phrase)
        self.assertFalse(self.sync(300))
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE state='sent'").fetchone()[0],12)

    def test_update_then_done(self):
        self.start()
        self.pending(100)
        self.check_once(0,"PBO")
        self.pending(220)
        self.check_once(1,"Batas berubah")
        self.snap["attendance"][0]["sudah_hadir"]=True
        self.assertFalse(self.sync(80))

    def test_quiet_and_urgent(self):
        self.start(22,10)
        self.pending(90)
        self.assertFalse(self.sync(0))
        self.check_once(30,"1 jam")
        self.check_once(60,"30 menit")
        self.check_once(80,"10 menit")

    def test_tasks(self):
        self.start()
        self.payload["empty"]=False
        task=dict(id="a"*12,name="Bisnis - Proposal",due=self.base+5*86400,submitted=False)
        self.snap["tasks"]=[task]
        for t in (0,1440,2880,4320,5760,7140):
            self.check_once(t,"Proposal")
        task["submitted"]=True
        self.assertFalse(self.sync(7141))

    def test_count_only(self):
        self.start(23)
        self.payload.update(empty=False,task_summary=dict(count=2,revision="a"*24))
        self.assertFalse(self.sync(0))
        self.check_once(420,"2 Tugas")
        self.assertFalse(self.sync(421))
        self.check_once(1860,"2 Tugas")
        self.payload["empty"]=True
        self.assertFalse(self.sync(3300))

    def test_off_and_custom(self):
        self.start()
        self.pending(180)
        self.check_once(0,"PBO")
        self.assertFalse(sr.valid(dict(sr.DEFAULTS,first=False)))
        self.assertFalse(sr.valid(dict(sr.DEFAULTS,start="25:00")))
        with self.bot.db:
            self.bot.q("INSERT INTO admin_config VALUES('smart-settings',?)",(sr.json.dumps(dict(sr.DEFAULTS,first=15)),))
        self.check_once(15,"PBO")
        with self.bot.db:
            self.bot.q("UPDATE admin_config SET value=? WHERE name='smart-settings'",(sr.json.dumps(dict(sr.DEFAULTS,enabled=False)),))
        self.assertFalse(self.sync(170))

    def test_done_cancels_retries(self):
        self.start()
        self.pending(90)
        self.assertEqual(len(self.sync(0)),1)
        self.snap['attendance']=[]
        self.assertFalse(self.sync(5))
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE state='ready'").fetchone()[0],0)


    def test_device_notifications(self):
        self.main_cmd("/start",mode="device")
        now = datetime(2032,1,10,12,tzinfo=sr.WIB).timestamp()
        snap=dict(tasks=[],attendance=[dict(mata_kuliah="Fisika",batas="17:00",sudah_hadir=False)])
        for delta in (0,60,3600):
            self.bot.apply_snapshot(1,snap,now+delta)
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE event LIKE 'sr:a:%'").fetchone()[0],2)

    def test_quiet_priority_and_catchup(self):
        self.start(8)
        self.payload["empty"]=False
        task=dict(id="b"*12,name="Algoritma",due=self.base+8*3600,submitted=False)
        self.snap["tasks"]=[task]
        self.check_once(0,"Algoritma")
        self.check_once(120,"6 jam")
        self.check_once(300,"3 jam")
        self.check_once(420,"1 jam")
        task["due"]+=86400
        self.check_once(421,"Batas berubah")
        self.assertFalse(self.sync(422))

    def test_overnight_window(self):
        self.start(23)
        self.pending(70)
        self.assertFalse(self.sync(0))
        self.assertTrue(sr.urgent_window(self.bot.q,self.base))
        self.assertFalse(sr.urgent_window(self.bot.q,self.base+71*60))

    def test_no_repeat_on_upgrade(self):
        self.start()
        self.pending(300)
        self.payload["known_attendance"]=["PBO sampai 10-01-2032, 13:00 WIB"]
        self.assertFalse(self.sync(0))
        self.check_once(60,"PBO")

    def test_fallback_name_and_time(self):
        self.start()
        self.payload["smart_names"]={"123":""}
        self.pending(90)
        item,=self.sync(0)
        self.assertIn("Sobat ITATS",item["text"])
        self.assertIn("09.30 WIB",item["text"])
