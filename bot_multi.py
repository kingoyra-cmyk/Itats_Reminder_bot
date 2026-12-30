import os
import sys
import time
import threading
from datetime import datetime, timedelta, timezone
import requests
from dotenv import load_dotenv

import database
import itats_service
from task_notice import task_notice
from fuzzy import baca_jam, beban_tugas, urgensi

# UTF-8 support on Windows CMD
if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

# Load environment
load_dotenv()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHECK_INTERVAL_MINUTES = int(os.getenv("CHECK_INTERVAL_MINUTES", "15"))

if not TELEGRAM_BOT_TOKEN and os.getenv("VERCEL_ENV") != "preview":
    print("[X] ERROR: TELEGRAM_BOT_TOKEN belum diatur di .env!")
    sys.exit(1)

TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
ADMIN_CHAT_ID = int(os.getenv("TELEGRAM_CHAT_ID", "0").strip() or "0")

# Cache pengingat presensi agar tidak spam dalam 1 hari
notified_presensi = set()
last_known_task_count = None

def is_super_admin(chat_id: int) -> bool:
    """Super Admin: hanya pemilik bot berdasarkan .env (full access)"""
    return chat_id == ADMIN_CHAT_ID

def is_admin(chat_id: int) -> bool:
    """Admin: Super Admin ATAU co-admin yang dipromote via /promote"""
    if chat_id == ADMIN_CHAT_ID:
        return True
    user = database.get_user(chat_id)
    return user is not None and user.get("role") in ("admin", "co-admin")

def send_message(chat_id: int, text: str, parse_mode: str = "Markdown", disable_preview: bool = True) -> bool:
    url = f"{TELEGRAM_API_URL}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": disable_preview
    }
    return deliver(payload)


def deliver(payload):
    if not TELEGRAM_BOT_TOKEN:
        return False
    url = TELEGRAM_API_URL + "/sendMessage"
    try:
        res = requests.post(url, json=payload, timeout=10)
        return res.status_code == 200
    except Exception as e:
        print("[!] Telegram gagal dihubungi")
        return False


def delete_message(chat_id: int, message_id) -> bool:
    if not message_id or not TELEGRAM_BOT_TOKEN:
        return False
    url = TELEGRAM_API_URL + "/deleteMessage"
    try:
        res = requests.post(url, json={"chat_id": chat_id, "message_id": message_id}, timeout=10)
        return res.status_code == 200
    except Exception:
        return False

def handle_start(chat_id: int, user_name: str, username: str):
    database.register_subscriber(chat_id, user_name, username, personal=True)
    text = (
        "Selamat datang di ITATS Reminder!\nTugas dan presensi hanya dari sesi Classroom milikmu.\n"
        "/cek - Lihat tugas dan presensi\n"
        "/status - Lihat status koneksi\n"
        "/hubungkan - Pilih mode akun pribadi\n"
        "/pause - Jeda pengingat\n"
        "/resume - Lanjutkan pengingat\n"
        "/logout - Berhenti berlangganan\n"
        "/fuzzy 5 6 - Simulasi urgensi"
    )
    send_message(chat_id, text, parse_mode="")


