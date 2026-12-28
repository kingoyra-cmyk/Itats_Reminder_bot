import os,unittest
from unittest.mock import Mock,patch
import main_link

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
