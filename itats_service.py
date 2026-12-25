from datetime import datetime, timedelta, timezone
import requests
import subprocess
import json
import re
import shutil
from typing import Optional, Tuple, List, Dict
from bs4 import BeautifulSoup

CURL_BIN = "curl.exe" if shutil.which("curl.exe") else "curl"

SESSION_COOKIE_NAME = "classroomitats_session"
BASE_URL = "https://classroom.itats.ac.id"
ENDPOINT_TUGAS = f"{BASE_URL}/mahasiswa/getTugasBelumSelesai"
ENDPOINT_HOME = f"{BASE_URL}/mahasiswa/home"

DEFAULT_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:157.0) Gecko/20100101 Firefox/157.0"

def clean_cookie_val(val: str) -> str:
    if not val:
        return ""
    # Hapus karakter escaping Windows CMD (^%^3D -> %3D)
    val = val.replace("^%^3D", "%3D").replace("^", "").strip().strip('"').strip("'")
    return val

def parse_curl_command(text: str) -> Dict[str, str]:
    """
    Mengekstrak cookies dan User-Agent dari teks cURL yang di-paste user.
    """
    result = {
        "session": "",
        "xsrf": "",
        "cf_clearance": "",
        "user_agent": DEFAULT_USER_AGENT
    }

    # Cari classroom_itats_session
    m_session = re.search(r'classroom_itats_session=([^;\"\'\s]+)', text)
    if m_session:
        result["session"] = clean_cookie_val(m_session.group(1))

    # Cari XSRF-TOKEN
    m_xsrf = re.search(r'XSRF-TOKEN=([^;\"\'\s]+)', text)
    if m_xsrf:
        result["xsrf"] = clean_cookie_val(m_xsrf.group(1))

    # Cari cf_clearance
    m_cf = re.search(r'cf_clearance=([^;\"\'\s]+)', text)
    if m_cf:
        result["cf_clearance"] = clean_cookie_val(m_cf.group(1))

    # Cari User-Agent
    m_ua = re.search(r'User-Agent:\s*([^\"\'\r\n]+)', text, re.IGNORECASE)
    if m_ua:
        result["user_agent"] = m_ua.group(1).replace("^", "").strip()

    return result

def check_tasks(session: str, xsrf: str = "", cf_clearance: str = "", user_agent: str = DEFAULT_USER_AGENT) -> Tuple[Optional[int], str, str, bool]:
    """
    Mengecek jumlah tugas belum selesai via endpoint API.
    Return: (count, new_session, new_xsrf, is_expired)
    """
    if not session:
        return None, "", "", True

    cookie_list = [f"{SESSION_COOKIE_NAME}={session}"]
    if xsrf:
        cookie_list.append(f"XSRF-TOKEN={xsrf}")
    if cf_clearance:
        cookie_list.append(f"cf_clearance={cf_clearance}")
    cookie_str = "; ".join(cookie_list)

    cmd = [
        CURL_BIN, "-s", "-i",
        "-H", f"User-Agent: {user_agent or DEFAULT_USER_AGENT}",
        "-H", "x-requested-with: XMLHttpRequest",
        "-H", "Accept: application/json, text/javascript, */*; q=0.01",
        "-H", f"Referer: {ENDPOINT_HOME}",
        "-b", cookie_str,
        ENDPOINT_TUGAS
    ]

    try:
        if not shutil.which(CURL_BIN):
            response = requests.get(ENDPOINT_TUGAS, headers={
                "User-Agent": user_agent or DEFAULT_USER_AGENT, "Cookie": cookie_str,
                "X-Requested-With": "XMLHttpRequest", "Referer": ENDPOINT_HOME,
                "Accept": "application/json"}, timeout=12, allow_redirects=False)
            if response.is_redirect or response.status_code in (401, 419):
                return None, "", "", True
            response.raise_for_status()
            return (response.json()["count"], response.cookies.get(SESSION_COOKIE_NAME, ""),
                    response.cookies.get("XSRF-TOKEN", ""), False)
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=15)
        raw = proc.stdout

        if "login" in raw or "Redirecting" in raw:
            return None, "", "", True

        parts = re.split(r'\r?\n\r?\n', raw)
        header_text = parts[0] if len(parts) > 0 else ""
        body_text = parts[-1].strip() if len(parts) > 1 else raw.strip()

        # Ekstrak auto keep-alive cookies
        new_cookies = dict(re.findall(r'Set-Cookie:\s*([^=]+)=([^;]+)', header_text, re.IGNORECASE))
        new_session = new_cookies.get(SESSION_COOKIE_NAME, "")
        new_xsrf = new_cookies.get("XSRF-TOKEN", "")

        data = json.loads(body_text)
        count = data.get("count", 0)
        return count, new_session, new_xsrf, False
    except Exception:
        print("Gagal membaca tugas")
        return None, "", "", False