def handle_hubungkan(chat_id: int):
    user = database.get_user(chat_id)
    if user and user.get("session_cookie"):
        send_message(
            chat_id,
            "Akun Classroom pribadi sudah terhubung. Gunakan /cek untuk memeriksa status tugas & presensi, "
            "atau langsung tempel cURL/cookie baru jika ingin memperbarui sesi.",
            parse_mode="",
        )
        return
    guide = (
        "💻 <b>Hubungkan Akun Classroom (Copy cURL — Mandiri)</b>\n\n"
        "1. Buka browser (Chrome / Edge / Firefox) di laptop/PC dan pastikan sudah login ke "
        "<a href=\"https://classroom.itats.ac.id/mahasiswa/home\">classroom.itats.ac.id/mahasiswa/home</a>.\n"
        "2. Tekan tombol <b>F12</b> di keyboard (atau klik kanan di mana saja ➡️ pilih <b>Inspect</b>).\n"
        "3. Klik tab <b>Network</b> pada panel inspect yang muncul.\n"
        "4. Muat ulang halaman dengan menekan <b>F5</b> (Refresh).\n"
        "5. Pada kolom pencarian atau daftar nama request, cari dan klik kanan pada request bernama <code>home</code>.\n"
        "6. Pilih <b>Copy ➡️ Copy as cURL</b> (bisa pilih <code>Copy as cURL (bash)</code> atau <code>Copy as cURL (cmd)</code>).\n"
        "7. <b>Paste (tempelkan)</b> teks panjang cURL tersebut langsung ke chat bot ini dan kirim!\n"
        "   <i>(Atau tempel langsung teks cookie yang berisi <code>classroomitats_session=...</code>)</i>\n"
        "8. Bot akan otomatis mengekstrak cookie sesi, memverifikasinya, dan mengaktifkan pemantauan khusus untuk akunmu."
    )
    if not send_message(chat_id, guide, parse_mode="HTML"):
        send_message(chat_id, guide, parse_mode="")


def handle_curl_message(chat_id: int, user_name: str = "Teman", username: str = "", text: str = "", message_id=None):
    # Hapus pesan berisi cookie/cURL agar tidak menumpuk di riwayat chat (best-effort)
    deleted = delete_message(chat_id, message_id)

    parsed = itats_service.parse_curl_command(text)
    session = parsed.get("session", "").strip()
    xsrf = parsed.get("xsrf", "").strip()
    cf_clearance = parsed.get("cf_clearance", "").strip()
    user_agent = parsed.get("user_agent", "") or itats_service.DEFAULT_USER_AGENT

    if not session:
        send_message(
            chat_id,
            "⚠️ Cookie <code>classroomitats_session</code> tidak ditemukan di teks yang kamu kirim.\n\n"
            "Pastikan kamu menyalin request <code>home</code> lewat <b>Copy ➡️ Copy as cURL</b> "
            "(atau tempel cookie yang berisi <code>classroomitats_session=...</code>), lalu kirim lagi.\n"
            "Ketik /hubungkan untuk melihat langkah lengkapnya.",
            parse_mode="HTML",
        )
        return

    count, new_sess, new_xsrf, is_expired = itats_service.check_tasks(
        session, xsrf, cf_clearance, user_agent
    )

    if is_expired:
        send_message(
            chat_id,
            "⚠️ Cookie sesi tidak valid atau sudah kedaluwarsa.\n"
            "Silakan refresh halaman Classroom (<b>F5</b>), ulangi <b>Copy as cURL</b> pada request <code>home</code>, "
            "lalu tempel lagi ke chat ini.",
            parse_mode="HTML",
        )
        return

    if not isinstance(count, int) or count < 0:
        send_message(
            chat_id,
            "⚠️ Gagal memverifikasi sesi ke server Classroom ITATS saat ini. Silakan coba kirim ulang beberapa saat lagi.",
            parse_mode="",
        )
        return

    final_sess = new_sess or session
    final_xsrf = new_xsrf or xsrf

    existing = database.get_user(chat_id)
    if chat_id == ADMIN_CHAT_ID:
        role = "admin"
    elif existing and existing.get("role") in ("admin", "co-admin"):
        role = existing["role"]
    else:
        role = "custom"

    database.save_or_update_user(
        chat_id, user_name, username, final_sess, final_xsrf, cf_clearance, user_agent, role=role
    )
    database.update_last_task_count(chat_id, count)

    cleanup_note = (
        "\n🔒 Pesan berisi cookie sudah otomatis dihapus dari chat."
        if deleted
        else "\n🔒 Demi keamanan, hapus pesan berisi cookie yang tadi kamu kirim."
    )
    send_message(
        chat_id,
        f"✅ *Akun Classroom berhasil terhubung!*\n\n"
        f"📚 Tugas belum selesai saat ini: *{count} tugas*\n"
        f"Ketik /cek untuk melihat detail tugas & presensi."
        f"{cleanup_note}",
    )


