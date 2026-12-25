"""AI_Reminder | python AI_Reminder.py --demo atau python AI_Reminder.py"""
import getpass
import itertools
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

WIB = timezone(timedelta(hours=7))
TASKS = [
    ("PBO", "Evaluasi Bab 9", 8, [8, 9, 9]),
    ("Basis Data", "Laporan praktikum SQL", 48, [5, 6, 5]),
    ("AI", "Resume materi fuzzy", 144, [2, 2, 2]),
]
LABELS = ["LOW", "MEDIUM", "HIGH"]
INTERVAL = [24, 12, 3]
QUESTIONS = ["Seberapa sulit memahami materi?", "Berapa lama pengerjaannya? (1–3 <1 jam, 4–7 1–3 jam, 8–10 >3 jam)", "Seberapa rumit tahap pengerjaannya?"]
MENU = [["/cek", "/tugas", "/presensi"], ["/kesulitan", "/hitung", "/selesai"], ["/hadir", "/status", "/bantuan"]]
HELP = """AI_Reminder · Data simulasi
/cek — prioritas tugas dan presensi
/tugas atau /prioritas — urutan tugas
/kesulitan 1 — nilai tugas #1 lewat 3 pertanyaan
/hitung 1 — rincian Fuzzy Tsukamoto
/selesai 1 — tandai tugas #1 selesai
/presensi dan /hadir — cek dan tandai presensi dummy
/riwayat — 10 perubahan label terakhir
/pause dan /resume — atur pengingat
/status — status bot
/batal — batalkan penilaian
/reset — buat ulang data dummy pribadi"""

def memberships(x, a, b, c):
    left = max(0, min(1, (b-x)/(b-a)))
    right = max(0, min(1, (x-b)/(c-b)))
    return left, 1-left-right, right

def infer(hours, count, difficulty):
    # Urutan waktu jauh, sedang, dekat agar indeks besar lebih mendesak.
    inputs = (memberships(hours, 12, 72, 168)[::-1],
              memberships(count, 1, 5, 10), memberships(difficulty, 1, 5, 10))
    rules = []
    for r, (i,j,k) in enumerate(itertools.product(range(3), repeat=3), 1):
        alpha = min(inputs[0][i], inputs[1][j], inputs[2][k])
        if alpha <= 0:
            continue
        # Konsekuen linear monoton naik pada [L, L+10].
        lower = 25*i + 10*j + 10*k
        z = lower + 10*alpha
        rules.append((r, alpha, z))
    numerator = sum(a*z for _,a,z in rules)
    denominator = sum(a for _,a,_ in rules)
    score = round(numerator/denominator, 2)
    return score, int(score >= 40)+int(score >= 70), rules

def stamp(t):
    return datetime.fromtimestamp(t, WIB).strftime("%d/%m %H:%M WIB")

def seed(now):
    return dict(tasks=[dict(id=i, name=f"{course} · {title}", due=now+h*3600,
                            values=v.copy(), done=False, last=now, label=None)
                       for i,(course,title,h,v) in enumerate(TASKS, 1)],
                close=now+3600, present=False, stage=0, paused=False,
                history=[], survey=None)

def ranked(s, now):
    active = [t for t in s["tasks"] if not t["done"] and t["due"]>now]
    rows = []
    for t in active:
        h = (t["due"]-now)/3600
        d = sum(t["values"])/3
        score, label, rules = infer(h, len(active), d)
        if label != t["label"]:
            s["history"] = (s["history"]+[f"{stamp(now)} · #{t['id']} {LABELS[label]} ({score:.2f})"])[-10:]
            t["label"] = label
        line = (f"#{t['id']} {LABELS[label]} · {score:.2f}\n{t['name']}\n"
                f"Batas {stamp(t['due'])} · {h:.2f} jam lagi · Kesulitan {d:.2f}/10")
        rows.append((score,t,line,rules))
    return sorted(rows, key=lambda row: (-row[0],row[1]["due"]))

