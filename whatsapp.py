"""Classroom adapter for the persistent Baileys worker. No global login."""
import hashlib
import re
from datetime import datetime

from bs4 import BeautifulSoup
import requests
import itats_service as service


def parse_tasks(html):
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table#table_id")
    candidates = []
    for candidate in soup.select("table"):
        heads = [re.sub(r"\s+", "", cell.get_text()).lower()
                 for cell in candidate.select("tr:first-child th")]
        if {"matakuliah", "judultugas", "status"}.issubset(heads):
            candidates.append((candidate,heads))
    course, title, state, deadline = 1, 2, 3, 6
    if len(candidates)==1:
        table, heads = candidates[0]
        course, title, state = (heads.index(k) for k in ("matakuliah","judultugas","status"))
        due_cols = [i for i,h in enumerate(heads) if "terlambat" not in h and
                    h.startswith(("tenggat","deadline","bataspengumpulan","batasupload","batasakhir"))]
        if len(due_cols)==1:
            deadline=due_cols[0]
        elif len(due_cols)>1 or len(heads)<=6 or not heads[5].startswith("batasketerlambatan"):
            raise ValueError("Kolom tenggat tidak jelas")
    if table is None:
        raise ValueError("Tabel tugas belum tersedia")
    tasks = []
    for row in table.find_all("tr"):
        cells = row.find_all("td",recursive=False)
        if len(cells) <= max(course,title,state,deadline):
            continue
        status = cells[state].get_text(" ", strip=True).lower()
        done = "belum" not in status and ("sudah" in status or "terkumpul" in status or "dikumpulkan" in status)
        if not done and "belum" not in status:
            continue
        match = re.search(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?",cells[deadline].get_text(" ",strip=True))
        if not match:
            continue
        try:
            due = datetime.fromisoformat(match.group())
        except ValueError:
            continue
        if due.tzinfo is None:
            due = due.replace(tzinfo=service.WIB)
        name = " - ".join(cells[i].get_text(" ", strip=True) for i in (course, title))
        identity = row.get("data-id") or name
        key = hashlib.sha256(identity.encode()).hexdigest()[:12]
        tasks.append(dict(id=key, name=name[:220], due=int(due.timestamp()), submitted=done))
    if not tasks:
        print("Task list table rows", len(table.select("tr td:nth-of-type(4)")))
    return tasks


def fetch(uid, secret):
    from v2.core import Expired
    session = secret["session_cookie"]
    xsrf = secret.get("xsrf_token") or ""
    cf = secret.get("cf_clearance") or ""
    agent = secret.get("user_agent") or service.DEFAULT_USER_AGENT
    count, fresh, token, expired = service.check_tasks(session, xsrf, cf, agent)
    if expired:
        raise Expired()
    if count is None:
        raise ConnectionError()
    session, xsrf = fresh or session, token or xsrf
    result = {"tasks": [], "attendance": None}
    if fresh or token:
        result["refresh"] = dict(secret, session_cookie=session, xsrf_token=xsrf)
    cookies = {service.SESSION_COOKIE_NAME: session, "XSRF-TOKEN": xsrf, "cf_clearance": cf}
    try:
        response = requests.get(service.TASK_PAGE, cookies={k:v for k,v in cookies.items() if v},
                                headers={"User-Agent": agent, "Referer": service.ENDPOINT_HOME},
                                timeout=8, allow_redirects=False)
        if response.status_code == 200:
            result["tasks"] = parse_tasks(response.text)
    except (requests.RequestException, ValueError):
        print("Daftar tugas belum terbaca.")
    result["attendance"], _ = service.check_presensi(session, xsrf, cf, agent)
    return result