def check_presensi(session: str, xsrf: str = "", cf_clearance: str = "", user_agent: str = DEFAULT_USER_AGENT) -> Tuple[Optional[List[Dict]], bool]:
    """
    Mengecek presensi kuliah yang sedang dibuka di Classroom ITATS.
    Return: (list_of_presensi, is_expired)
    """
    if not session:
        return None, True

    cookie_list = [f"{SESSION_COOKIE_NAME}={session}"]
    if xsrf:
        cookie_list.append(f"XSRF-TOKEN={xsrf}")
    if cf_clearance:
        cookie_list.append(f"cf_clearance={cf_clearance}")
    cookie_str = "; ".join(cookie_list)

    cmd = [
        CURL_BIN, "-s",
        "-H", f"User-Agent: {user_agent or DEFAULT_USER_AGENT}",
        "-H", f"Referer: {BASE_URL}/login",
        "-b", cookie_str,
        ENDPOINT_HOME
    ]

    try:
        if not shutil.which(CURL_BIN):
            response = requests.get(ENDPOINT_HOME, headers={
                "User-Agent": user_agent or DEFAULT_USER_AGENT, "Cookie": cookie_str,
                "Referer": BASE_URL + "/login"}, timeout=12, allow_redirects=False)
            if response.is_redirect or response.status_code in (401, 419):
                return None, True
            response.raise_for_status()
            html = response.text
        else:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=15)
            html = proc.stdout

        if "login" in html or "Redirecting" in html:
            return None, True

        soup = BeautifulSoup(html, "html.parser")
        cols = soup.find_all("div", class_="student-activity-column")
        if len(cols) < 2:
            return None, False

        presensi_col = cols[1]
        cards = presensi_col.find_all("div", class_="activity-item-card")
        hasil = []
        for card in cards:
            text = card.get_text(separator=" ", strip=True)
            h6 = card.find("h6")
            mk = h6.get_text(strip=True) if h6 else "Kuliah"
            sudah_hadir = "Sudah Hadir" in text or "Presensi Tercatat" in text
            batas = attendance_deadline(text)

            hasil.append({
                "mata_kuliah": mk,
                "sudah_hadir": sudah_hadir,
                "batas": batas
            })
        return hasil, False
    except Exception:
        print("Gagal membaca presensi")
        return None, False


WIB = timezone(timedelta(hours=7))
TASK_PAGE = BASE_URL + "/mahasiswa/list-tugas"


def attendance_deadline(text, now=None):
    now = now or datetime.now(WIB)
    match = re.search(r"Batas\s*:\s*([01]?\d|2[0-3]):([0-5]\d)\s*(?:WIB)?\s*(?:\(([^)]*)\))?", text, re.I)
    if not match:
        return "belum tersedia"
    hour, minute, left = match.groups()
    deadline = now.replace(hour=int(hour), minute=int(minute), second=0, microsecond=0)
    units = {"hari": 1440, "jam": 60, "menit": 1, "detik": 1/60}
    parts = re.findall(r"(\d+)\s*(hari|jam|menit|detik)", (left or "").lower())
    if parts:
        target = now + timedelta(minutes=sum(int(n)*units[u] for n,u in parts))
        if parts[-1][1] == "hari":
            if deadline < now.replace(second=0, microsecond=0):
                deadline += timedelta(days=1)
            deadline += timedelta(days=int(parts[0][0]))
        else:
            deadline += timedelta(days=round((target-deadline).total_seconds()/86400))
    elif left and "besok" in left.lower():
        deadline += timedelta(days=1)
    elif not left and deadline < now.replace(second=0, microsecond=0):
        return deadline.strftime("%H:%M WIB (tanggal belum tersedia)")
    return deadline.strftime("%d-%m-%Y, %H:%M WIB")


def parse_task_deadlines(html, now=None):
    now = now or datetime.now(WIB)
    rows = []
    for row in BeautifulSoup(html, "html.parser").select("#table_id tbody tr"):
        cells = row.find_all("td")
        if len(cells) < 7:
            continue
        status = cells[3].get_text(" ", strip=True).lower()
        if "belum" not in status or "lewat tenggat" in status:
            continue
        try:
            due = datetime.fromisoformat(cells[6].get_text(strip=True))
            due = due.astimezone(WIB) if due.tzinfo else due.replace(tzinfo=WIB)
        except ValueError:
            continue
        if due < now:
            continue
        course = cells[1].get_text(" ", strip=True).split("Kelas:")[0].strip()
        title = cells[2].get_text(" ", strip=True).split("Minggu ke-")[0].strip()
        label = re.sub(r"[*_`\[]", "", f"{course} - {title}")[:100]
        rows.append((due, label))
    return sorted(rows)


def task_deadlines(count, session, xsrf="", cf="", ua="", tasks=None):
    cookies = {SESSION_COOKIE_NAME: session, "XSRF-TOKEN": xsrf, "cf_clearance": cf}
    headers = {"User-Agent": ua or DEFAULT_USER_AGENT, "Referer": ENDPOINT_HOME,
               "Cookie": "; ".join(f"{k}={v}" for k,v in cookies.items() if v)}
    rows = []
    try:
        response = requests.get(TASK_PAGE, headers=headers, timeout=8, allow_redirects=False)
        if response.status_code == 200:
            rows = parse_task_deadlines(response.text)
            if tasks is not None:
                from whatsapp import parse_tasks
                try:
                    tasks.extend(parse_tasks(response.text)[:300])
                except (ValueError,OverflowError):
                    pass
    except requests.RequestException:
        pass
    lines = [f"• {label}\n  Batas upload: `{due:%d-%m-%Y, %H:%M} WIB`" for due,label in rows[:8]]
    if len(lines) < count:
        lines.append(f"[Lihat batas tugas lainnya]({TASK_PAGE})" if lines else
                     f"Batas belum terbaca. [Cek daftar tugas]({TASK_PAGE})")
    return "\n".join(lines)