def handle_fuzzy(chat_id: int, text: str):
    try:
        _, tugas, jam = text.split()
        jumlah = int(tugas)
        hasil = urgensi(jumlah, baca_jam(jam))
    except ValueError:
        send_message(chat_id, "Contoh simulasi: /fuzzy 5 6 untuk 5 tugas dan sisa 6 jam.")
        return
    send_message(chat_id, f"*Simulasi* • {jumlah} tugas\n{hasil}")


def handle_cek(chat_id: int, text: str = "/cek"):
    args = text.split()[1:]
    try:
        jam = baca_jam(" ".join(args)) if args else None
    except ValueError:
        send_message(chat_id, "Gunakan /cek atau /cek 6 jika deadline terdekat 6 jam lagi.")
        return
    user = database.get_user(chat_id)
    target = user
    if user and not user.get("session_cookie") and user.get("account_mode")=="shared":
        target=database.get_admin_user()
    if not target or not target.get("session_cookie"):
        return send_message(chat_id,"Sesi Classroom belum tersedia. Periksa /status.")

    # 1. Cek Tugas
    count, new_sess, new_xsrf, is_expired = itats_service.check_tasks(
        target["session_cookie"],
        target.get("xsrf_token", ""),
        target.get("cf_clearance", ""),
        target.get("user_agent", "")
    )

    if is_expired:
        send_message(chat_id, "⚠️ Sesi pemantau Classroom kedaluwarsa. Admin perlu memperbarui sesi.")
        return

    if new_sess:
        database.update_user_cookies(target["chat_id"], new_sess, new_xsrf)

    # 2. Cek Presensi
    presensi_list, p_expired = itats_service.check_presensi(
        new_sess or target["session_cookie"],
        new_xsrf or target.get("xsrf_token", ""),
        target.get("cf_clearance", ""),
        target.get("user_agent", "")
    )

    waktu_str = datetime.now(timezone(timedelta(hours=7))).strftime("%d-%m-%Y, %H:%M WIB")
    
    # Format Tugas
    if not isinstance(count, int) or count < 0:
        tugas_str = "Jumlah tugas belum bisa diambil."
    elif count == 0:
        tugas_str = "0 tugas (Semua beres! 🎉)"
    else:
        tasks = []
        itats_service.task_deadlines(
            count, new_sess or target["session_cookie"], new_xsrf or target.get("xsrf_token"),
            target.get("cf_clearance"), target.get("user_agent"), tasks=tasks
        )
        rows = [(due.timestamp(), label) for due,label in itats_service.pending_deadlines(tasks)]
        tugas_str = task_notice(count, rows).split("\n", 1)[1]
        tugas_str += "\n\n" + (urgensi(count, jam) if jam is not None else beban_tugas(count))

    if p_expired or presensi_list is None:
        presensi_str = "Presensi belum bisa dicek."
    else:
        pending = [
            f"• *{p['mata_kuliah']}* — batas `{p['batas']}`"
            for p in presensi_list if not p["sudah_hadir"]
        ]
        presensi_str = ("📝 *Belum presensi*\n" + "\n".join(pending)
                        if pending else "Tidak ada presensi yang perlu diisi.")

    hasil_text = (
        f"📋 *STATUS CLASSROOM ITATS HARI INI*\n"
        f"⏰ _Dicek pada: {waktu_str}_\n\n"
        f"📚 *Status Tugas*\n"
        f"{tugas_str}\n\n"
        f"{presensi_str}\n\n"
        f"🔗 [Buka Classroom ITATS](https://classroom.itats.ac.id/mahasiswa/home)"
    )
    if not send_message(chat_id, hasil_text):
        send_message(chat_id, hasil_text[:4000], "")