def attendance(s, now):
    status = "Sudah hadir" if s["present"] else "Ditutup" if now>=s["close"] else "Belum hadir · /hadir"
    return f"Presensi simulasi · Metode Numerik\n{status} | Batas {stamp(s['close'])}"

def reminders(s, now):
    rows = ranked(s, now)
    if s["paused"]:
        return []
    messages = []
    for _,t,line,_ in rows:
        if now-t["last"] >= 3600*INTERVAL[t["label"]]:
            messages.append("Pengingat tugas dummy\n"+line)
            t["last"] = now
    left = s["close"]-now
    stage = 2 if left<=600 else 1 if left<=1800 else 0
    if not s["present"] and left>0 and stage>s["stage"]:
        messages.append(attendance(s, now))
        s["stage"] = stage
    return messages

def question(s):
    return QUESTIONS[len(s["survey"][1])]+"\nPilih 1 sampai 10 atau /batal."

def respond(s, message, now):
    args = message.strip().split()
    cmd = args[0].lower().split("@")[0] if args else ""
    if cmd == "/reset":
        s.update(seed(now))
        cmd = "/start"
    rows = ranked(s, now)
    if s["survey"] and not cmd.startswith("/"):
        task_id, values = s["survey"]
        if cmd not in map(str, range(1,11)):
            return question(s)
        values.append(int(cmd))
        if len(values)<3:
            return question(s)
        s["survey"] = None
        for _,t,_,_ in rows:
            if t["id"] == task_id:
                t["values"] = values
                return "Penilaian tersimpan.\n"+respond(s, f"/hitung {task_id}", now)
        return "Tugas sudah tidak aktif."
    s["survey"] = None
    if cmd in ("/start","/cek","/tugas","/prioritas"):
        lines = [f"AI_Reminder · SIMULASI | {len(rows)} tugas aktif"]
        lines.extend(row[2] for row in rows)
        for t in s["tasks"]:
            if t["done"] or t["due"]<=now:
                lines.append(f"#{t['id']} {t['name']} · "+("Selesai" if t["done"] else "Lewat batas"))
        if cmd in ("/start","/cek"):
            lines.append(attendance(s, now))
        if cmd == "/start":
            lines.append("Coba /hitung 1 atau /bantuan. Semua data fiktif.")
        return "\n\n".join(lines)
    if cmd in ("/kesulitan","/hitung","/selesai"):
        if len(args)!=2:
            return "Pilih tugas aktif\n"+"\n".join(f"{cmd} {t['id']} · {t['name']}" for _,t,_,_ in rows) if rows else "Tidak ada tugas aktif."
        for score,t,line,rules in rows:
            if str(t["id"]) != args[1]:
                continue
            if cmd == "/kesulitan":
                s["survey"] = [t["id"], []]
                return question(s)
            if cmd == "/selesai":
                t["done"] = True
                return "Tugas ditandai selesai.\n"+respond(s,"/tugas",now)
            details = [line, f"Jumlah aktif {len(rows)} · Nilai {t['values']}",
                       f"Tsukamoto · {len(rules)} dari 27 aturan aktif"]
            details.extend(f"R{r} α={a:.4f} z={z:.4f}" for r,a,z in rules)
            details.append(f"Σαz / Σα = {sum(a*z for _,a,z in rules):.5f} / {sum(a for _,a,_ in rules):.5f} ≈ {score:0.2f}")
            return "\n".join(details)
        return "Nomor tugas tidak aktif. Cek /tugas."
    if cmd in ("/presensi","/hadir"):
        if cmd == "/hadir" and now<s["close"]:
            s["present"] = True
        return attendance(s, now)
    if cmd == "/riwayat":
        return "\n".join(reversed(s["history"]))
    if cmd in ("/pause","/resume","/status"):
        if cmd != "/status":
            s["paused"] = cmd == "/pause"
        return "AI_Reminder · Simulasi | Pengingat "+("dijeda" if s["paused"] else "aktif")
    if cmd == "/batal":
        return "Penilaian dibatalkan."
    return HELP

