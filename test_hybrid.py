import tempfile, sqlite3, time, unittest, secrets
from pathlib import Path
from unittest.mock import patch
from hybrid_backend import make_app, Bot
from cryptography.fernet import Fernet


class Hybrid(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"worker.db"
        self.env={key:secrets.token_hex(32) for key in ("ADMIN_PASSWORD","PANEL_SECRET","WA_RELAY_SECRET","WEBHOOK_SECRET","CRON_SECRET")}
        self.env.update(TG_TOKEN="fake",ADMIN_TG="123",V2_HOST="localhost",REMINDER_KEY=Fernet.generate_key().decode())
        self.bot=Bot(self.path,self.env["REMINDER_KEY"].encode(),"123")
        self.bot.q("CREATE TABLE local_sync(u INTEGER PRIMARY KEY,pair_hash TEXT,pair_until REAL,device_hash TEXT,synced REAL,status TEXT)")
        self.addCleanup(self.bot.db.close)
        def connect():
            c=sqlite3.connect(self.path)
            c.row_factory=sqlite3.Row
            return c
        self.env["VERCEL_URL"]="build.example.org"
        self.client=make_app(connect,self.env).test_client()
        self.post=patch("hybrid_backend.requests.post").start()
        self.addCleanup(patch.stopall)
        self.post.return_value.status_code=200
        self.post.return_value.json.return_value={"ok":True}
        self.n=0

    def telegram(self,text,uid=123):
        self.n+=1
        r=self.client.post("/hooks/telegram",json=dict(update_id=self.n,message={"chat":{"id":uid,"type":"private"},"from":{"id":uid},"text":text}),
            headers={"X-Telegram-Bot-Api-Secret-Token":self.env["WEBHOOK_SECRET"]})
        self.assertEqual(r.status_code,200)
        return self.post.call_args.kwargs["json"]["text"]

    def wa(self,**payload):
        r=self.client.post("/hooks/wa",json=payload,headers={"Authorization":"Bearer "+self.env["WA_RELAY_SECRET"]})
        self.assertEqual(r.status_code,200)
        return r.json

    def main_request(self,**body):
        self.env["ITATS_BRIDGE_SECRET"]="s"*40
        return self.client.post("/hooks/main",json=body,headers={"Authorization":"Bearer "+"s"*40})

    def main_cmd(self,text,mode="shared",uid=123):
        self.n+=1
        r=self.main_request(op="command",tg=str(uid),name="<Admin>",mode=mode,text=text,mid=self.n)
        self.assertEqual(r.status_code,200)
        return r.json["messages"][-1]["text"]

    def test_personal_deadline_import(self):
        self.main_cmd("/start")
        with self.bot.db:
            self.bot.q("UPDATE users SET wa='55123@lid' WHERE tg='123'")
        args=dict(op="sync",mode="shared",targets=["123"],snapshot=dict(tasks=[],attendance=[]),
                  task_summary=dict(count=2,revision="a"*24))
        self.main_request(**args)
        def send(msg,addr="55123@lid"):
            return self.wa(op="command",addr=addr,text=msg,id=secrets.token_hex(8))["reply"]
        msg="/catat 2035-01-20 10:45 BMC dan Branding\n2035-01-20 10:50 Proposal Bisnis"
        self.assertIn("Tautkan",send(msg,"99999@lid"))
        self.assertIn("YYYY",send(msg+"\nbad"))
        self.assertEqual(self.bot.q("SELECT count(*) FROM tasks").fetchone()[0],0)
        for _ in range(2):
            self.assertIn("Detail tersimpan",send(msg))
        self.main_request(**args)
        self.assertIn("10.45 WIB",send("/cek"))
        self.assertIn("2. Proposal",send("/tugas"))
        tasks=self.bot.q("SELECT k,due FROM tasks ORDER BY due").fetchall()
        self.assertEqual(len(tasks),2)
        self.assertEqual(tasks[1][1]-tasks[0][1],300)
        self.bot.reminders(tasks[0][1]-3590)
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE task IS NOT NULL AND ch='wa'").fetchone()[0],2)
        self.assertIn("dihentikan",send("/selesai "+tasks[0][0][7:]))
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE task=? AND state='ready'",(tasks[0][0],)).fetchone()[0],0)
        self.main_request(**args,empty=True)
        self.assertEqual(self.bot.q("SELECT count(*) FROM tasks WHERE done=0").fetchone()[0],0)

    def test_task_summary(self):
        self.main_cmd("/start")
        with self.bot.db:
            self.bot.q("UPDATE users SET wa='55123@lid' WHERE tg='123'")
        args=dict(op="sync",mode="shared",targets=["123"],snapshot=dict(tasks=[],attendance=[]),
                  task_summary=dict(count=2,revision="a"*24))
        for _ in range(2):
            self.assertTrue(self.main_request(**args).json["ok"])
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE ch='wa' AND state='ready'").fetchone()[0],1)
        reply=self.wa(op="command",addr="55123@lid",text="/tugas",id="summary")["reply"]
        self.assertIn("📖 2 Tugas Belum Selesai",reply)
        self.assertIn("Detail belum terbaca",reply)
        def check(msg):
            return self.wa(op="command",addr="55123@lid",text=msg,id=secrets.token_hex(8))["reply"]
        self.assertIn("Ringan* (38/100)",check("/cek"))
        self.assertIn("Tinggi* (75/100)",check("/cek 6"))
        self.assertIn("Masukkan",check("/cek -1"))
        self.main_request(**args,empty=True)
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE state='ready'").fetchone()[0],0)

    def test_classroom_wa_format(self):
        from datetime import datetime
        from task_notice import WIB
        self.main_cmd("/start")
        with self.bot.db:
            self.bot.q("UPDATE users SET wa='55123@lid' WHERE tg='123'")
        due=int(datetime(2035,1,20,10,45,tzinfo=WIB).timestamp())
        course="Kewirausahaan Berbasis Teknologi"
        tasks=[dict(id=k*12,due=due+n,name=course+" Kelas: P1 - "+name+" Minggu ke-13",submitted=False)
               for k,n,name in [("a",300,"Membuat Proposal Bisnis"),("b",0,"Tugas Membuat BMC dan Branding")]]
        attendance=[dict(mata_kuliah=course,batas="08.03 WIB",sudah_hadir=False)]
        self.main_request(op="sync",mode="shared",targets=["123"],snapshot=dict(tasks=tasks,attendance=attendance))
        reply=self.wa(op="command",addr="55123@lid",text="/cek",id="full")["reply"]
        auto=next(i["text"] for i in self.wa(op="pull",ready=True)["items"] if "Status Tugas" in i["text"])
        for msg in (reply,auto):
            self.assertIn("1. Tugas Membuat BMC dan Branding\n🏫 "+course+"\n⏰ 20 Januari 2035, 10.45 WIB",msg)
            self.assertIn("2. Membuat Proposal Bisnis\n🏫 "+course+"\n⏰ 20 Januari 2035, 10.50 WIB",msg)
        self.assertIn("📝 *Belum Presensi*",reply)

    def test_one_numbered_wa_message(self):
        self.main_cmd("/start")
        with self.bot.db:
            self.bot.q("UPDATE users SET wa='55123@lid' WHERE tg='123'")
        due=int(time.time())+5000
        tasks=[dict(id=k*12,due=due+n,name=name,submitted=False)
               for k,n,name in [("a",300,"Proposal"),("b",0,"BMC")]]
        for _ in range(2):
            self.main_request(op="sync",mode="shared",targets=["123"],snapshot=dict(tasks=tasks,attendance=[]))
        item,=self.wa(op="pull",ready=True)["items"]
        self.assertIn("1. BMC",item["text"])
        self.assertIn("2. Proposal",item["text"])
        self.assertEqual(item["text"].count("⏰"),2)

    def test_main_to_wa(self):
        self.assertEqual(self.client.post("/hooks/main",json={}).status_code,403)
        welcome=self.main_cmd("/start")
        self.assertIn("Kelas utama",welcome)
        self.assertIn("Bot Pengingat ITATS",welcome)
        self.assertIn("&lt;Admin&gt;",welcome)
        self.assertNotIn("\\n",welcome)
        self.assertEqual([line.split()[1] for line in welcome.splitlines() if line.startswith("• /")],
                         "/cek /status /pause /resume /hubungkan /hubungkanwa /putuswa /logout /cek /prioritas /fuzzy".split())
        self.assertIn("/ikut",welcome)
        self.assertIn("/stop",welcome)
        code=self.main_cmd("/hubungkanwa").split()[-1]
        self.wa(op="command",addr="55123@lid",text="/taut "+code,id="1")
        self.assertTrue(self.post.call_args.args[0].endswith("/api/bridge"))
        val=self.post.call_args.kwargs["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[-1]
        self.assertIn("tidak berlaku",self.main_cmd("/konfirmasiwa "+val,uid=234))
        self.assertIn("terhubung",self.main_cmd("/konfirmasiwa "+val))
        self.main_cmd("/hubungkan",mode="device",uid=234)
        data=dict(tasks=[dict(id="a"*12,due=int(time.time())+8000,submitted=False,name="Materi")],
                  attendance=[dict(mata_kuliah="Basis Data",batas="12.00",sudah_hadir=False)])
        for _ in range(2):
            self.assertTrue(self.main_request(op="sync",snapshot=data,targets=["123","234"],mode="shared").json["ok"])
        self.assertEqual(self.bot.q("SELECT count(*) FROM tasks").fetchone()[0],1)
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE ch='tg'").fetchone()[0],0)
        self.assertEqual(len(self.wa(op="pull",ready=True)["items"]),3)
        self.assertIn("Materi",self.main_cmd("/prioritas"))
        self.assertIn("bot utama",self.telegram("/logout"))
        self.assertIn("Terhubung",self.main_cmd("/status"))
        self.main_cmd("/pause")
        self.assertIn("Dijeda",self.main_cmd("/status"))

    def test_device_private(self):
        import re,hashlib
        code=re.search("<code>(.+?)</code>",self.main_cmd("/hubungkan","device"))[1]
        key="x"*40
        def submit(auth,uid="123",**data):
            return self.client.post("/hooks/classroom",json=dict(tg=uid,**data),
                    headers={"Authorization":"Bearer "+auth}).status_code
        pair={"device_hash":hashlib.sha256(key.encode()).hexdigest()}
        self.assertEqual(submit(code,"999",**pair),401)
        self.assertEqual(submit(code,**pair),200)
        self.assertEqual(submit(code,**pair),401)
        snap=dict(tasks=[],attendance=[])
        self.assertEqual(submit(key,snapshot=snap,cookie="bad"),400)
        self.assertEqual(submit(key,snapshot=snap),200)
        self.main_cmd("/logout","device")
        self.assertEqual(submit(key,snapshot=snap),401)

    def pair(self):
        code=self.telegram("/hubungkanwa").split()[-1]
        self.wa(op="command",addr="55123@lid",text="/taut "+code,id="1")
        code=self.post.call_args.kwargs["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[-1]
        self.assertIn("terhubung",self.telegram("/konfirmasiwa "+code))
        with self.bot.db:
            self.bot.q("DELETE FROM queue WHERE event LIKE 'wa_welcome:%'")

    def callback(self,data,uid=123):
        cb={"id":"q","from":{"id":uid},"message":{"message_id":7,"chat":{"id":uid,"type":"private"}},"data":data}
        r=self.client.post("/hooks/telegram",json={"callback_query":cb},
                           headers={"X-Telegram-Bot-Api-Secret-Token":self.env["WEBHOOK_SECRET"]})
        self.assertEqual(r.status_code,200)

    def buttons(self):
        from urllib.parse import urlparse,parse_qs
        self.bot.q("INSERT INTO admin_config VALUES('wa_bot_phone','628000000000') ON CONFLICT DO NOTHING")
        self.bot.db.commit()
        self.telegram("/hubungkanwa")
        url=urlparse(self.post.call_args.kwargs["json"]["reply_markup"]["inline_keyboard"][0][0]["url"])
        self.assertEqual((url.scheme,url.netloc,url.path),("https","wa.me","/628000000000"))
        text=parse_qs(url.query)["text"][0]
        self.assertRegex(text,r"^/taut [0-9a-f]{16}$")
        wa=self.wa(op="command",addr="55555@lid",text=text,id=text)["reply"]
        tg=self.post.call_args.kwargs["json"]
        self.assertIn(wa.split("*")[1],tg["text"])
        self.assertEqual(tg["chat_id"],"123")
        return [b["callback_data"] for b in tg["reply_markup"]["inline_keyboard"][0]]

    def test_buttons_bound_to_owner_single_use(self):
        yes,no=self.buttons()
        self.callback(yes,456)
        self.assertEqual(self.bot.q("SELECT count(*) FROM users WHERE wa IS NOT NULL").fetchone()[0],0)
        self.callback(yes)
        self.assertIn("berhasil",self.post.call_args.kwargs["json"]["text"])
        self.callback(no)
        self.callback(yes)
        self.assertEqual(self.bot.q("SELECT wa FROM users WHERE tg='123'").fetchone()[0],"55555@lid")
        self.assertEqual(self.bot.q("SELECT count(*) FROM links").fetchone()[0],0)

    def test_cancel_or_expire(self):
        yes,no=self.buttons()
        self.callback(no)
        self.callback(yes)
        yes,no=self.buttons()
        self.bot.q("UPDATE links SET until=0")
        self.bot.db.commit()
        self.callback(yes)
        self.assertIsNone(self.bot.q("SELECT wa FROM users WHERE tg='123'").fetchone()[0])

    def test_config_diagnostics(self):
        with self.assertRaisesRegex(RuntimeError,"ADMIN_PASSWORD") as err:
            make_app(config=dict(self.env,ADMIN_PASSWORD="short-secret"))
        self.assertNotIn("short-secret",str(err.exception))
        with self.assertRaisesRegex(RuntimeError,"PANEL_SECRET"):
            make_app(config=dict(self.env,PANEL_SECRET=self.env["CRON_SECRET"]))
        with self.assertLogs(level="ERROR") as logs:
            c=make_app(config=dict(self.env,CRON_SECRET="")).test_client()
        self.assertIn("CRON_SECRET (missing)",str(logs.output))
        with c.get("/") as page:
            self.assertEqual(page.status_code,200)
        self.assertEqual(c.get("/api/state").status_code,401)
        self.assertEqual(c.post("/hooks/monitor").status_code,503)

    def test_setup_telegram(self):
        self.env.update(TG_TOKEN="123:"+"a"*35,LEGACY_BOT_ID="123")
        def setup():
            return self.client.post("/api/telegram/setup",json={},headers={"X-Admin":"1"})
        self.assertEqual(setup().status_code,401)
        self.client.post("/login",json={"password":self.env["ADMIN_PASSWORD"]},headers={"X-Admin":"1"})
        self.assertIn("lama",setup().json["message"])
        self.post.assert_not_called()
        self.env["LEGACY_BOT_ID"]="999"
        from unittest.mock import Mock
        def result(value):
            return Mock(status_code=200,json=lambda:dict(ok=True,result=value))
        me=result(dict(is_bot=True,id=123,username="test"))
        self.post.side_effect=[me,result(dict(url="https://example.org/old"))]
        self.assertIn("tidak diubah",setup().json["message"])
        self.assertEqual(self.post.call_count,2)
        self.post.side_effect=[me,result(dict(url="")),result(True),result(dict(url="https://localhost/hooks/telegram",allowed_updates=["message","callback_query"]))]
        self.assertIn("@test",setup().json["message"])
        self.assertFalse(self.post.call_args_list[-2].kwargs["json"]["drop_pending_updates"])

    def test_telegram_reference_style(self):
        first=self.telegram("/start")
        self.assertIn("🎉 <b>Halo,",first)
        self.assertIn("• /cek –",first)
        self.assertIn("/hubungkanwa",first)
        self.assertIn("Belum terhubung",first)
        self.assertEqual(self.post.call_args.kwargs["json"]["parse_mode"],"HTML")
        check=self.telegram("/cek")
        self.assertIn("STATUS CLASSROOM ITATS HARI INI",check)
        self.assertIn("WIB",check)
        self.assertNotIn("Semua beres",check)
        self.assertIn("90/100",self.telegram("/fuzzy 5 6"))
        self.assertIn("STATUS PENGINGAT",self.telegram("/status"))
        self.bot.connect(1,{"session_cookie":"dummy"})
        self.bot.apply_snapshot(1,dict(tasks=[dict(id="a",name="<SQL> & PHP",due=time.time()+3600)],attendance=[]),time.time())
        result=self.telegram("/cek 6")
        self.assertIn("&lt;SQL&gt; &amp; PHP",result)
        self.assertIn("Urgensi tugas",result)

    def test_auth(self):
        for url in ("telegram","wa","monitor"):
            self.assertEqual(self.client.post("/hooks/"+url,json={}).status_code,403)
        self.assertEqual(self.client.get("/api/state").status_code,401)

    def test_broadcast_claim_and_ack(self):
        self.pair()
        self.telegram("/start",456)
        self.telegram(self.telegram("/broadcast Halo").splitlines()[-1])
        self.assertEqual(self.wa(op="pull",ready=False)["items"],[])
        item,=self.wa(op="pull",ready=True)["items"]
        self.assertEqual(item["addr"],"55123@lid")
        self.assertFalse(self.wa(op="pull",ready=True)["items"])
        self.wa(op="ack",results=[dict(item,ok=True)])
        self.assertEqual(self.bot.q("select count(*) from queue where state='sent'").fetchone()[0],3)

    def test_long_attendance_history(self):
        self.main_cmd("/start")
        past=dict(mata_kuliah="Past",batas="07.00",sudah_hadir=True)
        current=dict(mata_kuliah="Bahasa Indonesia",batas="09.00",sudah_hadir=False)
        snap=dict(tasks=[],attendance=[past]*30+[current])
        result=self.main_request(op="sync",snapshot=snap,targets=["123"],mode="shared")
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.bot.q("SELECT summary FROM attendance").fetchone()[0],
                         "Bahasa Indonesia sampai 09.00")

    def test_attendance_survives_bad_task(self):
        from hybrid_backend import bridge_snapshot
        item=dict(mata_kuliah="Bahasa Indonesia",batas="09.00",sudah_hadir=False)
        result=bridge_snapshot(dict(tasks=[{"id":"bad"}],attendance=[item]))
        self.assertEqual(result,dict(tasks=[],attendance=[item]))
        self.assertIsNone(bridge_snapshot(dict(tasks=[],attendance=[{}]))["attendance"])

    def test_separate_tick(self):
        self.env["ITATS_BRIDGE_SECRET"]="s"*40
        with patch("hybrid_backend.time.time",return_value=3600):
            self.wa(op="pull",ready=True,separateTick=True)
            self.post.assert_not_called()
            self.wa(op="tick")
            self.wa(op="tick")
            self.assertEqual(self.post.call_count,1)

    def test_batch_history(self):
        self.main_cmd("/start")
        rows=[dict(mata_kuliah=str(i),batas="09.00",sudah_hadir=True) for i in range(299)]
        rows.append(dict(mata_kuliah="AI",batas="09.00",sudah_hadir=False))
        snap=dict(tasks=[],attendance=rows)
        for _ in range(2):
            r=self.main_request(op="sync",snapshot=snap,targets=["123"],mode="shared")
            self.assertEqual(r.status_code,200)
        self.assertEqual(self.bot.q("SELECT summary FROM attendance").fetchone()[0],"AI sampai 09.00")

    def test_relay_clock(self):
        self.env["ITATS_BRIDGE_SECRET"]="s"*40
        with patch("hybrid_backend.time.time",return_value=3600):
            for _ in range(2):
                self.wa(op="pull",ready=False)
            self.assertEqual(self.post.call_count,1)
            import os
            with patch.dict(os.environ,TELEGRAM_BOT_TOKEN="mock",TELEGRAM_CHAT_ID="11",ITATS_BRIDGE_SECRET="s"*40):
                import cloud_bot
                signature=self.post.call_args.kwargs["headers"]["X-Reminder-Tick"]
                self.assertTrue(cloud_bot.relay_tick(signature,60))
                self.assertFalse(cloud_bot.relay_tick(signature,61))
                self.assertFalse(cloud_bot.relay_tick("",60))
        with patch("hybrid_backend.time.time",return_value=15*3600):
            self.wa(op="pull",ready=False)
            self.assertEqual(self.post.call_count,1)

    def test_expired_personal_only(self):
        from datetime import datetime
        from task_notice import WIB
        self.main_cmd("/start",mode="personal")
        with self.bot.db:
            self.bot.q("UPDATE users SET wa='55123@lid' WHERE tg='123'")
        data=dict(op="session_expired",tg="123",day=datetime.now(WIB).date().isoformat())
        for _ in range(2):
            self.assertTrue(self.main_request(**data).json["ok"])
        self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE ch='wa'").fetchone()[0],1)
        self.main_request(op="sync",mode="personal",targets=["123"],snapshot=dict(tasks=[],attendance=[]))
        self.assertFalse(self.wa(op="pull",ready=True)["items"])
        with self.bot.db:
            self.bot.q("UPDATE users SET paused=1")
        self.assertFalse(self.main_request(**data).json["ok"])
        self.main_cmd("/start",mode="shared")
        self.assertFalse(self.main_request(**data).json["ok"])

    def test_presensi_extra_retry(self):
        self.main_cmd("/start")
        with self.bot.db:
            self.bot.q("UPDATE users SET wa='55123@lid' WHERE tg='123'")
        row=dict(mata_kuliah="Bahasa Indonesia",batas="09.00",sudah_hadir=False)
        self.main_request(op="sync",mode="shared",targets=["123"],snapshot=dict(tasks=[],attendance=[row]))
        now=time.time()
        for n in range(1,5):
            with patch("hybrid_backend.time.time",return_value=now+n*301):
                item,=self.wa(op="pull",ready=True)["items"]
                self.assertEqual(item["attempt"],n)
                self.wa(op="ack",results=[dict(item,ok=n==4)])

    def test_wa_retry(self):
        self.pair()
        with self.bot.db:
            self.bot.q("INSERT INTO queue(u,event,ch,addr,body) VALUES(1,'demo','wa','55123@lid','demo')")
        item,=self.wa(op="pull",ready=True)["items"]
        self.wa(op="ack",results=[dict(item,ok=False)])
        self.assertFalse(self.wa(op="pull",ready=True)["items"])
        with patch("hybrid_backend.time.time",return_value=time.time()+61):
            again,=self.wa(op="pull",ready=True)["items"]
            self.assertEqual(again["attempt"],2)
            self.wa(op="ack",results=[dict(again,ok=True)])
        self.assertEqual(self.bot.q("select state from queue where event='demo'").fetchone()[0],"sent")

    def test_scheduled_host(self):
        headers={"Authorization":"Bearer "+self.env["CRON_SECRET"]}
        for host,status in [("build.example.org",200),("unknown.example.org",400)]:
            r=self.client.post("/hooks/monitor",base_url="https://"+host,headers=headers)
            self.assertEqual(r.status_code,status)
        self.assertEqual(self.client.get("/",base_url="https://build.example.org").status_code,400)
        self.assertEqual(self.client.post("/hooks/monitor",base_url="https://build.example.org").status_code,403)

    def test_welcome_button_without_sync_then_first_sync(self):
        yes, _ = self.buttons()
        self.assertEqual(self.wa(op="pull",ready=True)["items"], [])
        self.callback(yes)
        self.callback(yes)
        welcome, = self.wa(op="pull",ready=True)["items"]
        self.assertEqual(welcome["addr"],"55555@lid")
        self.assertIn("Selamat datang", welcome["text"])
        self.assertIn("Data tugas belum tersinkron",welcome["text"])
        self.wa(op="ack",results=[dict(welcome,ok=True)])
        self.bot.apply_snapshot(1,dict(tasks=[dict(id="test",name="Tugas Baru",due=time.time()+3600)],
            attendance=[dict(mata_kuliah="PBO",batas="12.00",sudah_hadir=False)]),time.time())
        updates=self.wa(op="pull",ready=True)["items"]
        self.assertTrue(any("Tugas Baru" in x["text"] for x in updates))
        self.assertTrue(any("PBO" in x["text"] for x in updates))

    def test_welcome_only_own_count_and_attendance(self):
        for uid, count, course in [(123,2,"Basis Data"),(234,7,"Kelas Lain")]:
            self.main_cmd("/start",mode="personal",uid=uid)
            self.main_request(op="sync",mode="personal",targets=[str(uid)],
                snapshot=dict(tasks=[],attendance=[dict(mata_kuliah=course,batas="10.00 WIB",sudah_hadir=False)]),
                task_summary=dict(count=count,revision="a"*24))
        code=self.main_cmd("/hubungkanwa",mode="personal").split()[-1]
        self.wa(op="command",addr="55123@lid",text="/taut "+code,id="link")
        confirm=self.post.call_args.kwargs["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[-1]
        self.main_cmd("/konfirmasiwa "+confirm,mode="personal")
        item,=self.wa(op="pull",ready=True)["items"]
        msg=item["text"]
        self.assertIn("2 Tugas Belum Selesai",msg)
        self.assertIn("Judul dan tenggat belum terbaca",msg)
        self.assertLess(msg.index("Basis Data"),msg.index("Status Tugas"))
        self.assertNotIn("Kelas Lain",msg)
        self.assertNotIn("7 Tugas",msg)

    def test_wa_welcome_on_link(self):
        from datetime import datetime
        from task_notice import WIB
        self.main_cmd("/start")
        due = int(datetime(2035, 1, 20, 10, 45, tzinfo=WIB).timestamp())
        self.main_request(op="sync", mode="shared", targets=["123"],
            snapshot=dict(
                tasks=[dict(id="a"*12, due=due, name="Basis Data - Tugas ERD", submitted=False)],
                attendance=[dict(mata_kuliah="Basis Data", batas="10.00 WIB", sudah_hadir=False)],
            ))
        code = self.main_cmd("/hubungkanwa").split()[-1]
        self.wa(op="command", addr="55123@lid", text="/taut "+code, id="welcome1")
        confirm = self.post.call_args.kwargs["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[-1]
        self.assertIn("terhubung", self.main_cmd("/konfirmasiwa "+confirm))
        items = self.wa(op="pull", ready=True)["items"]
        welcome = next(i["text"] for i in items if "berhasil terhubung" in i["text"])
        self.assertIn("Basis Data - Tugas ERD", welcome)
        self.assertIn("Basis Data sampai 10.00 WIB", welcome)

    def test_worker_resumes_pending_telegram_once(self):
        self.pair()
        self.post.reset_mock()
        self.bot.q("INSERT INTO queue(u,event,ch,addr,body) VALUES(1,'probe','tg','123','test')")
        self.bot.db.commit()
        for _ in range(2):
            self.assertEqual(self.wa(op="pull",ready=True)["items"],[])
        self.post.assert_called_once()
        self.assertEqual(self.bot.q("SELECT state FROM queue WHERE event='probe'").fetchone()[0],"sent")

    def test_monitor(self):
        self.pair()
        self.bot.connect(1,{"session_cookie":"dummy"})
        with patch("hybrid_backend.fetch",return_value=[dict(id="one",name="SQL",due=time.time()+5000)]):
            r=self.client.post("/hooks/monitor",headers={"Authorization":"Bearer "+self.env["CRON_SECRET"]})
            self.assertEqual(r.status_code,200)
        self.assertIn("SQL",self.wa(op="pull",ready=True)["items"][0]["text"])
        self.assertIn("SQL",self.post.call_args.kwargs["json"]["text"])

    def test_group_and_replay(self):
        self.assertEqual(self.client.post("/hooks/wa",json=dict(op="command",addr="1@g.us",id="3",text="/cek"),
            headers={"Authorization":"Bearer "+self.env["WA_RELAY_SECRET"]}).status_code,400)
        self.pair()
        self.assertIsNone(self.wa(op="command",addr="55123@lid",id="1",text="STOP")["reply"])
        self.assertEqual(self.bot.q("SELECT wa FROM users").fetchone()[0],"55123@lid")

    def test_pause(self):
        self.pair()
        self.telegram(self.telegram("/broadcastwa info").splitlines()[-1])
        self.telegram("/pause")
        self.assertFalse(self.wa(op="pull",ready=True)["items"])
