"""Private ITATS session on this device. Only normalized records go to v2."""
import hashlib
import os
import re
import secrets
import time
from getpass import getpass
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from dotenv import dotenv_values
import itats_service as service
from whatsapp import parse_tasks

BASE=Path(__file__).resolve().parent
SYNC="https://itats-reminder-v2.vercel.app/hooks/classroom"


class Expired(Exception):
    pass


def campus(env):
    client=requests.Session()
    client.trust_env=False
    for key,name in [("CLASSROOM_SESSION",service.SESSION_COOKIE_NAME),("XSRF_TOKEN","XSRF-TOKEN")]:
        value=env.get(key)
        if value:
            if re.search(r"[;\s\x00-\x1f]",value):
                raise ValueError()
            client.cookies.set(name,value,domain="classroom.itats.ac.id",path="/")
    return client


def read_snapshot(client):
    def get(url,ajax=False):
        headers={"X-Requested-With":"XMLHttpRequest","Accept":"application/json"} if ajax else {}
        r=client.get(url,headers=headers,timeout=15,allow_redirects=False)
        if r.status_code in (401,419) or (r.is_redirect and "login" in r.headers.get("Location","").lower()):
            raise Expired()
        if r.status_code!=200:
            raise ValueError()
        return r
    data=get(service.ENDPOINT_TUGAS,True).json()
    if not isinstance(data,dict) or type(data.get("count")) is not int or data["count"]<0:
        raise ValueError()
    page=get(service.TASK_PAGE).text
    tasks=parse_tasks(page)
    if data["count"] and not any(not t["submitted"] for t in tasks):
        raise ValueError()
    for task in tasks:
        task["name"]=task["name"][:220]
    cols=BeautifulSoup(get(service.ENDPOINT_HOME).text,"html.parser").select("div.student-activity-column")
    attendance=None
    if len(cols)>=2:
        attendance=[]
        for card in cols[1].select("div.activity-item-card"):
            text=card.get_text(" ",strip=True)
            title=card.find("h6")
            attendance.append(dict(mata_kuliah=title.get_text(strip=True)[:150] if title else "Kuliah",
                sudah_hadir="Sudah Hadir" in text or "Presensi Tercatat" in text,
                batas=service.attendance_deadline(text)))
    return {"tasks":tasks,"attendance":attendance}


def post(tg,key,**data):
    # Never reuse the Classroom session for the reminder service.
    with requests.Session() as outbound:
        outbound.trust_env=False
        r=outbound.post(SYNC,headers={"Authorization":"Bearer "+key},json=dict(tg=tg,**data),
                        allow_redirects=False,timeout=30)
        if r.status_code==401:
            raise PermissionError()
        if r.status_code==429:
            return "Tunggu satu menit untuk pembaruan berikutnya."
        if r.status_code!=200:
            raise ValueError()
        result=r.json()
        if result.get("paused"):
            return "Pengingat dijeda. Ketik /resume di Telegram."
        if result.get("ok") is not True:
            raise ValueError()
        return "Sinkronisasi berhasil."


def main():
    env=dotenv_values(BASE/".env",interpolate=False)
    tg=env.get("TELEGRAM_CHAT_ID","")
    if not re.fullmatch(r"[1-9]\d{0,18}",tg or "") or not env.get("CLASSROOM_SESSION"):
        print("Periksa TELEGRAM_CHAT_ID dan CLASSROOM_SESSION milikmu di .env lokal.")
        return
    keyfile=BASE/(".env.device-"+tg)
    key=keyfile.read_text().strip() if keyfile.exists() else None
    print("Memeriksa sesi pribadi di Classroom ITATS...")
    with campus(env) as client:
        while True:
            try:
                snapshot=read_snapshot(client)
                if not key:
                    print("Sesi valid. Ketik /hubungkan di Telegram. Kode hanya untuk perangkat ini.")
                    code=getpass("Kode sekali pakai (input disembunyikan): ").strip()
                    if not re.fullmatch(r"[\w-]{24}",code):
                        print("Format kode salah.")
                        return
                    newkey=secrets.token_urlsafe(32)
                    post(tg,code,device_hash=hashlib.sha256(newkey.encode()).hexdigest())
                    with os.fdopen(os.open(keyfile,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),"w") as f:
                        f.write(newkey)
                    key=newkey
                print(post(tg,key,snapshot=snapshot),time.strftime("%H:%M"))
            except Expired:
                if key:
                    try:
                        post(tg,key,expired=True)
                    finally:
                        keyfile.unlink(missing_ok=True)
                print("Sesi berakhir. Perbarui sesi lokal dan ulangi /hubungkan.")
                return
            except PermissionError:
                if key:
                    keyfile.unlink(missing_ok=True)
                print("Kode atau perangkat tidak berlaku. Ulangi /hubungkan lalu buka kembali penghubung.")
                return
            except (requests.RequestException,ValueError):
                print("Data belum bisa dibaca atau disinkronkan. Cek internet dan sesi ITATS.")
                if not key:
                    return
            print("Jangan tutup jendela ini. Pemeriksaan berikutnya dalam 5 menit. Ctrl+C untuk berhenti.")
            time.sleep(300)


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Penghubung berhenti.")
    except Exception:
        print("Penghubung gagal. Periksa konfigurasi lokal dan koneksi.")
