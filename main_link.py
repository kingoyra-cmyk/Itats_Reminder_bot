"""Private bridge. Never pass session material or raw Telegram updates."""
import os
import requests
from itats_service import contains_session_input

HOST = "https://itats-reminder-v2.vercel.app"
COMMANDS = {"/hubungkanwa","/putuswa","/wa","/konfirmasiwa","/ikut","/stop","/nilai",
            "/prioritas","/broadcast","/broadcasttg","/broadcastwa","/broadcaststatus",
            "/kirim","/batal","/pause","/resume","/logout","/status","/hubungkan","/start","/cek"}


def bridge(payload):
    key = os.environ.get("ITATS_BRIDGE_SECRET", "")
    if len(key)<32:
        raise ConnectionError("Integrasi belum dikonfigurasi")
    try:
        r=requests.post(HOST+"/hooks/main",headers={"Authorization":"Bearer "+key},
                        json=payload,timeout=15,allow_redirects=False)
        if r.status_code==200:
            return r.json()
    except (requests.RequestException,ValueError):
        pass
    raise ConnectionError("Integrasi tertunda")


def mode(user):
    if user.get("session_cookie"):
        return "personal"
    return "device" if user.get("account_mode")=="personal" else "shared"


def dispatch(update,bot,db):
    msg=update.get("message",{})
    chat=msg.get("chat",{})
    uid=chat.get("id")
    who=msg.get("from",{})
    text=(msg.get("text") or "").strip()
    if not uid or chat.get("type")!="private" or uid!=who.get("id") or not text:
        return
    if contains_session_input(text):
        return bot.handle_curl_message(
            uid,
            who.get("first_name", "Teman"),
            who.get("username", ""),
            text,
            message_id=msg.get("message_id"),
        )
    cmd,_,arg=text.partition(" ")
    personal = text=="/pribadi"
    if personal:
        cmd,arg="/hubungkan",""
    if cmd=="/start" and arg.startswith("wa_"):
        cmd="/konfirmasiwa"
        arg=arg[3:]
    elif text=="/start personal":
        cmd,arg="/hubungkan",""
    elif cmd=="/help":
        from telegram_menu import help_text
        return bot.send_message(uid,help_text(),"HTML")
    if cmd=="/admin" and bot.is_admin(uid):
        bot.handle_admin_panel(uid)
        return bot.send_message(uid,"Dashboard admin: https://itats-reminder.vercel.app/admin", "")
    if cmd not in COMMANDS:
        if cmd in ("/tugas","/presensi"):
            cmd,arg="/cek",""
        else:
            return bot.handle_update(update)
    if cmd.startswith("/broadcast") or cmd in ("/kirim","/batal"):
        if uid!=bot.ADMIN_CHAT_ID:
            return
    if cmd=="/start":
        db.register_subscriber(uid,who.get("first_name","Teman"),who.get("username",""))
    user=db.get_user(uid)
    if cmd=="/hubungkan":
        if user and user.get("session_cookie"):
            return bot.send_message(uid,"✅ Sesi Classroom sudah tersimpan. Ketik /cek untuk memeriksanya.","")
        if user and mode(user)=="shared" and not personal:
            return bot.send_message(uid,
                "🎓 <b>Classroom ITATS</b>\n\nKamu sudah mengikuti kelas utama. Tidak perlu login.\n\n"
                "Beda kelas? Ketuk /pribadi untuk beralih ke akun sendiri. "
                "Pengingat kelas utama akan berhenti, lalu tempel cURL/cookie Classroom kamu di chat.","HTML")
        if not user or mode(user)!="device":
            db.register_subscriber(uid,who.get("first_name","Teman"),who.get("username",""),personal=True)
        return bot.handle_hubungkan(uid)
    if not user:
        return bot.send_message(uid,"Ketik /start untuk mendaftar.")
    if cmd=="/cek" and mode(user)!="device":
        bot.send_message(uid,"🔍 Sedang memeriksa data terbaru di Classroom ITATS...", "")
        return bot.handle_cek(uid,"/cek "+arg)
    if uid==bot.ADMIN_CHAT_ID and cmd=="/logout":
        cmd="/pause"
    if cmd in ("/pause","/logout"):
        db.set_user_status(uid,False)
    if cmd not in ("/wa","/cek","/nilai","/konfirmasiwa","/broadcast","/broadcasttg","/broadcastwa","/kirim","/batal"):
        arg=""
    try:
        result=bridge(dict(op="command",tg=str(uid),mid=update["update_id"],mode=mode(user),
                           name=who.get("first_name","Teman")[:80],text=(cmd+" "+arg).strip()))
    except ConnectionError:
        if cmd=="/start":
            return bot.send_message(uid,"Terdaftar. Gunakan /cek untuk tugas dan presensi. Layanan WhatsApp sementara tidak tersedia.")
        return bot.send_message(uid,"Sinkronisasi belum berhasil. Ulangi perintah sebentar lagi.")
    if cmd=="/logout":
        db.delete_user(uid)
    elif cmd in ("/resume","/start"):
        db.set_user_status(uid,True)
    for payload in result.get("messages",[]):
        payload["chat_id"]=uid
        bot.deliver(payload)
