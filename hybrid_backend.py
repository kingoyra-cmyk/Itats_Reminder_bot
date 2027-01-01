"""Vercel entry point factory. The WA host gets a relay secret only."""
import os, sys, time, re, secrets, hmac, json
from pathlib import Path
from contextlib import closing
import requests
from flask import request, abort, jsonify, g
from admin_panel import create_app
from telegram_view import format_telegram
import classroom_device
import smart_reminder as smart
from task_notice import WIB
from datetime import datetime
import hashlib

sys.path.insert(0,str(Path(__file__).resolve().parent/"alpha"))
from v2.core import Bot
from whatsapp import fetch


def connect_pg():
    import psycopg
    from psycopg.rows import tuple_row

    def rows(cursor):
        if not cursor.description:
            return tuple_row(cursor)
        names=[c.name for c in cursor.description]
        class Row(tuple):
            def keys(self):
                return names
            def __getitem__(self,key):
                return super().__getitem__(names.index(key) if isinstance(key,str) else key)
        return Row

    class PG:
        def __init__(self):
            self.conn=psycopg.connect(os.environ["V2_DATABASE_URL"],sslmode="require",
                prepare_threshold=None,connect_timeout=8,row_factory=rows,autocommit=True)
            self.stack=[]
            self.mirror_sync=False
        def __enter__(self):
            # Retry only lock acquisition, never replay application writes.
            for attempt in range(2):
                tx=self.conn.transaction()
                tx.__enter__()
                try:
                    if not self.stack:
                        self.conn.execute("SET LOCAL search_path TO itats_v2")
                        self.conn.execute("SET LOCAL lock_timeout TO '5s'")
                        if self.mirror_sync:
                            self.conn.execute("SELECT pg_advisory_xact_lock_shared(23981012)")
                        else:
                            self.conn.execute("SELECT pg_advisory_xact_lock(23981012)")
                except BaseException as exc:
                    tx.__exit__(*sys.exc_info())
                    if attempt or not self.mirror_sync or not isinstance(exc, psycopg.errors.LockNotAvailable):
                        raise
                    time.sleep(0.1 + secrets.randbelow(200)/1000)
                    continue
                self.stack.append(tx)
                return self

        def dashboard_snapshot(self, read):
            with self.conn.transaction():
                self.conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                self.conn.execute("SET LOCAL search_path TO itats_v2")
                self.conn.execute("SET LOCAL statement_timeout TO '5s'")
                return read(self.conn.execute)

        def __exit__(self,*exc):
            return self.stack.pop().__exit__(*exc)
        def execute(self,sql,params=()):
            if not self.stack:
                with self:
                    return self.execute(sql,params)
            if params:
                sql=sql.replace("%","%%").replace("?","%s")
                return self.conn.execute(sql,params)
            return self.conn.execute(sql)
        def close(self):
            self.conn.close()
    return PG()


def bridge_snapshot(snapshot):
    """Keep independent feeds separate, using the same validation for each row."""
    if not isinstance(snapshot,dict) or set(snapshot) != {"tasks","attendance"}:
        abort(400)
    clean = {"tasks": [], "attendance": None}
    for field,keys,limit in (("tasks",("name","due","submitted","id"),300),
                             ("attendance",("mata_kuliah","batas","sudah_hadir"),300)):
        rows = snapshot[field]
        if rows is None and field == "attendance":
            continue
        if not isinstance(rows,list) or len(rows)>limit:
            abort(400)
        accepted = []
        for row in rows:
            if not isinstance(row,dict):
                continue
            item = {key:row.get(key) for key in keys}
            if field == "attendance" and item["batas"] is None:
                item["batas"] = "belum tersedia"
            if classroom_device.valid_snapshot(dict({"tasks":[],"attendance":None}, **{field:[item]})):
                accepted.append(item)
        if len(accepted)!=len(rows):
            print("Skipped invalid",field,len(rows)-len(accepted))
        if accepted or not rows:
            clean[field] = accepted
    return clean


