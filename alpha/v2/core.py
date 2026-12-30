"""Satu proses penulis SQLite. Semua identitas berasal dari transport terautentikasi."""

import json
import secrets
import sqlite3
import time
from datetime import datetime
from cryptography.fernet import Fernet
from AI_Reminder import WIB, stamp
from .priority import sugeno, label


class Expired(Exception):
    pass


class Bot:
    def __init__(self, path, key, admin=None):
        self.db = sqlite3.connect(path) if isinstance(path, (str, bytes)) or hasattr(path, "__fspath__") else path
        self.q = self.db.execute
        self.box = Fernet(key)
        self.admin = admin
        if not isinstance(self.db, sqlite3.Connection):
            return
        self.db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY,tg TEXT UNIQUE,wa TEXT UNIQUE,consent INTEGER DEFAULT 1,
          paused INTEGER DEFAULT 0,session BLOB,next REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS links(code TEXT PRIMARY KEY,u INTEGER UNIQUE,until REAL,wa TEXT);
        CREATE TABLE IF NOT EXISTS tasks(u INTEGER,k TEXT,name TEXT,due INTEGER,done INTEGER,
          difficulty INTEGER,estimate REAL,progress INTEGER,revision INTEGER,noticed REAL,PRIMARY KEY(u,k));
        CREATE TABLE IF NOT EXISTS queue(id INTEGER PRIMARY KEY,u INTEGER,event TEXT,ch TEXT,
          addr TEXT,body TEXT,tries INTEGER DEFAULT 0,at REAL DEFAULT 0,state TEXT DEFAULT 'ready',
          task TEXT, UNIQUE(u,event,ch));
        CREATE TABLE IF NOT EXISTS drafts(code TEXT PRIMARY KEY,body TEXT,channel TEXT,until REAL,targets TEXT);
        CREATE TABLE IF NOT EXISTS attendance(u INTEGER PRIMARY KEY,day TEXT,summary TEXT);
        CREATE TABLE IF NOT EXISTS admin_config(name TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS seen(k TEXT PRIMARY KEY);
        """)

    def weights(self):
        row = self.q("SELECT value FROM admin_config WHERE name='weights'").fetchone()
        return json.loads(row[0]) if row else [50,20,10,20]

    def connect(self, u, secret):
        # Dipanggil hanya setelah modul kampus memvalidasi kepemilikan sesi.
        with self.db:
            data = self.box.encrypt(json.dumps([u, secret]).encode())
            if not self.q(
                "UPDATE users SET session=?,next=0 WHERE id=?", (data, u)
            ).rowcount:
                raise ValueError("Pengguna tidak ditemukan")

    def recipients(self, u=None, channel="both"):
        return [
            (uid, c, a)
            for uid, t, w in self.q(
                "SELECT id,tg,wa FROM users WHERE paused=0 AND (id=? OR (CAST(? AS INTEGER) IS NULL AND consent=1))",
                (u, u),
            )
            for c, a in [("tg", t), ("wa", w)]
            if a and channel in ("both", c)
        ]

    def enqueue(self, u, event, text, task=None, targets=None):
        for uid, ch, addr in self.recipients(u) if targets is None else targets:
            self.q(
                "INSERT INTO queue(u,event,ch,addr,body,task) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (uid, event, ch, addr, text, task),
            )

    def cancel(self, u, k):
        self.q(
            "UPDATE queue SET state='cancel' WHERE u=? AND task=? AND state='ready'",
            (u, k),
        )

    def sync(self, u, items, now, *, notify=True):
        with self.db:
            existing = {k:(due,done,rev,name) for k,due,done,rev,name in self.q(
                "SELECT k,due,done,revision,name FROM tasks WHERE u=?", (u,)
            ).fetchall()}
            for item in items:
                k = str(item["id"])
                if not k or len(k) > 150 or any(i.isspace() for i in k):
                    raise ValueError("ID tugas tidak valid")
                due = int(item["due"])
                name = str(item["name"])[:220]
                old = existing.get(k)
                done = int(bool(item.get("submitted", False)))
                if old and (old[0], old[1], old[3]) == (due, done, name):
                    continue
                changed = old and (due != old[0] or done != old[1])
                rev = old[2] + int(bool(changed)) if old else 1
                self.q(
                    """INSERT INTO tasks VALUES(?,?,?,?,?,5,4,0,?,?)
                   ON CONFLICT(u,k) DO UPDATE SET name=excluded.name,due=excluded.due,
                   done=excluded.done,noticed=CASE WHEN tasks.revision<>excluded.revision THEN excluded.noticed ELSE tasks.noticed END,revision=excluded.revision""",
                    (u, k, name, due, done, rev, now),
                )
                existing[k] = (due,done,rev,name)
                if changed or done:
                    self.cancel(u, k)
                if notify and not done and due > now and (not old or changed):
                    kind = "Tugas baru" if not old else "Pembaruan tugas"
                    self.enqueue(
                        u,
                        json.dumps([k, rev, "new"]),
                        f"{kind} · {name}\nBatas {stamp(due)} · ID {k}",
                        k,
                    )

    def apply_snapshot(self, u, result, now):
        if result.get("refresh"):
            self.connect(u, result["refresh"])
        local_feed = type(self) is Bot and self.q(
            "SELECT 1 FROM users JOIN admin_config ON name='main:' || tg WHERE id=? AND value='device'", (u,)
        ).fetchone()
        self.sync(u, result["tasks"], now, notify=not local_feed)
        if local_feed:
            from smart_reminder import schedule
            with self.db:
                who = self.q("SELECT value FROM admin_config WHERE name=?", ("greet:"+str(u),)).fetchone()
                schedule(self, u, result, now, who[0] if who else "", len(result["tasks"]))
        day = datetime.fromtimestamp(now, WIB).date().isoformat()
        classes = result.get("attendance")
        if classes is None:
            return
        with self.db:
            pending = []
            completed = []
            for item in classes:
                label = f"{item['mata_kuliah']} sampai {item['batas']}"
                event = json.dumps(["attendance", day, label])
                if item["sudah_hadir"]:
                    completed.append(event)
                else:
                    pending.append(label)
                    if not local_feed:
                        self.enqueue(u, event, "Presensi dibuka untuk " + label)
            for start in range(0,len(completed),300):
                group = completed[start:start+300]
                markers = ",".join("?" for _ in group)
                self.q(f"UPDATE queue SET state='cancel' WHERE u=? AND state='ready' AND event IN ({markers})", (u,*group))
            summary = "\n".join(pending) or "Tidak ada presensi tertunda."
            self.q("INSERT INTO attendance VALUES(?,?,?) ON CONFLICT(u) DO UPDATE SET day=excluded.day,summary=excluded.summary", (u,day,summary))

    def poll(self, fetch, now, batch=10):
        rows = self.q(
            "SELECT id,session FROM users WHERE session IS NOT NULL AND next<=? AND paused=0 ORDER BY next,id LIMIT ?",
            (now, batch),
        ).fetchall()
        for u, token in rows:
            delay = 300
            try:
                owner, secret = json.loads(self.box.decrypt(token))
                if owner != u:
                    raise ValueError()
                result = fetch(u, secret)
                if not self.q("SELECT 1 FROM users WHERE id=? AND session=? AND paused=0",(u,token)).fetchone():
                    continue
                if isinstance(result, dict):
                    self.apply_snapshot(u, result, now)
                else:
                    self.sync(u, result, now)
                hour = datetime.fromtimestamp(now, WIB).hour
                delay = 1800 if hour < 6 else 600 if hour >= 21 else 60
                if self.q(
                    "SELECT 1 FROM tasks WHERE u=? AND done=0 AND due BETWEEN ? AND ?",
                    (u, now, now + 21600),
                ).fetchone():
                    delay = min(delay, 300)
            except Expired:
                with self.db:
                    self.q("UPDATE users SET session=NULL WHERE id=?", (u,))
                    self.enqueue(
                        u,
                        secrets.token_hex(12),
                        "Sesi Classroom berakhir. Hubungkan ulang melalui layanan kampus.",
                    )
            except Exception as err:
                print("Sinkronisasi tertunda", u, type(err).__name__)
            with self.db:
                self.q("UPDATE users SET next=? WHERE id=?", (now + delay, u))

    def reminders(self, now):
        weights = self.weights()
        with self.db:
            for u, k, name, due, d, e, p, rev in self.q(
                """SELECT u,k,name,due,difficulty,estimate,progress,revision
                 FROM tasks JOIN users ON users.id=u WHERE done=0 AND paused=0 AND due>? AND noticed<=?
                AND (k LIKE 'manual-%' OR NOT EXISTS
                    (SELECT 1 FROM admin_config WHERE name='smart:' || users.id))""",
                (now, now - 1800),
            ):
                h = (due - now) / 3600
                score = sugeno(h, d, e, p, weights)
                stages = (
                    [1, 24]
                    + ([3, 6] if score >= 60 else [])
                    + ([72] if score >= 80 else [])
                )
                stage = min((x for x in stages if h <= x), default=None)
                if stage:
                    self.enqueue(
                        u,
                        json.dumps([k, rev, stage]),
                        f"Pengingat · {name}\nBatas {stamp(due)} · Prioritas {score}/100 ({label(score)})",
                        k,
                    )
            self.q(
                "UPDATE queue SET state='cancel' WHERE state='ready' AND EXISTS (SELECT 1 FROM tasks WHERE tasks.u=queue.u AND tasks.k=queue.task AND due<=?)",
                (now,),
            )

    def drain(self, send, now, limit=20, wa_ready=True):
        rows = self.q(
            "SELECT id,u,event,ch,addr,body,tries FROM queue WHERE state='ready' AND at<=? AND (ch='tg' OR ?=1) ORDER BY id LIMIT ?",
            (now, int(wa_ready), limit),
        ).fetchall()
        for i, u, event, ch, addr, body, tries in rows:
            state = "cancel"
            if (u, ch, addr) in self.recipients(None if event.startswith("bc:") else u):
                try:
                    send(ch, addr, body)
                    state = "sent"
                except Exception:
                    state = "failed" if tries >= 2 else "ready"
            with self.db:
                self.q(
                    "UPDATE queue SET state=?,tries=tries+1,at=? WHERE id=?",
                    (state, now + 30 * 2**tries, i),
                )

    def wa_welcome(self, u, now):
        day = datetime.fromtimestamp(now, WIB).date().isoformat()
        row = self.q("SELECT summary FROM attendance WHERE u=? AND day=?", (u, day)).fetchone()
        attendance = (row[0] or "").strip() if row else ""
        if not attendance:
            attendance = "Data presensi hari ini belum tersinkron."
        elif attendance != "Tidak ada presensi tertunda.":
            attendance = "Belum presensi:\n" + "\n".join(
                "• " + line for line in attendance.splitlines() if line.strip()
            )
        cached = self.q("SELECT value FROM admin_config WHERE name=?", ("task-count:" + str(u),)).fetchone()
        count = int(cached[0]) if cached and str(cached[0]).isdigit() else 0
        pending = self.q(
            "SELECT name,due FROM tasks WHERE u=? AND done=0 AND due>? ORDER BY due,k LIMIT 15",
            (u, now),
        ).fetchall()
        total = self.q("SELECT count(*) FROM tasks WHERE u=? AND done=0 AND due>?", (u, now)).fetchone()[0]
        count = max(count, total)
        lines = []
        if count:
            lines.append(f"📖 {count} Tugas Belum Selesai")
            for i, (name, due) in enumerate(pending, 1):
                entry = f"{i}. {name}\n   ⏰ {stamp(due)}"
                if len("\n".join(lines)) + len(entry) > 1800:
                    break
                lines.append(entry)
            if len(lines) - 1 < count:
                if total < count:
                    lines.append("Sebagian detail belum terbaca." if total else "Judul dan tenggat belum terbaca.")
                lines.append("Lihat daftar tugas 👇\nhttps://classroom.itats.ac.id/mahasiswa/list-tugas")
        else:
            lines.append("Belum ada tugas aktif di data tersinkron." if row else "Data tugas belum tersinkron.")
        tasks_text = "\n".join(lines)
        return (
            "🎉 *Selamat datang di ITATS Reminder!*\n"
            "✅ WhatsApp berhasil terhubung ke akunmu.\n\n"
            f"📝 *Presensi Hari Ini*\n{attendance[:1200]}\n\n"
            f"📚 *Status Tugas*\n{tasks_text}\n\n"
            "🔔 Pengingat akan masuk otomatis saat data baru tersinkron.\n"
            "Ketik /cek untuk melihat tugas dan presensi terbaru."
        )

    def command(self, ch, addr, text, now=None):
        now = time.time() if now is None else now
        if ch not in ("tg", "wa") or not addr:
            return "Identitas tidak valid."
        cmd, _, arg = text.strip().partition(" ")
        arg = arg.strip()
        if cmd == "/wa" and arg == "putus":
            cmd = "/putuswa"
        elif cmd == "/wa":
            cmd = "/hubungkanwa" if not arg else "/status"
        elif cmd.upper() == "STOP":
            cmd = "/putuswa"
        with self.db:
            self.q("DELETE FROM links WHERE until<=?", (now,))
            self.q("DELETE FROM drafts WHERE until<=?", (now,))
            row = self.q(f"SELECT id FROM users WHERE {ch}=?", (addr,)).fetchone()
            if not row and ch == "wa":
                confirm = secrets.token_hex(8)
                if (
                    cmd == "/taut"
                    and self.q(
                        "UPDATE links SET wa=?,code=? WHERE code=? AND wa IS NULL",
                        (addr, confirm, arg),
                    ).rowcount
                ):
                    return (
                        "Konfirmasi nomor ini di Telegram dengan /konfirmasiwa "
                        + confirm
                    )
                return "Buka /hubungkanwa di Telegram lalu kirim /taut KODE di sini."
            if not row:
                self.q("INSERT INTO users(tg) VALUES(?)", (addr,))
            u = self.q(f"SELECT id FROM users WHERE {ch}=?", (addr,)).fetchone()[0]
            if cmd == "/hubungkanwa" and ch == "tg":
                if self.q("SELECT wa FROM users WHERE id=?", (u,)).fetchone()[0]:
                    return "Gunakan /putuswa terlebih dahulu."
                code = secrets.token_hex(8)
                self.q(
                    "INSERT INTO links VALUES(?,?,?,NULL) ON CONFLICT(u) DO UPDATE SET code=excluded.code,until=excluded.until,wa=NULL",
                    (code, u, now + 300),
                )
                return (
                    "Untuk menerima pengingat WA, kirim ke bot WA dalam 5 menit\n/taut "
                    + code
                )
            if cmd == "/konfirmasiwa" and ch == "tg":
                link = self.q(
                    "SELECT wa FROM links WHERE u=? AND code=?", (u, arg)
                ).fetchone()
                if (
                    not link
                    or not link[0]
                    or self.q("SELECT id FROM users WHERE wa=?", (link[0],)).fetchone()
                ):
                    return "Tautan tidak berlaku."
                self.q("UPDATE users SET wa=? WHERE id=?", (link[0], u))
                self.q("DELETE FROM links WHERE u=? OR wa=?", (u, link[0]))
                self.enqueue(
                    u,
                    "wa_welcome:" + secrets.token_hex(6),
                    self.wa_welcome(u, now),
                    targets=[(u, "wa", link[0])],
                )
                return "WhatsApp terhubung."
            if cmd == "/putuswa":
                self.q("DELETE FROM links WHERE u=?", (u,))
                self.q("UPDATE users SET wa=NULL WHERE id=?", (u,))
                self.q(
                    "UPDATE queue SET state='cancel' WHERE u=? AND ch='wa' AND state='ready'",
                    (u,),
                )
                return "WhatsApp diputus."
            if cmd == "/logout":
                self.q(
                    "UPDATE users SET session=NULL,paused=1,consent=0,wa=NULL WHERE id=?",
                    (u,),
                )
                for table in ("tasks", "links", "queue", "attendance"):
                    self.q(f"DELETE FROM {table} WHERE u=?", (u,))
                return "Sesi dan tugas pribadi dihapus. Pengingat dijeda."
            if cmd in ("/pause", "/resume", "/ikut", "/stop"):
                col = "paused" if cmd in ("/pause", "/resume") else "consent"
                self.q(
                    f"UPDATE users SET {col}=? WHERE id=?",
                    (int(cmd in ("/pause", "/ikut")), u),
                )
                if cmd in ("/pause", "/stop"):
                    self.q(
                        "UPDATE queue SET state='cancel' WHERE u=? AND state='ready' AND (?=1 OR event LIKE 'bc:%')",
                        (u, int(cmd == "/pause")),
                    )
                return "Preferensi disimpan."
            if cmd == "/status":
                s, w, p, b = self.q(
                    "SELECT session IS NOT NULL,wa IS NOT NULL,paused,consent FROM users WHERE id=?",
                    (u,),
                ).fetchone()
                return f"Sesi tersimpan {bool(s)} · WA {bool(w)} · Jeda {bool(p)} · Broadcast {bool(b)}"
            if cmd == "/nilai":
                try:
                    k, d, e, p = arg.split()
                    d, e, p = int(d), float(e), int(p)
                    if (
                        1 <= d <= 10
                        and 0 < e <= 1000
                        and 0 <= p <= 100
                        and self.q(
                            "UPDATE tasks SET difficulty=?,estimate=?,progress=? WHERE u=? AND k=?",
                            (d, e, p, u, k),
                        ).rowcount
                    ):
                        return "Nilai diperbarui."
                except ValueError:
                    pass
                return "/nilai ID kesulitan(1–10) jam progres(0–100)"
            if cmd in ("/cek", "/presensi", "/tugas", "/prioritas"):
                day = datetime.fromtimestamp(now, WIB).date().isoformat()
                row = self.q("SELECT summary FROM attendance WHERE u=? AND day=?", (u,day)).fetchone()
                attendance = row[0] if row else "Presensi belum tersinkron hari ini."
                if cmd == "/presensi":
                    return attendance[:3900]
                weights = self.weights()
                tasks = sorted(
                    [
                        (
                            sugeno((due - now) / 3600, d, e, p, weights),
                            f"{k} · {name} · {stamp(due)}",
                        )
                        for k, name, due, d, e, p in self.q(
                            "SELECT k,name,due,difficulty,estimate,progress FROM tasks WHERE u=? AND done=0 AND due>?",
                            (u, now),
                        )
                    ],
                    reverse=True,
                )
                summary = (
                    "\n".join(f"{s}/100 ({label(s)}) · {t}" for s, t in tasks)[:3900]
                    or "Belum ada tugas aktif."
                )
                return (summary[:2900] + "\n\n" + attendance[:1000]) if cmd == "/cek" else summary
            if ch == "tg" and addr == self.admin:
                if (
                    cmd in ("/broadcast", "/broadcastwa", "/broadcasttg")
                    and 0 < len(arg) <= 3000
                ):
                    channel = cmd[10:] or "both"
                    targets = self.recipients(None, channel)
                    code = secrets.token_hex(5)
                    self.q(
                        "INSERT INTO drafts VALUES(?,?,?,?,?)",
                        (code, arg, channel, now + 300, json.dumps(targets)),
                    )
                    count = sum(c == "wa" for _, c, _ in targets)
                    return f"Pratinjau · Telegram {len(targets)-count} · WA {count}\n{arg}\n/batal {code}\n/kirim {code}"
                if cmd in ("/kirim", "/batal"):
                    draft = self.q(
                        "SELECT body,targets FROM drafts WHERE code=?", (arg,)
                    ).fetchone()
                    if not draft:
                        return "Draf tidak berlaku."
                    self.q("DELETE FROM drafts WHERE code=?", (arg,))
                    if cmd == "/batal":
                        return "Dibatalkan."
                    current = set(self.recipients())
                    targets = [
                        tuple(t) for t in json.loads(draft[1]) if tuple(t) in current
                    ]
                    self.enqueue(
                        None,
                        "bc:" + arg,
                        "Pengumuman ITATS Reminder\n" + draft[0],
                        targets=targets,
                    )
                    return f"{len(targets)} pengiriman masuk antrean. /broadcaststatus {arg}"
                if cmd == "/broadcaststatus":
                    return str(
                        self.q(
                            "SELECT ch,state,count(*) FROM queue WHERE event=? GROUP BY ch,state",
                            ("bc:" + arg,),
                        ).fetchall()
                    )
            return "ITATS Reminder · /cek /presensi /tugas /nilai /status /hubungkanwa /putuswa /pause /resume /logout\nPengumuman otomatis untuk akun baru · /stop untuk berhenti · /ikut untuk kembali. Jangan kirim cookie di chat."
