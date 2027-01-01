"""Stateless Telegram endpoint and periodic Classroom checks."""
import hmac
import time
import hashlib
from concurrent.futures import ThreadPoolExecutor
import json
import os
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler

import bot_multi as bot
import database as db
import main_link
import itats_service as service
from task_notice import task_notice


def scan(state):
    today = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    active = db.get_all_subscribers()
    users = [u for u in active if u.get("session_cookie")]
    shared = [u["chat_id"] for u in active if main_link.mode(u)=="shared"]
    if shared and not any(u["chat_id"]==bot.ADMIN_CHAT_ID for u in users):
        admin=db.get_admin_user()
        if admin:
            users.append(admin)
    def check(user):
        try:
            check_account(user, state, today, shared if user["chat_id"]==bot.ADMIN_CHAT_ID else [])
        except Exception:
            print("Pengecekan satu akun gagal.")
    # Rotate the first account and limit concurrent Classroom requests.
    if users:
        first = int(time.time() // 60) % len(users)
        users = users[first:] + users[:first]
        with ThreadPoolExecutor(max_workers=min(4, len(users))) as pool:
            list(pool.map(check, users))


def deliver_alert(old, targets, text, event):
    """Retry only recipients still eligible at the next scan."""
    attempts = old.setdefault("attempts", {}).setdefault(event, {})
    history = old.setdefault("telegram_history", [])
    complete = True
    for target in dict.fromkeys(targets):
        key = str(target)
        prior = attempts.get(key, 0)
        if prior >= 3 and event.startswith("attendance:"):
            # Retry active attendance at a slower rate after three failures.
            retry_at = old.setdefault("attendance_retry", {}).setdefault(event, {})
            if time.time() < retry_at.get(key, 0):
                complete = False
                continue
            prior = 0
        if prior == -1 or prior >= 3:
            continue
        ok = bot.send_message(target, text, "")
        attempt = prior + 1
        attempts[key] = -1 if ok else attempt
        status = "sent" if ok else "failed" if attempt == 3 else "retry"
        history.append(dict(at=datetime.now(timezone.utc).isoformat(), target=key,
                            event=event, attempt=attempt, status=status))
        del history[:-500]
        if status == "failed" and event.startswith("attendance:"):
            old.setdefault("attendance_retry", {}).setdefault(event, {})[key] = time.time()+300
            complete = False
        if status == "retry":
            complete = False
    return complete


def check_account(user, state, today, shared=()):
    uid = user["chat_id"]
    old = state.setdefault(str(uid), {})
    def recipients():
        result=[]
        for target in [uid,*shared]:
            current=db.get_user(target)
            if not current or not current["is_active"]:
                continue
            if target==uid and current.get("session_cookie")==session:
                result.append(uid)
            elif target!=uid and main_link.mode(current)=="shared":
                result.append(target)
        return result
    if old.get("day") != today:
        old.update(day=today, sent=[], attempts={}, detected={}, attendance_retry={})
    def alert(text, event):
        return deliver_alert(old, [r for r in recipients() if str(r) not in handled], text, event)
    session = user["session_cookie"]
    xsrf = user.get("xsrf_token") or ""
    extra = (user.get("cf_clearance") or "", user.get("user_agent") or "")
    count, fresh, token, expired = service.check_tasks(session, xsrf, *extra)
    if fresh and not expired:
        session, xsrf = fresh, token or xsrf
        db.update_user_cookies(uid, session, xsrf)
    classes, attendance_expired = (None, False) if expired else service.check_presensi(session, xsrf, *extra)
    if expired or attendance_expired:
        old["last_check"] = dict(at=datetime.now(timezone.utc).isoformat(),ok=False)
        if uid not in recipients():
            return
        notice = "⚠️ Sesi Classroom kedaluwarsa. Pengingat tugas dan presensi tertunda. Hubungkan kembali akunmu melalui /hubungkan di Telegram."
        if old.get("expired") != today and bot.send_message(uid,notice,""):
            old["expired"] = today
        if os.getenv("ITATS_BRIDGE_SECRET") and old.get("wa_expired") != today:
            try:
                result=main_link.bridge(dict(op="session_expired",tg=str(uid),day=today))
                if result.get("ok"):
                    old["wa_expired"]=today
            except ConnectionError:
                print("Peringatan sesi WA tertunda.")
        return
    if classes is not None:
        old.pop("expired",None)
        old.pop("wa_expired",None)
    now = datetime.now(timezone.utc).isoformat()
    old["last_check"] = dict(at=now, ok=classes is not None)
    handled=set()
    tasks=[]
    if isinstance(count, int) and count>=0:
        prev = old.get("count", 0)
        message = None
        try:
            deadlines = service.task_deadlines(count, session, xsrf, *extra, tasks=tasks) if count else ""
        except Exception:
            print("Detail tugas gagal, lanjutkan presensi.")
            tasks, deadlines = [], ""
        if tasks and "• " not in deadlines:
            pending = sorted((t["due"], t["name"]) for t in tasks
                             if not t["submitted"] and t["due"] > time.time())
            if pending:
                wib = timezone(timedelta(hours=7))
                deadlines = "\n".join(
                    f"• {title}\n  Batas upload: {datetime.fromtimestamp(due,wib):%d-%m-%Y, %H:%M} WIB"
                    for due,title in pending[:8])
        labels = {line.strip() for line in deadlines.split("\n") if line.startswith("\u2022 ")}
        if count > prev or (labels and labels.difference(old.get("labels", []))):
            message = task_notice(count, [(t["due"],t["name"]) for t in tasks
                                          if not t["submitted"] and t["due"] > time.time()])
        elif prev and count == 0:
            message = "Semua tugas sudah selesai."
        task_event = "tasks:" + hashlib.sha256(json.dumps([count,sorted(labels)]).encode()).hexdigest()
        attempts = old.setdefault("attempts", {})
        for key in list(attempts):
            if key.startswith("tasks:") and key != task_event:
                del attempts[key]
    if os.getenv("ITATS_BRIDGE_SECRET"):
        targets=recipients()
        if type(count) is int and count >= 0:
            if old.get("wa_count") != count:
                old["wa_count"] = count
                old["wa_revision"] = os.urandom(12).hex()
        summary = None
        if type(count) is int and count > 0 and not tasks:
            summary = {"count":count, "revision":old["wa_revision"]}
        snapshot={"tasks":tasks,"attendance":None}
        if classes is not None:
            pending = sorted(classes,key=lambda item:bool(item["sudah_hadir"]))
            snapshot["attendance"]=[{k:item[k] for k in ("mata_kuliah","batas","sudah_hadir")}
                                    for item in pending[:300]]
        for kind,addresses in (("personal",[str(uid)] if uid in targets else []),
                               ("shared",[str(a) for a in targets if a!=uid])):
            if addresses:
                try:
                    names={addr:((db.get_user(int(addr)) or {}).get("name") or "")[:50] for addr in addresses}
                    result=main_link.bridge(dict(op="sync",mode=kind,targets=addresses,snapshot=snapshot,
                        empty=count==0,task_summary=summary,smart_names=names,
                        known_attendance=old.get("sent",[])[:100],known_count=old.get("count",0)))
                    handled.update(result.get("smart_handled",[]))
                except ConnectionError:
                    print("Sinkronisasi WhatsApp tertunda.")

    for item in classes or []:
        key = f"{item['mata_kuliah']} sampai {item['batas']}"
        detected = old.setdefault("detected", {}).setdefault(key, {"first_seen": now})
        detected.update(last_seen=now, present=item["sudah_hadir"])
        if item["sudah_hadir"]:
            continue
        event = "attendance:" + key
        if key in old["sent"] and event not in old["attempts"]:
            continue
        if alert("🔔 Presensi dibuka untuk " + key, event) and key not in old["sent"]:
            old["sent"].append(key)
    if isinstance(count, int) and count>=0:
        if not message or alert(message, task_event):
            attempts.pop(task_event, None)
            old["count"] = count
            if labels or not count:
                old["labels"] = sorted(labels)


def monitor():
    with db.get_connection() as conn:
        row = conn.execute("SELECT data FROM reminder_state WHERE id=1 FOR UPDATE SKIP LOCKED").fetchone()
        if not row:
            return
        state = json.loads(row["data"])
        minute = int(time.time() // 60)
        if state.get("_scan_minute") == minute:
            return
        scan(state)
        state["_scan_minute"] = minute
        conn.execute("UPDATE reminder_state SET data=? WHERE id=1", (json.dumps(state),))


def relay_tick(signature, minute):
    key = os.getenv("ITATS_BRIDGE_SECRET", "")
    if len(key) < 32 or not signature:
        return False
    expected = hmac.digest(key.encode(), f"attendance:{minute}".encode(), "sha256").hex()
    return hmac.compare_digest(signature.encode(), expected.encode())


class Endpoint(BaseHTTPRequestHandler):
    scheduled = False

    def do_POST(self):
        secret = os.getenv("CRON_SECRET" if self.scheduled else "WEBHOOK_SECRET")
        header = "Authorization" if self.scheduled else "X-Telegram-Bot-Api-Secret-Token"
        prefix = "Bearer " if self.scheduled else ""
        authorized = secret and hmac.compare_digest(self.headers.get(header, "").encode(), (prefix + secret).encode())
        if not authorized and not (self.scheduled and relay_tick(self.headers.get("X-Reminder-Tick"), int(time.time() // 60))):
            return self.send_error(403)
        if not os.getenv("REMINDER_DATABASE_URL") or not bot.ADMIN_CHAT_ID:
            return self.send_error(503)
        db.init_db()
        if not db.get_user(bot.ADMIN_CHAT_ID):
            bot.auto_register_admin()
        if self.scheduled:
            monitor()
        else:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1000000:
                return self.send_error(400)
            update = json.loads(self.rfile.read(size))
            if update.get("message", {}).get("chat", {}).get("type") == "private":
                if os.getenv("ITATS_BRIDGE_SECRET"):
                    main_link.dispatch(update,bot,db)
                else:
                    bot.handle_update(update)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")