def telegram(token):
    def api(method, **params):
        req = Request(f"https://api.telegram.org/bot{token}/{method}",
                      json.dumps(params).encode(), {"Content-Type":"application/json"})
        with urlopen(req, timeout=30) as response:
            return json.load(response)["result"]

    bot = api("getMe")
    print("Terhubung ke @"+bot["username"]+". Tekan Ctrl+C untuk berhenti.")
    db = sqlite3.connect(Path(__file__).with_name(f"dummy_{bot['id']}.sqlite3"))
    db.execute("CREATE TABLE IF NOT EXISTS users(chat INTEGER PRIMARY KEY, data TEXT)")
    def save(chat, state):
        with db:
            db.execute("INSERT OR REPLACE INTO users VALUES (?,?)",(chat,json.dumps(state)))

    def send(chat, msg, state):
        keys = [[str(i) for i in range(n,n+5)] for n in (1,6)]+[["/batal"]] if state["survey"] else MENU
        if msg.startswith("Pilih tugas aktif"):
            keys = [[" ".join(line.split()[:2])] for line in msg.splitlines()[1:]]+[["/batal"]]
        api("sendMessage",chat_id=chat,text=msg,reply_markup=dict(keyboard=keys,resize_keyboard=True))

    offset = None
    while True:
        try:
            updates = api("getUpdates",offset=offset,timeout=10,allowed_updates=["message"])
            for update in updates:
                offset = update["update_id"]+1
                message = update.get("message",{})
                if message.get("chat",{}).get("type")!="private" or "text" not in message:
                    continue
                chat = message["chat"]["id"]
                row = db.execute("SELECT data FROM users WHERE chat=?",(chat,)).fetchone()
                now = time.time()
                state = json.loads(row[0]) if row else seed(now)
                reply = respond(state,message["text"],now)
                save(chat,state)
                send(chat,reply,state)
            for chat,data in db.execute("SELECT chat,data FROM users").fetchall():
                state = json.loads(data)
                if state["paused"]:
                    continue
                try:
                    for msg in reminders(state,time.time()):
                        send(chat,msg,state)
                except HTTPError as e:
                    if e.code != 403:
                        raise
                    state["paused"] = True
                if json.dumps(state)!=data:
                    save(chat,state)
        except HTTPError as e:
            if e.code in (401,404,409):
                raise
            print("Telegram HTTP",e.code)
            time.sleep(5)
        except (URLError, OSError):
            print("Koneksi terputus. Mencoba lagi...")
            time.sleep(5)

def demo():
    now = time.time()
    state = seed(now)
    print(respond(state,"/start",now))
    print("Demo lokal · /maju 30 untuk simulasi 30 menit · /keluar")
    while True:
        msg = input("> ").strip()
        if msg == "/keluar":
            return
        if msg.startswith("/maju "):
            try:
                minutes = int(msg.split()[1])
                if not 0 < minutes <= 10080:
                    raise ValueError
            except (ValueError, IndexError):
                print("Pilih 1–10080 menit.")
                continue
            now += minutes*60
            print(stamp(now), *reminders(state,now), sep="\n")
        else:
            print(respond(state,msg,now))

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if "--demo" in sys.argv:
            demo()
        else:
            token = (os.getenv("TELEGRAM_BOT_TOKEN") or getpass.getpass("Token BotFather (tersembunyi): ")).strip()
            if not token.partition(":")[0].isdigit() or ":" not in token or "/" in token:
                sys.exit("Format token salah. Untuk demo gunakan python AI_Reminder.py --demo")
            telegram(token)
    except (KeyboardInterrupt, EOFError):
        print("Bot berhenti.")
    except HTTPError as error:
        sys.exit(f"Telegram HTTP {error.code}. Periksa token dan pastikan hanya satu proses bot aktif.")
    except (URLError, OSError):
        sys.exit("Gagal terhubung. Periksa internet dan coba lagi.")