def handle_status(chat_id: int):
    user = database.get_user(chat_id)
    if not user:
        send_message(chat_id, "⚠️ Kamu belum terdaftar. Ketik **/start** untuk mulai.")
        return

    status_aktif = "🟢 Aktif Menerima Notifikasi" if user.get("is_active") else "🟡 Dijeda (Paused)"
    
    role = user.get("role", "subscriber")
    if not user.get("session_cookie"):
        send_message(chat_id, "Mode: Akun pribadi\nKoneksi Classroom: Belum terhubung\nPengingat kelas utama: Tidak aktif\nGunakan /hubungkan untuk informasi.", parse_mode="")
        return
    if role == "admin":
        role_info = "👑 Admin Pemantau Kelas"
    elif role == "custom" or (role != "admin" and user.get("session_cookie")):
        role_info = "🔗 Akun Pribadi (Beda Prodi)"
    else:
        role_info = "👥 Subscriber Kelas (Tanpa Login)"

    text = (
        f"⚙️ *STATUS LANGGANAN KAMU*\n\n"
        f"👤 Nama: *{user.get('name', '-')}*\n"
        f"🆔 Chat ID: `{chat_id}`\n"
        f"📋 Mode: *{role_info}*\n"
        f"📡 Status: *{status_aktif}*\n"
        f"⏱️ Interval Pengecekan: *Setiap {CHECK_INTERVAL_MINUTES} menit*\n\n"
        f"• Ketik **/pause** untuk jeda notifikasi\n"
        f"• Ketik **/resume** untuk mengaktifkan kembali"
    )
    send_message(chat_id, text)

def handle_pause(chat_id: int):
    database.set_user_status(chat_id, False)
    send_message(chat_id, "⏸️ *Notifikasi Pengingat Dijeda.*\nKamu tidak akan menerima pesan berkala. Ketik **/resume** jika ingin mengaktifkan kembali.")

def handle_resume(chat_id: int):
    user = database.get_user(chat_id)
    if user and not user.get("session_cookie"):
        handle_hubungkan(chat_id)
        return
    database.set_user_status(chat_id, True)
    send_message(chat_id, "▶️ *Notifikasi Pengingat Diaktifkan Kembali!*\nKamu akan otomatis menerima pesan pengingat presensi dan tugas.")

def handle_logout(chat_id: int):
    database.delete_user(chat_id)
    send_message(chat_id, "👋 *Kamu Berhasil Berhenti Berlangganan.*\nJika ingin mengaktifkan notifikasi kembali sewaktu-waktu, cukup ketik **/start** kapan saja!")

# ─────────────────────────────────────────────
#   PANEL ADMIN (Hanya bisa diakses oleh Admin)
# ─────────────────────────────────────────────

def handle_admin_panel(chat_id: int):
    """Menampilkan daftar perintah eksklusif admin"""
    is_super = is_super_admin(chat_id)
    text = (
        f"👑 *PANEL ADMIN — BOT PENGINGAT ITATS*\n\n"
        f"📋 *Data & Monitoring:*\n"
        f"• /daftar — Lihat semua pengguna terdaftar\n"
        f"• /sesi — Cek status sesi Classroom aktif\n\n"
        f"📣 *Komunikasi:*\n"
        f"• /broadcast `<pesan>` — Kirim pesan ke semua subscriber\n\n"
        f"🚫 *Manajemen Pengguna:*\n"
        f"• /kick `<chat_id>` — Hapus pengguna dari bot\n"
        f"• /promote `<chat_id>` — Jadikan pengguna sebagai Co-Admin\n"
        f"• /demote `<chat_id>` — Turunkan Co-Admin kembali ke subscriber\n\n"
        f"⚙️ *Sistem:*\n"
        f"• /admin — Tampilkan panel ini\n"
    )
    if not is_super:
        text += "\n_ℹ️ Kamu adalah Co-Admin. Perintah /broadcast, /kick, /promote, /demote hanya bisa dipakai oleh Super Admin._"
    send_message(chat_id, text)

