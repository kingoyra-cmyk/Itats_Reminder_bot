"""Local administration for the v2 worker. Demo never opens the worker database."""
import os, sys, sqlite3, time, secrets, json, hmac, tempfile
from pathlib import Path
import smart_reminder as smart
from flask import Flask, request, session, jsonify, abort, g, send_file

ROOT = Path(__file__).resolve().parent
DB = ROOT / "alpha/data/v2.db"


def create_app(path, demo=False, password="", connect=None):
    if not demo and (len(password)<16 or (not connect and not Path(path).is_file())):
        raise RuntimeError("Jalankan worker v2 dan isi ADMIN_PASSWORD minimal 16 karakter.")
    app = Flask(__name__, static_folder=None)
    app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_SAMESITE="Strict",
                      SESSION_COOKIE_NAME="itats_admin", MAX_CONTENT_LENGTH=20000,
                      TRUSTED_HOSTS=["localhost","127.0.0.1"])

    def db():
        if "db" not in g:
            if connect:
                g.db=connect()
            else:
                g.db=sqlite3.connect(path,timeout=5)
                g.db.row_factory=sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close(error):
        if "db" in g:
            g.db.close()

    @app.after_request
    def headers(r):
        r.headers.update({"Cache-Control":"no-store","X-Frame-Options":"DENY",
                          "Content-Security-Policy":"default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"})
        return r

    @app.get("/")
    def home():
        return send_file(ROOT/"admin_panel.html")

    @app.before_request
    def auth():
        if request.path.startswith("/hooks/"):
            return
        if request.method=="POST" and (not request.is_json or request.headers.get("X-Admin")!="1"):
            abort(403)
        if request.path.startswith("/api/") and not demo and session.get("until",0)<time.time():
            abort(401)

    @app.post("/login")
    def login():
        if not demo and not hmac.compare_digest(str(request.json.get("password","")).encode(),password.encode()):
            abort(401)
        session.clear()
        session["until"]=time.time()+3600
        return jsonify(ok=True)

    @app.post("/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/state")
    def state():
        q=db().execute
        users=[dict(r) for r in q("""SELECT id, tg IS NOT NULL AS telegram,wa IS NOT NULL AS whatsapp,
            session IS NOT NULL AS linked,paused,consent FROM users ORDER BY id DESC""")]
        if app.config.get("LOCAL_CLASSROOM"):
            devices={r[0] for r in q("SELECT u FROM local_sync WHERE status='ok' AND device_hash IS NOT NULL")}
            devices.update(r[0] for r in q("SELECT id FROM users JOIN admin_config ON name='main:' || tg WHERE value IN ('personal','shared')"))
            for user in users:
                user["linked"]=bool(user["linked"] or user["id"] in devices)
        logs=[dict(r) for r in q("""SELECT id,u,ch,tries,state,
            CASE WHEN event LIKE 'bc:%' THEN 'Broadcast' WHEN event LIKE 'sr:a:%' THEN 'Presensi' WHEN event LIKE 'sr:t:%' OR task IS NOT NULL THEN 'Tugas'
            WHEN event LIKE '["attendance",%' THEN 'Presensi' ELSE 'Sistem' END AS kind
            FROM queue ORDER BY id DESC LIMIT 300""")]
        counts=dict(q("SELECT state,count(*) FROM queue GROUP BY state"))
        runtime=dict(q("SELECT name,value FROM admin_config WHERE name IN ('weights','pulse','wa','tg')"))
        return jsonify(demo=demo,users=users,logs=logs,counts=counts,smart=smart.settings(q),
            weights=json.loads(runtime.get("weights","[50,20,10,20]")),
            worker=demo or time.time()-float(runtime.get("pulse",0))<90,
            wa=runtime.get("wa")=="1",tg=demo or time.time()-float(runtime.get("tg",0))<90)

    @app.post("/api/action")
    def action():
        a=request.json
        op=a.get("op")
        conn=db()
        now=int(time.time())
        with conn:
            q=conn.execute
            if not connect:
                q("BEGIN IMMEDIATE")
            if op=="pause":
                uid=a.get("id")
                paused=int(a.get("paused") is True)
                if not isinstance(uid,int) or not isinstance(a.get("paused"),bool):
                    abort(400)
                if not q("UPDATE users SET paused=? WHERE id=?", (paused,uid)).rowcount:
                    abort(404)
                if paused:
                    q("UPDATE queue SET state='cancel' WHERE u=? AND state='ready'",(uid,))
            elif op=="remind":
                kind=a.get("kind")
                target=a.get("target")
                if kind not in ("a","t") or not (target=="all" or (type(target) is int and target>0)):
                    abort(400)
                if smart.quiet(smart.settings(q),now):
                    return jsonify(quiet=True,count=0)
                n=0
                for uid, in q("SELECT id FROM users WHERE paused=0 AND (tg IS NOT NULL OR wa IS NOT NULL)").fetchall():
                    if target!="all" and uid!=target:
                        continue
                    key=f"manual:{kind}:{uid}"
                    n+=q("""INSERT INTO admin_config(name,value) VALUES(?,?)
                            ON CONFLICT(name) DO UPDATE SET value=excluded.value
                            WHERE ABS(CAST(admin_config.value AS BIGINT)) <= ?""",(key,str(now),now-300)).rowcount
                return jsonify(count=n)
            elif op=="smart":
                cfg=a.get("settings")
                if not smart.valid(cfg):
                    abort(400)
                q("INSERT INTO admin_config(name,value) VALUES('smart-settings',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",(json.dumps(cfg),))
            elif op=="weights":
                w=a.get("weights")
                if not isinstance(w,list) or len(w)!=4 or not all(type(x)==int and 0<=x<=100 for x in w) or sum(w)!=100:
                    abort(400)
                q("INSERT INTO admin_config VALUES('weights',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",(json.dumps(w),))
            elif op in ("preview","send","cancel"):
                q("DELETE FROM drafts WHERE until<=?",(now,))
                if op=="preview":
                    text=str(a.get("text","")).strip()
                    channel=a.get("channel")
                    if not 0<len(text)<=3000 or channel not in ("tg","wa","both"):
                        abort(400)
                    targets=[(u,c,d) for u,t,w in q("SELECT id,tg,wa FROM users WHERE paused=0 AND consent=1")
                        for c,d in (("tg",t),("wa",w)) if d and channel in (c,"both")]
                    code=secrets.token_hex(16)
                    q("INSERT INTO drafts VALUES(?,?,?,?,?)",(code,text,channel,now+300,json.dumps(targets)))
                    return jsonify(code=code,tg=sum(c=="tg" for _,c,_ in targets),wa=sum(c=="wa" for _,c,_ in targets))
                code=a.get("code")
                draft=q("SELECT body,targets FROM drafts WHERE code=?",(code,)).fetchone()
                if not draft:
                    abort(409)
                q("DELETE FROM drafts WHERE code=?",(code,))
                if op=="send":
                    n=0
                    for u,c,d in json.loads(draft["targets"]):
                        row=q("SELECT tg,wa FROM users WHERE id=? AND paused=0 AND consent=1",(u,)).fetchone()
                        if row and row[c]==d:
                            n+=q("""INSERT INTO queue(u,event,ch,addr,body) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                                (u,"bc:"+code,c,d,"Pengumuman ITATS Reminder\n"+draft["body"])).rowcount
                    return jsonify(count=n)
            else:
                abort(400)
        return jsonify(ok=True)

    if not connect:
        with app.app_context(), db() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS admin_config(name TEXT PRIMARY KEY,value TEXT)")
    return app


def seed(path):
    sys.path.insert(0,str(ROOT/"alpha"))
    from v2.core import Bot
    from cryptography.fernet import Fernet
    b=Bot(path,Fernet.generate_key())
    for i in range(1,49):
        b.q("INSERT INTO users(id,tg,wa,paused,consent,session) VALUES(?,?,?,?,?,?)",
            (i,str(i),str(i)+"@lid" if i%5 else None,i%11==0,i%4!=0,b"demo" if i%7 else None))
    for i in range(1,137):
        state="failed" if i%39==0 else "ready" if i%13==0 else "sent"
        b.q("INSERT INTO queue(u,event,ch,addr,body,tries,state,task) VALUES(?,?,?,?,?,?,?,?)",
            (1+i%48,"bc:"+str(i) if i%5==0 else json.dumps(["attendance",i]),
            "tg" if i%2 else "wa","demo","",3 if state=="failed" else int(state=="sent"),state,"T" if i%3 else None))
    b.q("INSERT OR REPLACE INTO admin_config VALUES('wa','1')")
    b.db.commit()
    b.db.close()


if __name__=="__main__":
    from dotenv import load_dotenv
    load_dotenv(ROOT/".env")
    demo="--demo" in sys.argv
    if demo:
        tmp=tempfile.TemporaryDirectory()
        DB=Path(tmp.name)/"demo.db"
        seed(DB)
    from werkzeug.serving import make_server
    server=make_server("127.0.0.1",8765 if demo else 8766,create_app(DB,demo,os.getenv("ADMIN_PASSWORD","")))
    url=f"http://localhost:{server.server_port}"
    print(url,flush=True)
    if "--open" in sys.argv:
        import webbrowser
        webbrowser.open(url)
    server.serve_forever()
