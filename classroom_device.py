"""Receive only structured assignment and attendance data from a paired device."""
import hashlib
import hmac
import re
import secrets
import time
from contextlib import closing
from flask import abort, jsonify, request


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def issue_code(db, uid):
    code = secrets.token_urlsafe(18)
    db.execute("""INSERT INTO local_sync(u,pair_hash,pair_until) VALUES(?,?,?)
                  ON CONFLICT(u) DO UPDATE SET pair_hash=excluded.pair_hash,pair_until=excluded.pair_until""",
               (uid, digest(code), time.time()+300))
    return code


def valid_snapshot(data):
    if not isinstance(data,dict) or set(data)!={"tasks","attendance"}:
        return False
    tasks,attendance=data["tasks"],data["attendance"]
    if not isinstance(tasks,list) or len(tasks)>300:
        return False
    for item in tasks:
        if (not isinstance(item,dict) or set(item)!={"id","name","due","submitted"}
            or not isinstance(item["id"],str) or not re.fullmatch("[a-f0-9]{12}",item["id"])
            or not isinstance(item["name"],str) or not 0<len(item["name"])<=220
            or type(item["due"]) is not int or not 0<item["due"]<4102444800
            or type(item["submitted"]) is not bool):
            return False
    if attendance is None:
        return True
    return isinstance(attendance,list) and len(attendance)<=30 and all(
        isinstance(a,dict) and set(a)=={"mata_kuliah","batas","sudah_hadir"}
        and type(a["sudah_hadir"]) is bool
        and all(isinstance(a[k],str) and len(a[k])<=150 for k in ("mata_kuliah","batas"))
        for a in attendance)


def install(app,connect,bot_factory):
    @app.post("/hooks/classroom")
    def classroom():
        data=request.get_json()
        if not isinstance(data,dict) or not re.fullmatch(r"[1-9]\d{0,18}",str(data.get("tg",""))):
            abort(400)
        auth=request.headers.get("Authorization","")
        if not re.fullmatch(r"Bearer [\w-]{24,64}",auth):
            abort(401)
        key=digest(auth[7:])
        now=time.time()
        with closing(connect()) as db,db:
            row=db.execute("""SELECT users.id,paused,pair_hash,pair_until,device_hash,synced
                FROM users JOIN local_sync ON users.id=local_sync.u
                WHERE tg=? AND session IS NULL""",(str(data["tg"]),)).fetchone()
            if not row:
                abort(401)
            uid,paused,pair,until,device,last=row
            if set(data)=={"tg","device_hash"}:
                if not pair or until<=now or not hmac.compare_digest(pair,key):
                    abort(401)
                if not isinstance(data["device_hash"],str) or not re.fullmatch("[a-f0-9]{64}",data["device_hash"]):
                    abort(400)
                db.execute("""UPDATE local_sync SET pair_hash=NULL,pair_until=NULL,
                           device_hash=?,status='waiting',synced=NULL WHERE u=?""",(data["device_hash"],uid))
                return jsonify(ok=True)
            if not device or not hmac.compare_digest(device,key):
                abort(401)
            if paused:
                return jsonify(paused=True)
            if set(data)=={"tg","expired"} and data["expired"] is True:
                db.execute("UPDATE local_sync SET status='expired',device_hash=NULL WHERE u=?",(uid,))
                return jsonify(ok=True)
            if set(data)!={"tg","snapshot"} or not valid_snapshot(data["snapshot"]):
                abort(400)
            if last and now-last<60:
                abort(429)
            bot_factory(db).apply_snapshot(uid,data["snapshot"],now)
            db.execute("UPDATE local_sync SET synced=?,status='ok' WHERE u=?",(now,uid))
            return jsonify(ok=True)