def handle_admin_daftar(chat_id: int):
    """Menampilkan daftar semua pengguna terdaftar"""
    users = database.get_all_subscribers()
    if not users:
        send_message(chat_id, "📭 Belum ada pengguna terdaftar.")
        return

    lines = [f"📋 *DAFTAR PENGGUNA TERDAFTAR ({len(users)} orang)*\n"]
    for i, u in enumerate(users, 1):
        role = u.get("role", "subscriber")
        if role == "admin":
            icon = "👑"
            mode = "Admin"
        elif u.get("session_cookie"):
            icon = "🔗"
            mode = "Akun Pribadi"
        else:
            icon = "👥"
            mode = "Subscriber"
        status = "🟢" if u.get("is_active") else "🔴"
        uname = f"@{u['username']}" if u.get("username") else "tanpa username"
        lines.append(f"{i}. {icon} *{u.get('name', '-')}* ({uname})\n   {status} {mode} | ID: `{u['chat_id']}`")

    send_message(chat_id, "\n".join(lines))

def handle_admin_broadcast(chat_id: int, pesan: str):
    """Broadcast pesan custom ke semua subscriber"""
    if not pesan.strip():
        send_message(chat_id, "⚠️ Format salah. Gunakan: /broadcast pesan kamu di sini")
        return

    from concurrent.futures import ThreadPoolExecutor
    ids = [u["chat_id"] for u in database.get_all_subscribers() if u["chat_id"] != chat_id]
    channel = os.getenv("TELEGRAM_CHANNEL_ID")
    if channel:
        ids.append(channel)
    message = "Pengumuman admin\n\n" + pesan
    with ThreadPoolExecutor(max_workers=6) as pool:
        tg = [pool.submit(send_message, uid, message, "") for uid in ids]
    send_message(chat_id, f"Broadcast untuk {len(ids)} pengguna. Telegram berhasil {sum(bool(f.result()) for f in tg)}.",
                 parse_mode="")

def handle_admin_kick(chat_id: int, target_id_str: str):
    """Hapus pengguna dari bot berdasarkan chat_id"""
    if not target_id_str.strip().isdigit():
        send_message(chat_id, "⚠️ Format salah. Gunakan: /kick 123456789")
        return

    target_id = int(target_id_str.strip())
    if target_id == ADMIN_CHAT_ID:
        send_message(chat_id, "❌ Tidak bisa menghapus akun admin sendiri!")
        return

    user = database.get_user(target_id)
    if not user:
        send_message(chat_id, f"⚠️ Pengguna dengan ID `{target_id}` tidak ditemukan.")
        return

    nama = user.get("name", str(target_id))
    database.delete_user(target_id)
    send_message(target_id, "ℹ️ Kamu telah dihapus dari daftar penerima notifikasi bot oleh admin. Ketik /start jika ingin mendaftar kembali.")
    send_message(chat_id, f"✅ Pengguna *{nama}* (ID: `{target_id}`) berhasil dihapus dari bot.")

def handle_admin_sesi(chat_id: int):
    """Menampilkan status sesi Classroom aktif"""
    admin = database.get_admin_user()
    if not admin or not admin.get("session_cookie"):
        send_message(
            chat_id,
            "❌ *Tidak ada sesi Classroom aktif!*\n"
            "Jalankan `login_otomatis.bat` untuk memperbarui sesi."
        )
        return

    custom_users = database.get_all_active_users_with_cookie()
    non_admin = [u for u in custom_users if u["chat_id"] != admin["chat_id"]]

    updated = admin.get("updated_at", "-")
    text = (
        f"🔑 *STATUS SESI CLASSROOM AKTIF*\n\n"
        f"👑 *Admin (Sesi Utama):*\n"
        f"   Nama: *{admin.get('name', '-')}*\n"
        f"   Terakhir diperbarui: `{updated}`\n\n"
    )
    if non_admin:
        text += f"🔗 *Akun Pribadi Terhubung ({len(non_admin)} akun):*\n"
        for u in non_admin:
            text += f"   • *{u.get('name', '-')}* | Diperbarui: `{u.get('updated_at', '-')}`\n"
    else:
        text += "🔗 *Akun Pribadi:* Belum ada yang terhubung."

    send_message(chat_id, text)

