"""Format Telegram khusus v2. Data pengguna selalu di-escape."""
from datetime import datetime, timedelta, timezone
from html import escape
from fuzzy import baca_jam, urgensi
from classroom_device import issue_code

WIB = timezone(timedelta(hours=7))


def format_telegram(db, msg, answer):
    command, _, arg = msg["text"].strip().partition(" ")
    arg = arg.strip()
    if command == "/fuzzy":
        try:
            count, hours = arg.split()
            result = urgensi(int(count), baca_jam(hours)).replace("*", "")
        except ValueError:
            return "Contoh simulasi: /fuzzy 5 6 untuk 5 tugas dengan sisa waktu 6 jam."
        return "📊 <b>Simulasi urgensi tugas</b>\n" + escape(result)
    if command not in ("/start", "/status", "/cek", "/hubungkan"):
        return None
    uid, linked, wa, paused, consent = db.execute(
        "SELECT id,session IS NOT NULL,wa IS NOT NULL,paused,consent FROM users WHERE tg=?",
        (str(msg["chat"]["id"]),)
    ).fetchone()
    classroom = "Sesi tersimpan" if linked else "Belum terhubung"
    if msg.get("mode") in ("shared","personal"):
        linked=True
        classroom="Kelas utama" if msg["mode"]=="shared" else "Sesi pribadi tersimpan"
    device=db.execute("SELECT status,synced FROM local_sync WHERE u=?",(uid,)).fetchone()
    if device and device[0]=="ok":
        linked=True
        classroom="Sinkron lokal terakhir "+datetime.fromtimestamp(device[1],WIB).strftime("%d-%m-%Y, %H:%M WIB")
    elif device and device[0]=="expired":
        classroom="Sesi lokal kedaluwarsa"
    elif device and device[0]=="waiting":
        classroom="Menunggu sinkronisasi perangkat"
    if command == "/hubungkan":
        with db:
            code=issue_code(db,uid)
        return (f"🎓 <b>Classroom ITATS</b> · {classroom}\n\n"
                "Buka <b>Hubungkan-Classroom.bat</b> di laptopmu. "
                "Ketuk kode ini untuk menyalinnya, lalu tempel di penghubung.\n\n"
                f"<code>{code}</code>\n\n"
                "Berlaku 5 menit. Biarkan penghubung berjalan untuk sinkronisasi otomatis.\n"
                "Jangan bagikan kode, cookie, atau sandi.")
    if command == "/status":
        return ("📋 <b>STATUS PENGINGAT ITATS</b>\n\n"
                f"🎓 Classroom: {classroom}\n"
                f"📱 WhatsApp: {'Terhubung' if wa else 'Belum terhubung'}\n"
                f"🔔 Pengingat: {'Dijeda' if paused else 'Aktif'}\n"
                f"📢 Pengumuman: {'Aktif' if consent else 'Nonaktif'}")
    if command == "/start":
        name = escape(msg["from"].get("first_name", "").strip()[:80] or "teman")
        status = ("⏸️ <b>Pengingat dijeda.</b> Ketik /resume untuk melanjutkan." if paused
                  else "✅ <b>Kamu sudah terdaftar di sistem pengingat ITATS!</b>")
        wa_status = "Terhubung" if wa else "Belum terhubung"
        return "\n".join([
            f"🎉 <b>Halo, {name}!</b> Selamat datang di <b>Bot Pengingat ITATS</b>.",
            "",
            status,
            f"Classroom: {classroom} · WhatsApp: {wa_status}",
            "",
            "Pengingat setelah sinkronisasi Classroom",
            "• 🔔 <b>Presensi kuliah yang baru dibuka</b>",
            "• 📚 <b>Tugas baru yang belum kamu selesaikan</b>",
            "",
            "━━━━━━━━━━━━━━━━━━",
            "📌 <b>Perintah yang bisa kamu pakai</b>",
            "• /cek – Cek tugas dan presensi hari ini",
            "• /status – Lihat status akun dan pengingat",
            "• /pause – Jeda pengingat otomatis",
            "• /resume – Aktifkan kembali pengingat",
            "• /hubungkan – Hubungkan akun Classroom pribadi",
            "• /hubungkanwa – Tautkan WhatsApp",
            "• /putuswa – Putuskan tautan WhatsApp",
            "• /logout – Hapus sesi, tugas tersimpan, dan tautan WhatsApp",
            "• /cek 6 – Hitung urgensi jika tersisa 6 jam",
            "• /prioritas – Lihat urutan prioritas tugas",
            "• /fuzzy 5 6 – Simulasikan 5 tugas dengan sisa 6 jam",
            "",
            "📢 Pengumuman otomatis untuk akun baru · /stop untuk berhenti · /ikut untuk kembali",
        ])
    now = datetime.now(WIB)
    tasks, _, attendance = answer.rpartition("\n\n")
    # The attendance summary may contain line breaks. Read it separately.
    row = db.execute("SELECT summary FROM attendance WHERE u=? AND day=?",
                     (uid,now.date().isoformat())).fetchone()
    attendance = row[0][:900] if row else "Presensi belum tersinkron hari ini."
    count = db.execute("SELECT count(*) FROM tasks WHERE u=? AND done=0 AND due>?",
                       (uid, now.timestamp())).fetchone()[0]
    if not linked:
        summary = "Classroom belum terhubung. Jumlah tugas belum bisa dicek."
        attendance = "Presensi belum bisa dicek."
    elif not count:
        summary = "0 tugas aktif di data tersimpan (Semua beres! 🎉)" if row else "Belum ada tugas aktif di data tersimpan."
    else:
        summary = f"<b>{count} tugas</b> yang belum selesai.\n"
        if arg:
            try:
                summary += escape(urgensi(count,baca_jam(arg)).replace("*",""))+"\n"
            except ValueError:
                return "Contoh: /cek 6 jika deadline terdekat 6 jam lagi."
        summary += escape(tasks[:2350].replace("�","·"))
    return ("📋 <b>STATUS CLASSROOM ITATS HARI INI</b>\n"
            f"⏰ <i>Dicek pada: {now:%d-%m-%Y, %H:%M} WIB</i>\n{classroom}\n\n"
            f"📚 <b>Status Tugas:</b>\n{summary}\n\n"
            f"🔔 <b>Status Presensi:</b>\n{escape(attendance)}")
