"""Stateless Telegram endpoint and periodic Classroom checks."""
import hmac
from concurrent.futures import ThreadPoolExecutor
import json
import os
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler

import bot_multi as bot
import database as db
import main_link
import itats_service as service
from fuzzy import beban_tugas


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
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(check, users))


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
    def alert(text):
        delivered=[bot.send_message(target,text,"") for target in recipients()]
        return any(delivered) or not delivered
    session = user["session_cookie"]
    xsrf = user.get("xsrf_token") or ""
    extra = (user.get("cf_clearance") or "", user.get("user_agent") or "")
    count, fresh, token, expired = service.check_tasks(session, xsrf, *extra)
    if expired:
        if old.get("expired") != today and bot.send_message(uid,"Sesi Classroom kedaluwarsa. Periksa /hubungkan di Telegram."):
            old["expired"] = today
        return
    if fresh:
        session, xsrf = fresh, token or xsrf
        db.update_user_cookies(uid, session, xsrf)
    tasks=[]
    if isinstance(count, int) and count>=0:
        prev = old.get("count", 0)
        message = None
        deadlines = service.task_deadlines(count, session, xsrf, *extra, tasks=tasks) if count else ""
        labels = {line.strip() for line in deadlines.split("\n") if line.startswith("\u2022 ")}
        if count > prev or (labels and old.get("labels") and labels.difference(old["labels"])):
            message = f"{count} tugas belum selesai.\n{beban_tugas(count)}\n{deadlines}\n{service.ENDPOINT_HOME}"
        elif prev and count == 0:
            message = "Semua tugas sudah selesai."
        if not message or alert(message):
            old["count"] = count
            if labels or not count:
                old["labels"] = sorted(labels)
    classes, _ = service.check_presensi(session, xsrf, *extra)
    if os.getenv("ITATS_BRIDGE_SECRET"):
        targets=recipients()
        snapshot={"tasks":tasks,"attendance":[{k:item[k] for k in ("mata_kuliah","batas","sudah_hadir")}
                                              for item in classes] if classes is not None else None}
        for kind,addresses in (("personal",[str(uid)] if uid in targets else []),
                               ("shared",[str(a) for a in targets if a!=uid])):
            if addresses:
                try:
                    main_link.bridge(dict(op="sync",mode=kind,targets=addresses,snapshot=snapshot,empty=count==0))
                except ConnectionError:
                    print("Sinkronisasi WhatsApp tertunda.")
    if old.get("day") != today:
        old.update(day=today, sent=[])
    for item in classes or []:
        key = f"{item['mata_kuliah']} sampai {item['batas']}"
        if item["sudah_hadir"] or key in old["sent"]:
            continue
        if alert("Presensi dibuka untuk " + key):
            old["sent"].append(key)


def monitor():
    with db.get_connection() as conn:
        row = conn.execute("SELECT data FROM reminder_state WHERE id=1 FOR UPDATE SKIP LOCKED").fetchone()
        if not row:
            return
        state = json.loads(row["data"])
        scan(state)
        conn.execute("UPDATE reminder_state SET data=? WHERE id=1", (json.dumps(state),))


class Endpoint(BaseHTTPRequestHandler):
    scheduled = False

    def do_POST(self):
        secret = os.getenv("CRON_SECRET" if self.scheduled else "WEBHOOK_SECRET")
        header = "Authorization" if self.scheduled else "X-Telegram-Bot-Api-Secret-Token"
        prefix = "Bearer " if self.scheduled else ""
        if not secret or not hmac.compare_digest(self.headers.get(header, "").encode(), (prefix + secret).encode()):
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