def handle_admin_promote(chat_id: int, target_id_str: str):
    """Promote pengguna menjadi co-admin (hanya super admin)"""
    if not target_id_str.strip().isdigit():
        send_message(chat_id, "⚠️ Format salah. Gunakan: /promote 123456789")
        return
    target_id = int(target_id_str.strip())
    if target_id == ADMIN_CHAT_ID:
        send_message(chat_id, "ℹ️ Kamu sudah menjadi Super Admin, tidak perlu di-promote.")
        return
    user = database.get_user(target_id)
    if not user:
        send_message(chat_id, f"⚠️ Pengguna dengan ID `{target_id}` tidak ditemukan di database.\nPastikan mereka sudah menekan /start terlebih dahulu.")
        return
    nama = user.get("name", str(target_id))
    database.set_user_role(target_id, "co-admin")
    send_message(target_id, f"🎖️ *Selamat, {nama}!*\nKamu telah dipromote menjadi *Co-Admin* bot oleh admin.\nKamu sekarang bisa menggunakan perintah /daftar dan /sesi.")
    send_message(chat_id, f"✅ *{nama}* (ID: `{target_id}`) berhasil dipromote menjadi *Co-Admin*.")

def handle_admin_demote(chat_id: int, target_id_str: str):
    """Turunkan co-admin kembali ke subscriber (hanya super admin)"""
    if not target_id_str.strip().isdigit():
        send_message(chat_id, "⚠️ Format salah. Gunakan: /demote 123456789")
        return
    target_id = int(target_id_str.strip())
    if target_id == ADMIN_CHAT_ID:
        send_message(chat_id, "❌ Tidak bisa menurunkan akun Super Admin sendiri!")
        return
    user = database.get_user(target_id)
    if not user:
        send_message(chat_id, f"⚠️ Pengguna dengan ID `{target_id}` tidak ditemukan.")
        return
    nama = user.get("name", str(target_id))
    # Tentukan role yang sesuai setelah demote
    new_role = "custom" if user.get("session_cookie") else "subscriber"
    database.set_user_role(target_id, new_role)
    send_message(target_id, f"ℹ️ *{nama}*, akses Co-Admin kamu telah dicabut oleh admin.")
    send_message(chat_id, f"✅ *{nama}* (ID: `{target_id}`) berhasil diturunkan kembali ke *{new_role}*.")

def background_monitor_loop():
    from cloud_bot import scan
    state = {}
    while True:
        try:
            scan(state)
        except Exception:
            print("Pengecekan gagal, akan dicoba lagi.")
        time.sleep(CHECK_INTERVAL_MINUTES * 60)


def auto_register_admin():
    """Mendaftarkan akun pemilik dari .env secara otomatis sebagai Admin Pemantau"""
    admin_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    session = os.getenv("CLASSROOM_SESSION", "").strip()
    xsrf = os.getenv("XSRF_TOKEN", "").strip()
    cf = os.getenv("CF_CLEARANCE", "").strip()
    ua = os.getenv("USER_AGENT", "").strip()

    if admin_chat_id and session:
        try:
            cid = int(admin_chat_id)
            database.save_or_update_user(cid, "Admin", "", session, xsrf, cf, ua, role="admin")
            print(f"[+] Akun utama (Admin Chat ID {cid}) siap sebagai pemantau kelas.")
        except Exception as e:
            print(f"[!] Gagal auto-register admin: {e}")

