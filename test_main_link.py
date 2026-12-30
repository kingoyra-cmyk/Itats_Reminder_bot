import os,unittest
from unittest.mock import Mock,patch
import main_link

class TaskTable(unittest.TestCase):
    def test_monitor_import_contract(self):
        from itats_service import contains_session_input
        from api.monitor import handler
        self.assertTrue(handler.scheduled)
        self.assertFalse(contains_session_input("/cek 6"))
        for marker in ("Cookie:", "classroomitats_session=", "classroom_itats_session=", "curl "):
            self.assertTrue(contains_session_input(marker))

    def test_due_with_countdown(self):
        from itats_service import parse_task_deadlines, WIB
        from whatsapp import parse_tasks
        from datetime import datetime
        now = datetime(2026, 12, 30, tzinfo=WIB)
        table = '<table id="table_id"><tbody>{}</tbody></table>'
        rows = "".join(
            f"<tr><td>1</td><td>Kewirausahaan</td><td>{title}</td>"
            "<td>Belum Dikumpulkan</td><td>Tidak ada file</td>"
            "<td>2027-01-20 12:46:00</td>"
            f"<td>2027-01-20 10:{minute}:00<span>Sisa 21 Hari</span></td></tr>"
            for title, minute in [("BMC dan Branding",45),("Proposal Bisnis",50)])
        html = table.format(rows)
        expected = [datetime(2027,1,20,10,m,tzinfo=WIB) for m in (45,50)]
        self.assertEqual([d for d,_ in parse_task_deadlines(html,now)],expected)
        self.assertEqual([t["due"] for t in parse_tasks(html)],[d.timestamp() for d in expected])
        self.assertEqual(parse_task_deadlines(table.format(""),now),[])
        self.assertEqual(parse_tasks(table.format("")),[])


    def test_alternate_table_and_task_notice(self):
        from itats_service import pending_deadlines, WIB
        from whatsapp import parse_tasks
        from task_notice import task_notice
        from datetime import datetime
        html = """<table id="list"><tr><th>Judul Tugas</th><th>Mata Kuliah</th>
            <th>Status</th><th>Batas Keterlambatan</th><th>Tenggat</th></tr>
            <tr><td>BMC dan Branding <small>Minggu ke-13</small></td>
            <td>Kewirausahaan <small>Kelas: P1</small></td><td>Belum Dikumpulkan</td>
            <td>2027-01-20 12:46:00</td><td>2027-01-20 10:45:00 Sisa 21 Hari</td></tr></table>"""
        tasks = parse_tasks(html)
        rows = pending_deadlines(tasks, datetime(2026,12,30,tzinfo=WIB))
        expected = "1. BMC dan Branding\n🏫 Kewirausahaan\n⏰ 20 Januari 2027, 10.45 WIB"
        for name in (tasks[0]["name"], rows[0][1]):
            msg = task_notice(2, [(tasks[0]["due"],name)])
            self.assertIn(expected,msg)
            self.assertIn("untuk 1 tugas",msg)
        self.assertEqual(pending_deadlines(parse_tasks(html.replace("Belum Dikumpulkan","Dikumpulkan"))),[])


