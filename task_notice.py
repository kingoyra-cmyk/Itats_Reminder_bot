"""Plain text shared by Telegram and WhatsApp."""
from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))


def task_notice(count, rows=()):
    lines = ["Status Tugas:", f"📖 {count} tugas belum selesai:" if count else "Semua tugas sudah selesai."]
    shown = 0
    for due, name in sorted(rows)[:min(count, 12)]:
        title = " ".join(name.split())[:220]
        when = datetime.fromtimestamp(due, WIB).strftime("%d-%m-%Y, %H:%M WIB")
        lines.append(f"{shown+1}. {title}\n   Tenggat {when}")
        shown += 1
    if shown < count:
        lines.append(f"Lihat detail {count-shown} tugas di Classroom → List Tugas.\nhttps://classroom.itats.ac.id/mahasiswa/list-tugas")
    return "\n\n".join(lines)