def handle_update(update):
    msg = update.get("message")
    if not msg or not msg.get("text"):
        return

    chat_id = msg["chat"]["id"]
    first_name = msg["from"].get("first_name", "Teman")
    username = msg["from"].get("username", "")
    text = msg["text"].strip()

    # ── Perintah Admin Eksklusif ──
    if msg["chat"].get("type") != "private" or msg["from"].get("id") != chat_id:
        return
    if itats_service.contains_session_input(text):
        return handle_curl_message(chat_id, first_name, username, text, message_id=msg.get("message_id"))
    if text.lower() in ("/wa", "/wa putus", "/wa status"):
        send_message(chat_id, "Gunakan /hubungkanwa di bot v2 Baileys.")
    elif text.startswith("/admin") and is_admin(chat_id):
        handle_admin_panel(chat_id)
    elif text.startswith("/daftar") and is_admin(chat_id):
        handle_admin_daftar(chat_id)
    elif text.startswith("/sesi") and is_admin(chat_id):
        handle_admin_sesi(chat_id)
    elif text.startswith("/broadcast") and is_super_admin(chat_id):
        pesan = text[len("/broadcast"):].strip()
        handle_admin_broadcast(chat_id, pesan)
    elif text.startswith("/kick") and is_super_admin(chat_id):
        target = text[len("/kick"):].strip()
        handle_admin_kick(chat_id, target)
    elif text.startswith("/promote") and is_super_admin(chat_id):
        target = text[len("/promote"):].strip()
        handle_admin_promote(chat_id, target)
    elif text.startswith("/demote") and is_super_admin(chat_id):
        target = text[len("/demote"):].strip()
        handle_admin_demote(chat_id, target)
    # ── Perintah Admin yang diketik orang biasa → tolak diam-diam ──
    elif text.startswith(("/admin", "/daftar", "/broadcast", "/kick", "/sesi", "/promote", "/demote")) and not is_admin(chat_id):
        send_message(chat_id, "❓ Perintah tidak dikenali.\nKetik **/cek** untuk cek status tugas & presensi, atau **/help** untuk bantuan.")
    # ── Perintah Umum ──
    elif text == "/start personal" or text.startswith("/hubungkan"):
        database.register_subscriber(chat_id, first_name, username, personal=True)
        handle_hubungkan(chat_id)
    elif text.startswith("/start"):
        handle_start(chat_id, first_name, username)
    elif text.startswith("/cek") or text.startswith("/tugas") or text.startswith("/presensi"):
        handle_cek(chat_id, text)
    elif text.split("@")[0].split()[:1] == ["/fuzzy"]:
        handle_fuzzy(chat_id, text)
    elif text.startswith("/status"):
        handle_status(chat_id)
    elif text.startswith("/pause"):
        handle_pause(chat_id)
    elif text.startswith("/resume"):
        handle_resume(chat_id)
    elif text.startswith("/logout"):
        handle_logout(chat_id)
    elif text.startswith("/help"):
        handle_start(chat_id, first_name, username)
    else:
        send_message(
            chat_id,
            f"❓ Perintah tidak dikenali.\n"
            f"Ketik **/cek** untuk cek status tugas & presensi, atau **/help** untuk bantuan."
        )


def main():
    database.init_db()
    auto_register_admin()

    print("=" * 60)
    print("   🤖 BOT PENGINGAT CLASSROOM ITATS (MULTI-USER ENGINE)   ")
    print("=" * 60)
    print(f"[+] Total penerima terdaftar: {database.get_user_count()}")
    print("[+] Mode polling Telegram aktif. Mendengarkan pesan masuk...")

    # Jalankan Background Monitoring Thread
    monitor_thread = threading.Thread(target=background_monitor_loop, daemon=True)
    monitor_thread.start()

    # Long Polling Telegram Updates
    offset = None
    while True:
        try:
            params = {"timeout": 20}
            if offset:
                params["offset"] = offset

            res = requests.get(f"{TELEGRAM_API_URL}/getUpdates", params=params, timeout=25)
            if res.status_code == 200:
                data = res.json()
                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    handle_update(update)
            elif res.status_code == 409:
                print("[!] Conflict: Ada instance bot lain yang sedang berjalan. Menunggu 5 detik...")
                time.sleep(5)
        except requests.exceptions.RequestException:
            time.sleep(3)
        except Exception as e:
            print(f"[!] Error di main loop: {e}")
            time.sleep(2)

if __name__ == "__main__":
    main()