def make_app(connect=connect_pg, config=None):
    env=os.environ if config is None else config
    keys=["ADMIN_PASSWORD","PANEL_SECRET","WA_RELAY_SECRET","WEBHOOK_SECRET","CRON_SECRET","REMINDER_KEY"]
    issues={}
    for k in keys:
        if not env.get(k):
            issues[k]="missing"
        elif len(env[k])<32:
            issues[k]="under 32 characters"
        elif any(env[k]==env.get(other) for other in keys if other!=k):
            issues[k]="duplicate"
    if issues:
        details=", ".join(f"{key} ({reason})" for key,reason in issues.items())
        if "ADMIN_PASSWORD" in issues or "PANEL_SECRET" in issues:
            raise RuntimeError("Invalid configuration: "+details)
    app=create_app(None,password=env["ADMIN_PASSWORD"],connect=connect)
    app.config["LOCAL_CLASSROOM"]=True
    classroom_device.install(app,connect,lambda db: Bot(db,env["REMINDER_KEY"].encode(),env["ADMIN_TG"]))
    app.config.update(SECRET_KEY=env["PANEL_SECRET"],SESSION_COOKIE_SECURE=True,
                      TRUSTED_HOSTS=[env["V2_HOST"]],MAX_CONTENT_LENGTH=131072)
    # Scheduled calls can target the immutable Vercel deployment URL.
    # Keep the public admin routes restricted to the stable hostname.
    deployment=env.get("VERCEL_URL")
    if deployment and deployment!=env["V2_HOST"]:
        original=app.wsgi_app
        def scheduled_host(environ,start_response):
            if (environ.get("PATH_INFO")=="/hooks/monitor" and
                    environ.get("HTTP_HOST")==deployment):
                environ=dict(environ,HTTP_HOST=env["V2_HOST"])
            return original(environ,start_response)
        app.wsgi_app=scheduled_host

    if issues:
        app.logger.error("Hooks disabled: %s",details)

    def guard(name):
        if issues:
            abort(503)
        header="X-Telegram-Bot-Api-Secret-Token" if name=="WEBHOOK_SECRET" else "Authorization"
        expected=("" if name=="WEBHOOK_SECRET" else "Bearer ")+env[name]
        if not hmac.compare_digest(request.headers.get(header,"").encode(),expected.encode()):
            abort(403)
        if not env.get("ADMIN_TG") or not env.get("TG_TOKEN"):
            abort(503)

    @app.post("/api/telegram/setup")
    def setup_telegram():
        # The panel's session and X-Admin checks apply to all /api/ POSTs.
        token=env.get("TG_TOKEN","")
        if issues or not env.get("ADMIN_TG","").isdigit() or not re.fullmatch(r"\d+:[\w-]{30,}",token):
            return jsonify(message="Periksa konfigurasi Telegram di Vercel.")
        if token.split(":")[0]==env.get("LEGACY_BOT_ID"):
            return jsonify(message="Token bot lama terdeteksi. Webhook tidak diubah.")
        def call(method,**data):
            try:
                response=requests.post("https://api.telegram.org/bot"+token+"/"+method,
                                       json=data,timeout=8,allow_redirects=False)
                if response.status_code==200:
                    result=response.json()
                    if result.get("ok"):
                        return result["result"]
            except (requests.RequestException,ValueError,KeyError,AttributeError):
                pass
            raise ConnectionError(method)
        target="https://"+env["V2_HOST"]+"/hooks/telegram"
        try:
            bot=call("getMe")
            if not bot.get("is_bot") or str(bot["id"])==env.get("LEGACY_BOT_ID"):
                return jsonify(message="Identitas bot tidak sesuai. Webhook tidak diubah.")
            current=call("getWebhookInfo")["url"]
            if current and current!=target:
                return jsonify(message="Bot sudah terhubung ke alamat lain. Webhook tidak diubah.")
            call("setWebhook",url=target,secret_token=env["WEBHOOK_SECRET"],
                 allowed_updates=["message","callback_query"],drop_pending_updates=False)
            info=call("getWebhookInfo")
            if info["url"]!=target or "callback_query" not in info.get("allowed_updates",[]):
                return jsonify(message="Alamat webhook belum terverifikasi.")
            return jsonify(message="Webhook aktif untuk @"+bot["username"])
        except ConnectionError as exc:
            return jsonify(message="Telegram gagal merespons "+str(exc)+". Periksa token dan jaringan.")

    def pulse(db,name,value):
        db.execute("INSERT INTO admin_config VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                   (name,str(value)))

    def tg_request(method,payload):
        try:
            res=requests.post("https://api.telegram.org/bot"+env["TG_TOKEN"]+"/"+method,
                              json=payload,timeout=6,allow_redirects=False)
            if res.status_code==200 and res.json().get("ok"):
                return
        except (requests.RequestException,ValueError):
            pass
        raise ConnectionError("Telegram gagal")

    def origin(db,addr):
        row=db.execute("SELECT value FROM admin_config WHERE name=?",("main:"+str(addr),)).fetchone()
        return row[0] if row else None

    def switch_to_personal(db,addr,uid):
        # Only discard the previous class feed. Keep the WA link and broadcasts.
        db.execute("""UPDATE queue SET state='cancel' WHERE u=? AND state='ready' AND
            (task IS NOT NULL OR event LIKE 'sr:%' OR event LIKE '["attendance",%'
             OR event LIKE 'task-list:%' OR event LIKE 'task-summary:%' OR event LIKE 'wa_welcome:%')""",(uid,))
        db.execute("DELETE FROM tasks WHERE u=?",(uid,))
        db.execute("DELETE FROM attendance WHERE u=?",(uid,))
        db.execute("DELETE FROM admin_config WHERE name IN (?,?)",("smart:"+str(uid),"task-count:"+str(uid)))
        pulse(db,"main:"+addr,"personal")
        if db.execute("SELECT 1 FROM users WHERE id=? AND wa IS NOT NULL",(uid,)).fetchone():
            pulse(db,"personal-notice:"+addr,secrets.token_hex(12))

    def personal_notice(db,bot,addr,uid,name,now):
        key="personal-notice:"+addr
        pending=db.execute("SELECT value FROM admin_config WHERE name=?",(key,)).fetchone()
        if not pending:
            return False
        db.execute("DELETE FROM admin_config WHERE name=?",(key,))
        targets=bot.recipients(uid,"wa")
        if not targets:
            return False
        greeting=f"Halo, {name}!" if name else "Halo!"
        status=bot.wa_welcome(uid,now).partition("\n\n")[2]
        Bot.enqueue(bot,uid,"personal-status:"+pending[0],
                    f"✅ {greeting} WhatsApp sekarang mengikuti Classroom pribadimu.\n\n"+status,
                    targets=targets)
        return True


    def reply(addr,text,*,formatted=False,buttons=None,main=False):
        payload={"chat_id":addr,"text":text}
        if formatted:
            payload["parse_mode"]="HTML"
        if buttons:
            payload["reply_markup"]={"inline_keyboard":buttons}
        if main:
            try:
                r=requests.post("https://itats-reminder.vercel.app/api/bridge",json=payload,
                    headers={"Authorization":"Bearer "+env["ITATS_BRIDGE_SECRET"]},timeout=12,allow_redirects=False)
                if r.status_code==200 and r.json().get("ok"):
                    return
            except (requests.RequestException,ValueError):
                pass
            raise ConnectionError("Bot utama tidak tersedia")
        elif hasattr(g,"out") and str(addr)==g.owner:
            g.out.append(payload)
        else:
            tg_request("sendMessage",payload)

    def link_button(db,addr,answer):
        row=db.execute("""SELECT l.code,c.value FROM links l JOIN users u ON u.id=l.u
            JOIN admin_config c ON c.name='wa_bot_phone'
            WHERE u.tg=? AND u.wa IS NULL AND l.wa IS NULL AND l.until>?""",
            (addr,time.time())).fetchone()
        if not row or not answer.endswith("/taut "+row[0]) or not re.fullmatch(r"[1-9]\d{7,14}",row[1]):
            return False
        url=f"https://wa.me/{row[1]}?text=%2Ftaut%20{row[0]}"
        reply(addr,"📱 <b>Hubungkan WhatsApp</b>\n\nTekan tombol di bawah, lalu kirim pesan yang sudah terisi. "
              "Kembali ke Telegram untuk konfirmasi.\n\n⏳ Tautan berlaku 5 menit. Jangan diteruskan.",
              formatted=True,buttons=[[dict(text="🟢 Hubungkan WhatsApp",url=url)]])
        return True

    def request_confirmation(db,jid,answer):
        match=re.fullmatch(r"Konfirmasi nomor ini di Telegram dengan /konfirmasiwa ([a-f0-9]{16})",answer or "")
        if not match:
            return answer
        code=match[1]
        owner=db.execute("""SELECT u.tg FROM links l JOIN users u ON u.id=l.u
            WHERE l.code=? AND l.wa=? AND l.until>? AND u.wa IS NULL""",(code,jid,time.time())).fetchone()
        if not owner:
            return "Tautan tidak berlaku. Mulai lagi lewat /hubungkanwa di Telegram."
        check=f"{int(code[:6],16)%10000:04d}"
        try:
            reply(owner[0],f"📱 <b>Konfirmasi WhatsApp</b>\n\nAngka pencocokan: <b>{check}</b>\n"
                  "Tekan Konfirmasi hanya jika angkanya sama dengan balasan bot di WhatsApp kamu.",
                  formatted=True,main=bool(origin(db,owner[0])),buttons=[[dict(text="✅ Konfirmasi",callback_data="wa:yes:"+code),
                                            dict(text="Batalkan",callback_data="wa:no:"+code)]])
        except ConnectionError:
            return answer
        return f"Angka pencocokan: *{check}*\nKembali ke Telegram dan tekan *Konfirmasi* jika angkanya sama."

    def confirm_callback(cb):
        msg=cb.get("message",{})
        chat=msg.get("chat",{})
        match=re.fullmatch(r"wa:(yes|no):([a-f0-9]{16})",cb.get("data",""))
        if not match or chat.get("type")!="private" or not chat.get("id") or chat["id"]!=cb.get("from",{}).get("id"):
            return "ok"
        addr=str(chat["id"])
        code=match[2]
        with closing(connect()) as db, db:
            if match[1]=="no":
                ok=db.execute("""DELETE FROM links WHERE code=? AND u=(SELECT id FROM users WHERE tg=?)
                    AND wa IS NOT NULL AND until>?""",(code,addr,time.time())).rowcount
                result="Penautan dibatalkan." if ok else None
            else:
                bot=Bot(db,env["REMINDER_KEY"].encode(),env["ADMIN_TG"])
                success=bot.command("tg",addr,"/konfirmasiwa "+code)=="WhatsApp terhubung."
                result="✅ WhatsApp berhasil terhubung!\n📱 Kanal tertaut: Telegram & WhatsApp." if success else None
        try:
            tg_request("answerCallbackQuery",dict(callback_query_id=cb["id"],
                text="Selesai" if result else "Tautan sudah dipakai atau kedaluwarsa. Cek /status."))
        except ConnectionError:
            pass
        if result:
            try:
                tg_request("editMessageText",dict(chat_id=addr,message_id=msg["message_id"],text=result,
                           reply_markup={"inline_keyboard":[]}))
            except ConnectionError:
                reply(addr,result)
        return "ok"

    def task_notice(count, rows):
        months="Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember".split()
        lines=["📚 *Status Tugas*",f"📖 {count} Tugas Belum Selesai" if count else "Semua tugas sudah selesai."]
        shown=0
        for due,name in sorted(rows)[:min(count,12)]:
            course,sep,title=" ".join(name.split()).partition(" - ")
            if sep:
                course=re.sub(r"\s+Kelas\s*:\s*\S+$","",course,flags=re.I)
                title=re.sub(r"\s+Minggu ke-\d+$","",title,flags=re.I)
            dt=datetime.fromtimestamp(due,WIB)
            entry=f"{shown+1}. {title or course}"
            if sep and course:
                entry+=f"\n🏫 {course}"
            entry+=f"\n⏰ {dt.day} {months[dt.month-1]} {dt.year}, {dt:%H.%M} WIB"
            if sum(map(len,lines))+len(entry)>3400:
                break
            lines.append(entry)
            shown+=1
        if shown<count:
            reason="Detail belum terbaca" if shown==len(rows) else "Lihat daftar lengkap"
            lines.append(f"{reason} untuk {count-shown} tugas.\nhttps://classroom.itats.ac.id/mahasiswa/list-tugas")
        return lines[0]+"\n"+"\n\n".join(lines[1:])

    def wa_tasks(db,bot,addr,text,now):
        parts=text.strip().split(maxsplit=1)
        cmd=parts[0].lower()
        user=db.execute("SELECT id FROM users WHERE wa=?",(addr,)).fetchone()
        if not user:
            if cmd in ("/catat","/selesai"):
                return "Tautkan nomor ini dulu melalui /hubungkanwa di Telegram."
            return None
        uid=user[0]
        cached=db.execute("SELECT value FROM admin_config WHERE name=?",("task-count:"+str(uid),)).fetchone()
        count=int(cached[0]) if cached else 0
        def active():
            return db.execute("SELECT k,due,name FROM tasks WHERE u=? AND done=0 AND due>? ORDER BY due,k",(uid,now)).fetchall()
        prefix=""
        if cmd=="/catat":
            if not count:
                return "Belum ada tugas Classroom yang perlu dilengkapi. Coba /cek."
            entries={}
            try:
                for line in parts[1].splitlines():
                    date,clock,name=line.split(maxsplit=2)
                    name=" ".join(name.split())
                    due=int(datetime.strptime(date+" "+clock,"%Y-%m-%d %H:%M").replace(tzinfo=WIB).timestamp())
                    if due<=now or not 1<=len(name)<=180:
                        raise ValueError
                    key="manual-"+hashlib.sha256(f"{due}:{name.casefold()}".encode()).hexdigest()[:12]
                    entries[key]=(due,name)
            except (IndexError,ValueError,OverflowError):
                return "Ketik /catat YYYY-MM-DD HH:MM Judul tugas. Pakai WIB dan satu tugas per baris."
            current={k for k,_,_ in active()}
            if len(current.union(entries))>count:
                return "Jumlah melebihi catatan Classroom. Cek /tugas dulu."
            for key,(due,name) in entries.items():
                db.execute("""INSERT INTO tasks(u,k,name,due,difficulty,estimate,progress,revision,noticed,done)
                    VALUES(?,?,?,?,5,4,0,1,?,0) ON CONFLICT(u,k) DO NOTHING""",(uid,key,name,due,now-1801))
            prefix="Detail tersimpan untuk akunmu.\n\n"
        if cmd=="/selesai":
            code=parts[1].lower().strip() if len(parts)>1 else ""
            matches=[k for k,_,_ in active() if k.startswith("manual-") and k[7:]==code]
            if not matches:
                return "Lihat kode tugas di /tugas, lalu ketik /selesai KODE."
            bot.cancel(uid,matches[0])
            db.execute("UPDATE tasks SET done=1 WHERE u=? AND k=?",(uid,matches[0]))
            prefix="Pengingat dihentikan. Status pengumpulan di Classroom tidak berubah.\n\n"
        rows=active()
        if not cached and not rows and not prefix and cmd!="/cek":
            return None
        items=[(due,name+(" · "+k[7:] if k.startswith("manual-") else "")) for k,due,name in rows]
        answer=prefix+task_notice(max(count,len(rows)),items)
        if any(k.startswith("manual-") for k,_,_ in rows):
            answer+="\n\nSetelah mengumpulkan, ketik /selesai KODE untuk menghentikan pengingat."
        if cmd=="/cek":
            total=max(count,len(rows))
            if not total:
                answer="📚 *Status Tugas*\nBelum ada tugas aktif di data tersinkron."
            stamp=datetime.fromtimestamp(now,WIB).strftime("%d-%m-%Y, %H:%M WIB")
            attendance=bot.command("wa",addr,"/presensi",now)[:900]
            label="Presensi" if attendance.startswith(("Tidak ada presensi","Presensi belum")) else "Belum Presensi"
            answer=(f"📋 *STATUS CLASSROOM ITATS HARI INI*\n⏰ Dicek pada {stamp}\n\n"
                    f"{answer}\n\n📝 *{label}*\n{attendance}\n\n🔗 https://classroom.itats.ac.id/mahasiswa")
        return answer

    def command(db,ch,addr,text,mid):
        now=time.time()
        bot=Bot(db,env["REMINDER_KEY"].encode(),env["ADMIN_TG"])
        with db:
            key=json.dumps([ch,addr,mid])
            if not db.execute("INSERT INTO seen VALUES(?) ON CONFLICT DO NOTHING",(key,)).rowcount:
                return None
            if text.strip().partition(" ")[0]=="/logout" and ch in ("tg","wa"):
                for prefix in ("smart:", "greet:"):
                    db.execute(f"DELETE FROM admin_config WHERE name=? || (SELECT id FROM users WHERE {ch}=?)",(prefix,addr))
                db.execute(f"DELETE FROM admin_config WHERE name='task-count:' || (SELECT id FROM users WHERE {ch}=?)",(addr,))
                db.execute(f"DELETE FROM local_sync WHERE u=(SELECT id FROM users WHERE {ch}=?)",(addr,))
            if ch=="tg" and hasattr(g,"mode"):
                old=origin(db,addr)
                if text=="/start":
                    bot.command(ch,addr,"/resume",now)
                if g.mode!="personal" or text=="/logout":
                    db.execute("DELETE FROM admin_config WHERE name=?",("personal-notice:"+addr,))
                elif old=="shared":
                    user=db.execute("SELECT id FROM users WHERE tg=?",(addr,)).fetchone()
                    if user:
                        switch_to_personal(db,addr,user[0])
                if old!=g.mode and g.mode=="device":
                    db.execute("DELETE FROM admin_config WHERE name='task-count:' || (SELECT id FROM users WHERE tg=?)",(addr,))
                    for table in ("tasks","attendance","queue"):
                        db.execute(f"DELETE FROM {table} WHERE u=(SELECT id FROM users WHERE tg=?)",(addr,))
                if text=="/logout":
                    db.execute("DELETE FROM admin_config WHERE name=?",("main:"+addr,))
                else:
                    pulse(db,"main:"+addr,g.mode)
            if ch=="wa" and text.strip().partition(" ")[0].lower() in ("/cek","/tugas","/catat","/selesai"):
                answer=wa_tasks(db,bot,addr,text,now)
                if answer is not None:
                    return answer
            return bot.command(ch,addr,text,now)

    # Presensi and expiry alerts get three extra attempts after a transient outage.
    attempt_limit = """CASE WHEN event LIKE '["attendance",%' OR event LIKE 'session-expired:%'
                        OR event LIKE 'sr:%' THEN 6 ELSE 3 END"""

    def claim(db,ch,limit):
        now=time.time()
        with db:
            smart.prune(db.execute, ch, now)
            db.execute("UPDATE queue SET state='failed' WHERE ch=? AND state='ready' AND tries>="+attempt_limit+" AND at<=?",(ch,now))
            rows=db.execute("""SELECT q.id,q.addr,q.body,q.tries FROM queue q JOIN users u ON q.u=u.id
                WHERE q.ch=? AND q.state='ready' AND q.at<=? AND q.tries<"""+attempt_limit+""" AND u.paused=0
                AND q.addr=CASE WHEN q.ch='tg' THEN u.tg ELSE u.wa END
                AND (q.event NOT LIKE 'bc:%' OR u.consent=1)
                AND (q.task IS NULL OR EXISTS (SELECT 1 FROM tasks t WHERE t.u=q.u AND t.k=q.task AND t.done=0 AND t.due>?))
                ORDER BY CASE WHEN q.event LIKE 'sr:a:%' THEN 0 ELSE 1 END,q.id LIMIT ?""",(ch,now,now,limit)).fetchall()
            if rows:
                ids = [row[0] for row in rows]
                marks = ",".join("?" for _ in ids)
                db.execute(f"UPDATE queue SET tries=tries+1,at=? WHERE id IN ({marks})",(now+120,*ids))
        return [dict(id=i,addr=a,text=t,attempt=n+1) for i,a,t,n in rows]

    def ack(db,ch,msg):
        ok=msg.get("ok") is True
        attempt=int(msg["attempt"])
        status="sent" if ok else "ready"
        with db:
            db.execute("UPDATE queue SET state=CASE WHEN ?='ready' AND tries>="+attempt_limit+" THEN 'failed' ELSE ? END,at=? WHERE id=? AND ch=? AND tries=? AND state='ready'",
                       (status,status,time.time()+(300 if attempt>=3 else 60),int(msg["id"]),ch,attempt))

    def flush(db,limit=8):
        for item in claim(db,"tg",limit):
            try:
                reply(item["addr"],item["text"],main=bool(origin(db,item["addr"])))
                item["ok"]=True
            except (requests.RequestException,ConnectionError,ValueError):
                item["ok"]=False
            ack(db,"tg",item)

    @app.post("/hooks/main")
    def primary():
        if len(env.get("ITATS_BRIDGE_SECRET",""))<32:
            abort(403)
        guard("ITATS_BRIDGE_SECRET")
        data=request.get_json()
        if data["op"]=="health":
            with closing(connect()) as db:
                db.execute("SELECT u FROM local_sync LIMIT 1")
            return jsonify(ok=data["id"]==env.get("LEGACY_BOT_ID"))
        if data["op"]=="session_expired":
            addr=data.get("tg","")
            day=datetime.now(WIB).date().isoformat()
            if not isinstance(addr,str) or not re.fullmatch("[1-9][0-9]{0,17}",addr) or data.get("day")!=day:
                abort(400)
            with closing(connect()) as db, db:
                row=db.execute("""SELECT id FROM users WHERE tg=? AND paused=0 AND wa IS NOT NULL
                    AND session IS NULL AND NOT EXISTS(SELECT 1 FROM local_sync
                    WHERE u=users.id AND device_hash IS NOT NULL)""",(addr,)).fetchone()
                if not row or origin(db,addr)!="personal":
                    return jsonify(ok=False)
                bot=Bot(db,env["REMINDER_KEY"].encode(),env["ADMIN_TG"])
                bot.enqueue(row[0],"session-expired:"+day,
                    "⚠️ Sesi Classroom kedaluwarsa. Pengingat tugas dan presensi tertunda. Hubungkan kembali akunmu lewat /hubungkan di Telegram.",
                    targets=bot.recipients(row[0],"wa"))
            return jsonify(ok=True)
        if data["op"]=="sync":
            raw = data["snapshot"]
            print("Sync counts",len(raw.get("tasks") or []),len(raw.get("attendance") or []))
            snap=bridge_snapshot(raw)
            if data["mode"] not in ("personal","shared"):
                abort(400)
            names=data.get("smart_names")
            managed=isinstance(names,dict)
            handled=[]
            class Mirror(Bot):
                def enqueue(self,u,event,text,task=None,targets=None):
                    if managed:
                        return
                    if task is not None:
                        self.changes.append(event)
                        return
                    super().enqueue(u,event,text,task,self.recipients(u,"wa"))
            with closing(connect()) as db:
                lock_row=""
                if hasattr(db,"mirror_sync"):
                    db.mirror_sync=True
                    lock_row=" FOR UPDATE OF users"
                bot=Mirror(db,env["REMINDER_KEY"].encode(),env["ADMIN_TG"])
                for addr in data["targets"]:
                    with db:
                        row=db.execute("""SELECT id FROM users WHERE tg=? AND paused=0 AND session IS NULL
                            AND NOT EXISTS(SELECT 1 FROM local_sync WHERE u=users.id AND device_hash IS NOT NULL)"""+lock_row,(addr,)).fetchone()
                        if not row:
                            continue
                        uid=row[0]
                        source=origin(db,addr)
                        if source!=data["mode"]:
                            # Main sends an individual target for each personal sync.
                            if not (source=="shared" and data["mode"]=="personal" and managed
                                    and data["targets"]==[addr] and addr in names):
                                continue
                            switch_to_personal(db,addr,uid)
                        if snap["attendance"] is not None:
                            db.execute("UPDATE queue SET state='cancel' WHERE u=? AND state='ready' AND event LIKE 'session-expired:%'",(uid,))
                        if data.get("empty") and data["snapshot"]["tasks"] == []:
                            for k, in db.execute("SELECT k FROM tasks WHERE u=? AND done=0",(uid,)).fetchall():
                                bot.cancel(uid,k)
                            db.execute("UPDATE tasks SET done=1 WHERE u=?",(uid,))
                        if snap["tasks"]:
                            # Retire manually supplied details only when title and deadline agree.
                            for key,due,title in db.execute("SELECT k,due,name FROM tasks WHERE u=? AND done=0 AND k LIKE 'manual-%'",(uid,)).fetchall():
                                if any(item["due"]==due and title.casefold() in item["name"].casefold() for item in snap["tasks"]):
                                    bot.cancel(uid,key)
                                    db.execute("UPDATE tasks SET done=1 WHERE u=? AND k=?",(uid,key))
                        bot.changes=[]
                        bot.apply_snapshot(uid,snap,time.time())
                        count_key="task-count:"+str(uid)
                        if managed:
                            total=None
                            summary=data.get("task_summary")
                            if data.get("empty") or snap["tasks"]:
                                db.execute("DELETE FROM admin_config WHERE name=?",(count_key,))
                                total=sum(not t.get("submitted") and t["due"]>time.time() for t in snap["tasks"])
                            elif isinstance(summary,dict) and type(summary.get("count")) is int and 0<summary["count"]<=10000:
                                total=summary["count"]
                                pulse(db,count_key,total)
                            now=time.time()
                            name=names.get(addr,"")
                            combined=(data["mode"]=="personal" and total is not None
                                      and snap["attendance"] is not None
                                      and personal_notice(db,bot,addr,uid,name,now))
                            smart.schedule(bot,uid,snap,now,name,total,
                                           data.get("known_attendance",[]),data.get("known_count",0),
                                           combined_wa=combined)
                            handled.append(addr)
                            continue
                        if data.get("empty") or snap["tasks"]:
                            db.execute("DELETE FROM admin_config WHERE name=?",(count_key,))
                            rows=[tuple(r) for r in db.execute("SELECT due,name FROM tasks WHERE u=? AND done=0 AND due>?",(uid,time.time())).fetchall()]
                            waiting=db.execute("SELECT id FROM queue WHERE u=? AND ch='wa' AND event LIKE 'task-list:%' AND state='ready'",(uid,)).fetchall()
                            if not rows:
                                db.execute("UPDATE queue SET state='cancel' WHERE u=? AND event LIKE 'task-list:%' AND state='ready'",(uid,))
                            elif waiting:
                                db.execute("UPDATE queue SET body=? WHERE u=? AND event LIKE 'task-list:%' AND state='ready'",(task_notice(len(rows),rows),uid))
                            elif bot.changes:
                                bot.enqueue(uid,"task-list:"+secrets.token_hex(12),task_notice(len(rows),rows))
                        summary = data.get("task_summary")
                        if not data.get("empty") and not raw["tasks"] and isinstance(summary,dict):
                            count = summary.get("count")
                            revision = summary.get("revision")
                            if (type(count) is int and 0 < count <= 10000 and isinstance(revision,str)
                                    and re.fullmatch("[0-9a-f]{24}",revision)):
                                event = "task-summary:" + revision
                                db.execute("UPDATE queue SET state='cancel' WHERE u=? AND state='ready' AND event LIKE 'task-summary:%' AND event<>?",(uid,event))
                                pulse(db,count_key,count)
                                known=[tuple(r) for r in db.execute("SELECT due,name FROM tasks WHERE u=? AND done=0 AND due>?",(uid,time.time())).fetchall()]
                                bot.enqueue(uid,event,task_notice(count,known))
                        elif data.get("empty") or snap["tasks"]:
                            db.execute("UPDATE queue SET state='cancel' WHERE u=? AND state='ready' AND event LIKE 'task-summary:%'",(uid,))
            return jsonify(ok=True,smart_handled=handled)
        if data["op"]!="command" or data["mode"] not in ("shared","device","personal") or not re.fullmatch("[1-9][0-9]{0,17}",data["tg"]):
            abort(400)
        uid=int(data["tg"])
        g.owner=str(uid)
        g.out=[]
        g.mode=data["mode"]
        msg={"text":data["text"],"chat":{"id":uid,"type":"private"},"from":{"id":uid,"first_name":data["name"]},"mode":g.mode}
        process_message({"message":msg,"update_id":"main:"+str(data["mid"])})
        return jsonify(messages=g.out)

    @app.post("/hooks/telegram")
    def telegram():
        guard("WEBHOOK_SECRET")
        data=request.get_json()
        uid=data.get("message",data.get("callback_query",{})).get("from",{}).get("id")
        with closing(connect()) as db:
            if uid and origin(db,uid):
                reply(str(uid),"Akun ini sudah menggunakan bot utama. Buka @ItatsReminder_Bot.")
                return "ok"
        return process_message(data)

    def process_message(data):
        if "callback_query" in data:
            return confirm_callback(data["callback_query"])
        msg=data.get("message",{})
        chat=msg.get("chat",{})
        if chat.get("type")!="private" or not chat.get("id") or chat["id"]!=msg.get("from",{}).get("id") or not msg.get("text"):
            return "ok"
        with closing(connect()) as db:
            addr=str(chat["id"])
            answer=command(db,"tg",addr,msg["text"],data["update_id"])
            if msg["text"].strip() == "/start":
                with db:
                    row = db.execute("SELECT id FROM users WHERE tg=?", (addr,)).fetchone()
                    if row:
                        pulse(db,"greet:"+str(row[0]),(msg["from"].get("first_name") or "")[:50])
            if answer:
                if msg["text"].strip() in ("/hubungkanwa","/wa") and link_button(db,addr,answer):
                    pulse(db,"tg",time.time())
                    return "ok"
                if msg["text"].strip().partition(" ")[0]=="/cek":
                    reply(addr,"🔍 Sedang memeriksa data Classroom ITATS yang tersimpan...")
                view=format_telegram(db,msg,answer)
                reply(addr,view or answer,formatted=view is not None)
                pulse(db,"tg",time.time())
                if msg["text"].startswith("/kirim "):
                    flush(db)
        return "ok"

    def tick_if_due(db):
        # Claim once per WIB minute. Release the transaction before calling
        # the main monitor, which calls this app back to save its snapshot.
        now = time.time()
        minute = int(now // 60)
        key = env.get("ITATS_BRIDGE_SECRET", "")
        if len(key) < 32 or (not 6 <= (minute // 60 + 7) % 24 < 21 and not smart.urgent_window(db.execute,now)):
            return
        with db:
            row = db.execute("SELECT value FROM admin_config WHERE name='monitor_minute'").fetchone()
            if row and row[0] == str(minute):
                return
            pulse(db, "monitor_minute", minute)
        signature = hmac.digest(key.encode(), f"attendance:{minute}".encode(), "sha256").hex()
        try:
            res = requests.post("https://itats-reminder.vercel.app/api/monitor",
                                headers={"X-Reminder-Tick":signature}, timeout=25, allow_redirects=False)
            if res.status_code != 200:
                app.logger.warning("Monitor returned %s", res.status_code)
        except requests.RequestException:
            app.logger.warning("Monitor unavailable")
        Bot(db,env["REMINDER_KEY"].encode(),env["ADMIN_TG"]).poll(fetch,now,batch=4)

    def wa_health(db,data):
        # Legacy relays report only ready. A disconnect alone does not prove logout.
        now=int(time.time())
        version=data.get("relayVersion",1)
        required=2
        if type(version) is not int or version<1:
            version=1
        q=db.execute
        prev=dict(q("SELECT name,value FROM admin_config WHERE name IN ('wa-down','wa-warning','wa-version-warning')"))
        down=0 if data.get("ready") is True else int(prev.get("wa-down",0)) or now
        if str(down)!=prev.get("wa-down"):
            pulse(db,"wa-down",down)
        def notify(key,flag,body):
            if not flag:
                if key in prev:
                    q("DELETE FROM admin_config WHERE name=?",(key,))
                return
            if prev.get(key)==flag:
                return
            admin=q("SELECT id,tg FROM users WHERE tg=?",(str(env.get("ADMIN_TG","")),)).fetchone()
            if not admin:
                return
            if q("""INSERT INTO admin_config(name,value) VALUES(?,?) ON CONFLICT(name)
                    DO UPDATE SET value=excluded.value WHERE admin_config.value<>excluded.value""",(key,flag)).rowcount:
                q("INSERT INTO queue(u,event,ch,addr,body) VALUES(?,?,?,?,?)",
                  (admin[0],"health:"+secrets.token_hex(12),"tg",admin[1],body))
        notify("wa-version-warning",str(required) if version<required else "",
               f"🛠 Pembaruan bot WA tersedia\nVersi relay terdeteksi {version}, versi yang dibutuhkan {required}. "
               "Perbarui relay.mjs dan bridge.mjs di Bot Hosting agar status taut ulang bisa terdeteksi.")
        pairing=down and data.get("needsPairing") is True
        flag="pair" if pairing else "offline" if down and now-down>=180 else ""
        notify("wa-warning",flag,
               "🔐 WhatsApp perlu ditautkan ulang. Buka konsol Bot Hosting dan tautkan lewat Perangkat tertaut di HP. Jangan bagikan QR atau kode."
               if pairing else "⚠️ WhatsApp terputus lebih dari 3 menit. Periksa koneksi dan konsol Bot Hosting. Tautkan ulang hanya jika diminta.")

    @app.post("/hooks/wa")
    def wa():
        guard("WA_RELAY_SECRET")
        data=request.get_json()
        with closing(connect()) as db:
            if data.get("op")=="tick":
                tick_if_due(db)
                return jsonify(ok=True)
            if data.get("op")=="command":
                jid=data.get("addr","")
                if not re.fullmatch(r"[0-9]{3,24}@(s\.whatsapp\.net|lid)",jid) or not data.get("id") or not data.get("text"):
                    abort(400)
                text=data["text"][:4096]
                if text.strip() in ("/pause","/resume","/logout"):
                    linked=db.execute("SELECT tg FROM users WHERE wa=?",(jid,)).fetchone()
                    if linked and origin(db,linked[0]):
                        return jsonify(reply="Gunakan "+text.strip()+" di bot Telegram utama agar kedua kanal tetap sinkron.")
                answer=command(db,"wa",jid,text,data["id"])
                return jsonify(reply=request_confirmation(db,jid,answer))
            if data.get("op")=="ack":
                for item in data["results"][:5]:
                    ack(db,"wa",item)
                return "ok"
            if data.get("op")!="pull":
                abort(400)
            with db:
                if data.get("separateTick") is True or "relayVersion" in data:
                    wa_health(db,data)
                pulse(db,"pulse",time.time())
                pulse(db,"wa",int(data.get("ready") is True))
                pending=db.execute("SELECT 1 FROM queue WHERE ch='tg' AND state='ready' AND at<=? LIMIT 1",
                                   (time.time(),)).fetchone()
            if pending:
                flush(db,3)
            ready = data.get("ready") is True
            items = claim(db,"wa",5) if ready else []
            if not items and not pending and not data.get("separateTick"):
                tick_if_due(db)
                items = claim(db,"wa",5) if ready else []
            return jsonify(items=items)

    @app.post("/hooks/monitor")
    def monitor():
        guard("CRON_SECRET")
        with closing(connect()) as db:
            bot=Bot(db,env["REMINDER_KEY"].encode(),env["ADMIN_TG"])
            now=time.time()
            bot.poll(fetch,now,batch=4)
            bot.reminders(time.time())
            flush(db)
        return "ok"
    return app
