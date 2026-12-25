"""Private-chat command menu for the production Telegram bot."""
import json
import os
from urllib.request import Request, urlopen

GROUPS = (
    ("📚 Kuliah", (
        ("cek", "Cek tugas dan presensi hari ini"),
        ("status", "Lihat koneksi dan status pengingat"),
        ("prioritas", "Urutkan tugas berdasarkan urgensi"),
        ("nilai", "Atur kesulitan, durasi, dan progres tugas"),
        ("fuzzy", "Simulasikan urgensi tugas"),
    )),
    ("🔔 Notifikasi", (
        ("pause", "Jeda pengingat"),
        ("resume", "Aktifkan kembali pengingat"),
        ("ikut", "Terima pengumuman admin"),
        ("stop", "Berhenti menerima pengumuman"),
    )),
    ("🔗 Akun", (
        ("hubungkanwa", "Tautkan WhatsApp"),
        ("putuswa", "Putuskan tautan WhatsApp"),
        ("hubungkan", "Gunakan Classroom pribadi"),
        ("logout", "Berhenti menggunakan pengingat"),
    )),
)
COMMANDS = [{"command":key,"description":desc} for _,items in GROUPS for key,desc in items]
COMMANDS.extend([{"command":"help","description":"Lihat panduan dan contoh"},
                 {"command":"start","description":"Buka halaman awal dan aktifkan pengingat"}])
SCOPE={"type":"all_private_chats"}


def help_text():
    sections=["<b>Panduan ITATS Reminder</b>"]
    for title,items in GROUPS:
        sections.append("<b>"+title+"</b>\\n"+"\\n".join(f"/{key}  ·  {desc}" for key,desc in items))
    sections.append("<b>Contoh</b>\\n/cek 6  ·  Sisa waktu 6 jam\\n/fuzzy 5 6  ·  5 tugas, sisa 6 jam\\n/nilai ID 7 3 50  ·  Kesulitan 7/10, 3 jam, progres 50%\\nAmbil ID tugas dari /prioritas.")
    return "\\n\\n".join(sections)


def telegram(method,**payload):
    url="https://api.telegram.org/bot"+os.environ["TELEGRAM_BOT_TOKEN"].strip()+"/"+method
    req=Request(url,data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=10) as r:
        result=json.load(r)
    if not result.get("ok"):
        raise RuntimeError("Telegram rejected "+method)
    return result["result"]


def install(call=telegram):
    if call("getMe")["id"]!=8461969566:
        raise RuntimeError("Wrong bot")
    if call("getMyCommands",scope=SCOPE)!=COMMANDS:
        call("setMyCommands",scope=SCOPE,commands=COMMANDS)
    if call("getMyCommands",scope=SCOPE)!=COMMANDS:
        raise RuntimeError("Menu not verified")
    print("Verified private Telegram commands:",len(COMMANDS))


if __name__=="__main__" and os.getenv("VERCEL_ENV")=="production":
    try:
        install()
    except Exception as exc:
        raise SystemExit("Menu installation failed: "+type(exc).__name__) from None
