"""Schedule reminders from fresh, recipient-scoped snapshots. All local times are WIB."""
import hashlib
from alpha.v2.priority import label as deadline_label
import json
import math
import re
from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))
DEFAULTS = dict(enabled=True, first=60, repeat=120, tasks=24, quiet=True, start="22:00", end="06:00")
STAGES = {"a": (10, 30, 60), "t": (60, 180, 360, 1440, 4320)}
HOME = "https://classroom.itats.ac.id/mahasiswa/"


def valid(settings):
    return (isinstance(settings, dict) and settings.keys() == DEFAULTS.keys()
            and all(type(settings[k]) is bool for k in ("enabled", "quiet"))
            and all(type(settings[k]) is int and low <= settings[k] <= high
                    for k, low, high in (("first", 5, 1440), ("repeat", 5, 1440), ("tasks", 1, 168)))
            and all(isinstance(settings[k], str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", settings[k])
                    for k in ("start", "end"))
            and (not settings["quiet"] or settings["start"] != settings["end"]))


def settings(q):
    row = q("SELECT value FROM admin_config WHERE name='smart-settings'").fetchone()
    return json.loads(row[0]) if row else DEFAULTS.copy()


def quiet(cfg, now):
    clock = datetime.fromtimestamp(now, WIB).strftime("%H:%M")
    a, b = cfg["start"], cfg["end"]
    return cfg["quiet"] and (a <= clock < b if a < b else clock >= a or clock < b)


def due_time(value):
    try:
        return int(datetime.strptime(value, "%d-%m-%Y, %H:%M WIB").replace(tzinfo=WIB).timestamp())
    except (ValueError, TypeError):
        return None


def short(value):
    return hashlib.sha256(value.encode()).hexdigest()[:20]


def message(kind, name, title, due, now, reason, count=False):
    who = " ".join((name or "").split())[:50] or "Sobat ITATS"
    if kind == "a":
        head = "🔔 PENGINGAT PRESENSI"
        detail = "📖 " + title + "\nKamu belum melakukan presensi."
        link = HOME + "home"
    else:
        head = "📚 PENGINGAT TUGAS"
        course, sep, task = title.partition(" - ")
        detail = ("📌 " + task + "\n🏫 " + course) if sep else "📌 " + title
        if count:
            detail += "\nJudul dan tenggat belum terbaca. Cek List Tugas."
        link = HOME + "list-tugas"
    if reason == "changed":
        head += " • Batas berubah"
    elif reason == "new":
        head = "🔔 PRESENSI DIBUKA" if kind == "a" else "📚 STATUS TUGAS"
    lines = [head, "", f"Halo, {who}! 👋", "", detail]
    if due:
        minutes = max(1, math.ceil((due - now) / 60))
        hours, rest = divmod(minutes, 60)
        days, hours = divmod(hours, 24)
        left = " ".join(f"{n} {unit}" for n, unit in [(days,"hari"),(hours,"jam"),(rest,"menit")] if n)
        lines += ["⏰ Batas " + datetime.fromtimestamp(due, WIB).strftime("%d-%m-%Y, %H.%M WIB"), "⏳ Sisa " + left]
        if kind == "t":
            lines.append("Prioritas " + deadline_label((due-now)/3600))
        elif minutes <= 60:
            lines.append("Segera isi presensi!")
    return "\n".join(lines + ["", "🔗 " + link])


def schedule(bot, uid, snap, now, name="", count=None, known=(), known_count=0, *, combined_wa=False):
    """Only a confirmed snapshot may start, reschedule or close an event."""
    q = bot.q
    cfg = settings(q)
    key = "smart:" + str(uid)
    saved = q("SELECT value FROM admin_config WHERE name=?", (key,)).fetchone()
    old = json.loads(saved[0]) if saved else {}
    active = dict(old)
    known = {x.rsplit(" sampai ",1)[0] for x in known}
    targets = bot.recipients(uid)
    if not targets:
        return
    def evaluate(kind, entries):
        # Consume only when this account has a fresh snapshot of this kind.
        request_key=f"manual:{kind}:{uid}"
        row=q("SELECT value FROM admin_config WHERE name=?",(request_key,)).fetchone()
        manual=False
        if row and int(row[0])>0:
            stamp=int(row[0])
            claimed=q("UPDATE admin_config SET value=? WHERE name=? AND value=?",
                      (str(-stamp),request_key,str(stamp))).rowcount
            manual=bool(claimed and 0<=now-stamp<900 and not quiet(cfg,now))
        prefix = "sr:" + kind + ":"
        updated = {}
        for ident, title, due, task_id in entries:
            if due and due <= now:
                continue
            tag = prefix + short(ident)
            prev = old.get(tag)
            changed = prev is not None and prev["due"] != due
            if not prev or changed:
                rec = dict(due=due, last=None, stage=None, n=0, reason="changed" if changed else "new",
                           ref=tag + ":" + str(int(now * 1000)))
            else:
                rec = prev.copy()
            updated[tag] = rec
            left = (due-now)/60 if due else None
            stage = next((m for m in STAGES[kind] if left is not None and left <= m), None)
            if ident == "count" and prev and count < old.get("count", 0):
                rec.pop("event", None)
            if ident == "count" and prev and count > old.get("count", 0):
                rec.update(last=None, reason="new", n=0, ref=tag + ":" + str(int(now*1000)))
            if not manual and stage is None and not saved and ((kind=="a" and ident in known) or
                              (kind=="t" and known_count and known_count==count)):
                rec.update(last=now, stage=stage, n=1)
                continue
            fresh = rec["last"] is None
            if manual and rec.get("event") and q(
                "SELECT 1 FROM queue WHERE u=? AND event=? AND state='ready'",(uid,rec["event"])
            ).fetchone():
                continue
            if not fresh and not manual:
                if not cfg["enabled"]:
                    continue
                interval = cfg["tasks"]*60 if kind == "t" else cfg["first"] if rec["n"] == 1 else cfg["repeat"]
                if stage is not None:
                    if stage == rec["stage"] and (kind == "a" or now - rec["last"] < interval*60):
                        continue
                elif now - rec["last"] < interval*60:
                    continue
            if quiet(cfg, now) and (left is None or left > 60):
                continue
            text = message(kind, name, title, due, now, rec["reason"] if fresh else "repeat", ident=="count")
            rec.update(last=now, stage=stage, n=rec["n"]+1, manual=manual)
            rec["event"] = rec["ref"] + ":" + str(rec["n"])
            for u, channel, addr in targets:
                if combined_wa and channel == "wa":
                    continue
                q("INSERT INTO queue(u,event,ch,addr,body,task) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                  (u, rec["event"], channel, addr, text, task_id))
        for tag, prior in old.items():
            if tag.startswith(prefix):
                active.pop(tag, None)
                if prior.get("event") and prior["event"] != updated.get(tag, {}).get("event"):
                    q("UPDATE queue SET state='cancel' WHERE u=? AND event=? AND state='ready'", (uid, prior["event"]))
        active.update(updated)

    if snap["attendance"] is not None:
        pending = {}
        for item in snap["attendance"]:
            if item["sudah_hadir"]:
                continue
            title = item["mata_kuliah"]
            due = due_time(item["batas"])
            if title in pending and pending[title][2] == due:
                continue
            ident = title if title not in pending else title + "|" + str(item["batas"])
            pending[ident] = (ident, title if due else title + " • Batas " + str(item["batas"]), due, None)
        evaluate("a", list(pending.values()))
    if snap["tasks"]:
        active.pop("count",None)
        evaluate("t", [(str(t["id"]),t["name"],int(t["due"]),str(t["id"]))
                       for t in snap["tasks"] if not t.get("submitted")])
    elif count is not None:
        evaluate("t", [("count",f"{count} Tugas Belum Selesai",None,None)] if count else [])
        if count:
            active["count"] = count
        else:
            active.pop("count",None)
    if active != old or not saved:
        q("INSERT INTO admin_config(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
          (key,json.dumps(active)))



def urgent_window(q, now):
    """Use minute checks outside class hours only near known deadlines."""
    for row in q("SELECT value FROM admin_config WHERE name LIKE 'manual:%'"):
        if 0 <= now-int(row[0]) < 900:
            return True
    for row in q("SELECT value FROM admin_config WHERE name LIKE 'smart:%'"):
        for key, rec in json.loads(row[0]).items():
            if key.startswith("sr:") and rec["due"] and 0 < rec["due"]-now <= 4500:
                return True
    return False


def prune(q, channel, now):
    """Do not deliver an old queued reminder after its deadline or during quiet hours."""
    rows=q("""SELECT q.id,q.event,c.value FROM queue q LEFT JOIN admin_config c
              ON c.name='smart:' || q.u WHERE q.ch=? AND q.event LIKE 'sr:%'
              AND q.state='ready' AND q.at<=?""",(channel,now)).fetchall()
    if not rows:
        return
    cfg=settings(q)
    for i,event,raw in rows:
        state=json.loads(raw or "{}")
        rec=state.get(event.rsplit(":",2)[0],{})
        due=rec.get("due")
        if rec.get("event")!=event or (due and due<=now) or (not cfg["enabled"] and not rec.get("manual") and rec.get("n",0)>1):
            q("UPDATE queue SET state='cancel' WHERE id=?",(i,))
        elif quiet(cfg,now) and (not due or due-now>3600):
            q("UPDATE queue SET at=? WHERE id=?",(now+60,i))
