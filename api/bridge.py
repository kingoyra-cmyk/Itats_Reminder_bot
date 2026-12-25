import hmac, os, json, re
from http.server import BaseHTTPRequestHandler
import requests
import bot_multi as bot
import database
from main_link import bridge

class handler(BaseHTTPRequestHandler):
    def respond(self,ok,**details):
        self.send_response(200 if ok else 503)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(json.dumps({"ok":ok,**details}).encode())

    def do_GET(self):
        # Read-only deployment readiness. Never return Telegram credentials or chat data.
        checks={}
        try:
            def get(name):
                return requests.get(bot.TELEGRAM_API_URL+"/"+name,timeout=5).json()["result"]
            me=get("getMe")
            from telegram_menu import telegram, COMMANDS, SCOPE
            checks["menu"]=telegram("getMyCommands",scope=SCOPE)==COMMANDS
            checks["username"]=me["username"]
            checks["bot"]=me["id"]==8461969566
            checks["webhook"]=get("getWebhookInfo")["url"]=="https://itats-reminder.vercel.app/api/telegram"
            database.init_db()
            checks["database"]=database.get_admin_user() is not None
            checks["bridge"]=bridge({"op":"health","id":str(me["id"])})["ok"]
        except Exception:
            checks["ready"]=False
        self.respond(all(checks.values()),**checks)

    def do_POST(self):
        key=os.getenv("ITATS_BRIDGE_SECRET","")
        if len(key)<32 or not hmac.compare_digest(self.headers.get("Authorization","").encode(),("Bearer "+key).encode()):
            return self.send_error(403)
        size=int(self.headers.get("Content-Length",0))
        if not 0<size<32768:
            return self.send_error(400)
        p=json.loads(self.rfile.read(size))
        uid=str(p.get("chat_id",""))
        if not re.fullmatch("[1-9][0-9]{0,17}",uid) or not isinstance(p.get("text"),str):
            return self.send_error(400)
        user=database.get_user(int(uid))
        if not user:
            return self.send_error(403)
        if "reply_markup" in p:
            code=p["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            if not re.fullmatch("wa:yes:[0-9a-f]{16}",code):
                return self.send_error(400)
            me=requests.get(bot.TELEGRAM_API_URL+"/getMe",timeout=5).json()["result"]
            p["reply_markup"]={"inline_keyboard":[[{"text":"Konfirmasi WhatsApp","url":
                "https://t.me/"+me["username"]+"?start=wa_"+code[7:]}]]}
            p["text"]+="\\nTekan Mulai jika diminta. Abaikan untuk membatalkan."
        elif not user["is_active"]:
            return self.send_error(403)
        self.respond(bot.deliver(p))