class Main(unittest.TestCase):
    def setUp(self):
        self.db=Mock()
        self.bot=Mock(ADMIN_CHAT_ID=11)
        self.db.get_user.return_value={"account_mode":"shared","is_active":1}
        self.link=patch("main_link.bridge",return_value={"messages":[{"chat_id":99,"text":"ok"}]}).start()
        self.addCleanup(patch.stopall)

    def send(self,text,sender=12):
        main_link.dispatch(dict(update_id=9,message={"chat":{"type":"private","id":12},
            "from":{"id":sender},"text":text}),self.bot,self.db)

    def test_route(self):
        self.send("/hubungkanwa")
        self.db.register_subscriber.assert_not_called()
        self.bot.deliver.assert_called_once_with({"chat_id":12,"text":"ok"})
        self.send("/start wa_0123456789abcdef")
        self.assertEqual(self.link.call_args.args[0]["text"],"/konfirmasiwa 0123456789abcdef")

    def test_shared_help_does_not_switch_accounts(self):
        self.send("/hubungkan")
        self.db.register_subscriber.assert_not_called()
        self.link.assert_not_called()
        self.assertIn("/pribadi",self.bot.send_message.call_args.args[1])
        self.send("/pribadi")
        self.db.register_subscriber.assert_called_once_with(12,"Teman","",personal=True)

    def test_ignore(self):
        self.send("/start",13)
        self.send("/broadcast berita")
        self.send("/cek 6")
        self.link.assert_not_called()
        self.bot.handle_cek.assert_called_once_with(12,"/cek 6")

    def test_no_credentials(self):
        self.db.get_user.return_value={"session_cookie":"private"}
        self.send("/hubungkan")
        self.link.assert_not_called()
        self.send("/status")
        self.assertNotIn("private",str(self.link.call_args))

    def test_partial_retry(self):
        with patch.dict(os.environ,TELEGRAM_BOT_TOKEN="mock",TELEGRAM_CHAT_ID="11"):
            import cloud_bot as c
            with patch.object(c.bot,"send_message",side_effect=[True,False,True]) as send:
                old={}
                for finished in (False,True):
                    self.assertEqual(c.deliver_alert(old,[11,12],"demo","attendance:demo"),finished)
                self.assertEqual([x.args[0] for x in send.call_args_list],[11,12,12])
                self.assertEqual([x["status"] for x in old["telegram_history"]],["sent","retry","sent"])
            with patch.object(c.bot,"send_message",return_value=False) as send:
                for _ in range(5):
                    c.deliver_alert(old,[12],"demo","attendance:second")
                self.assertEqual(send.call_count,3)
                self.assertEqual(old["telegram_history"][-1]["status"],"failed")

    def test_monitor(self):
        with patch.dict(os.environ,TELEGRAM_BOT_TOKEN="mock",TELEGRAM_CHAT_ID="11",ITATS_BRIDGE_SECRET="mock"):
            import cloud_bot as c
            admin=dict(chat_id=11,is_active=1,session_cookie="private")
            users={11:admin,12:{"is_active":1,"account_mode":"shared"},13:{"is_active":1,"account_mode":"personal"}}
            with patch.object(c.db,"get_user",side_effect=users.get),patch.object(c.bot,"send_message",return_value=True) as send,patch.object(c.service,"check_tasks",return_value=(1,None,None,False)),patch.object(c.service,"task_deadlines",return_value=""),patch.object(c.service,"check_presensi",return_value=([],False)):
                state={}
                for i in range(2):
                    c.check_account(admin,state,"2026-12-25",[12,13])
                self.assertEqual([x.args[0] for x in send.call_args_list],[11,12])
                self.assertNotIn("private",str(self.link.call_args_list))

    def test_attendance_expiry_is_private(self):
        self.link.return_value={"ok":True}
        import cloud_bot as c
        owner=dict(chat_id=11,session_cookie="mock",is_active=1)
        with patch.dict(os.environ,ITATS_BRIDGE_SECRET="mock"),patch.object(c.db,"get_user",return_value=owner),patch.object(c.bot,"send_message",return_value=True) as send,patch.object(c.service,"check_tasks",return_value=(0,None,None,False)),patch.object(c.service,"check_presensi",return_value=(None,True)):
            state={}
            for _ in range(2):
                c.check_account(owner,state,"2026-12-30",[12])
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args[0],11)
            self.link.assert_called_once_with(dict(op="session_expired",tg="11",day="2026-12-30"))

    def test_expiry_retry_without_duplicate_telegram(self):
        import cloud_bot as c
        owner=dict(chat_id=11,session_cookie="mock",is_active=1)
        self.link.side_effect=[ConnectionError(),{"ok":True}]
        with patch.dict(os.environ,ITATS_BRIDGE_SECRET="mock"),patch.object(c.db,"get_user",return_value=owner),patch.object(c.bot,"send_message",return_value=True) as send,patch.object(c.service,"check_tasks",return_value=(None,None,None,True)):
            state={}
            for _ in range(3):
                c.check_account(owner,state,"2026-12-30")
            self.assertEqual(send.call_count,1)
            self.assertEqual(self.link.call_count,2)

    def test_active_first_and_retry(self):
        import cloud_bot as c
        owner=dict(chat_id=11,session_cookie="mock",is_active=1)
        classes=[dict(mata_kuliah="Done",batas="08.00",sudah_hadir=True)]*305
        classes.append(dict(mata_kuliah="Active",batas="10.00",sudah_hadir=False))
        with patch.dict(os.environ,ITATS_BRIDGE_SECRET="mock"),patch.object(c.db,"get_user",return_value=owner),patch.object(c.bot,"send_message",side_effect=[False,False,False,True]) as send,patch.object(c.service,"check_tasks",return_value=(0,None,None,False)),patch.object(c.service,"check_presensi",return_value=(classes,False)) as scan,patch.object(c.time,"time",return_value=1000) as clock:
            state={}
            for t in (1000,1060,1120,1180,1421,1490):
                clock.return_value=t
                c.check_account(owner,state,"2026-12-30")
            self.assertEqual(scan.call_count,6)
            self.assertEqual(send.call_count,4)
            self.assertEqual(self.link.call_args.args[0]["snapshot"]["attendance"][0]["mata_kuliah"],"Active")

    def test_attendance_markup(self):
        from itats_service import parse_attendance_page
        html='<div class="student-activity-column">Berhasil login! Presensi Dibuka<div class="activity-item-card"><h6>Bahasa Indonesia</h6>Belum Presensi Batas: 09:00 WIB</div></div>'
        items,expired=parse_attendance_page(html)
        self.assertFalse(expired)
        self.assertEqual(items[0]["mata_kuliah"],"Bahasa Indonesia")
        self.assertEqual(parse_attendance_page("Terjadi gangguan"),(None,False))
        self.assertEqual(parse_attendance_page('<form action="/login"></form>'),(None,True))

    def test_help_preserves_pause(self):
        self.send("/help")
        self.link.assert_not_called()
        self.db.set_user_status.assert_not_called()
        self.assertIn("/fuzzy 5 6", self.bot.send_message.call_args.args[1])

    def test_private_commands(self):
        import telegram_menu as menu
        api=Mock(side_effect=[{"id":8461969566},[],True,menu.COMMANDS])
        menu.install(api)
        self.assertEqual(api.call_args_list[2].args,("setMyCommands",))
        self.assertEqual(api.call_args_list[2].kwargs["scope"]["type"],"all_private_chats")
        keys=[c["command"] for c in menu.COMMANDS]
        self.assertEqual(keys[:2],["cek","status"])
        self.assertEqual(len(keys),len(set(keys)))
        self.assertNotIn("admin",keys)
