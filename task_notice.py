import re
import time
from alpha.v2.priority import label
"""Plain text shared by Telegram and WhatsApp."""
from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))


def task_notice(count, rows=()):
    months="Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember".split()
    lines=["📚 Status Tugas",f"📖 {count} Tugas Belum Selesai" if count else "Semua tugas sudah selesai."]
    now=time.time()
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
        entry+=f"\n⏰ {dt.day} {months[dt.month-1]} {dt.year}, {dt:%H.%M} WIB · {label((due-now)/3600)}"
        if sum(map(len,lines))+len(entry)>2900:
            break
        lines.append(entry)
        shown+=1
    if shown<count:
        reason="Detail belum terbaca" if shown==len(rows) else "Lihat daftar lengkap"
        lines.append(f"{reason} untuk {count-shown} tugas.\nhttps://classroom.itats.ac.id/mahasiswa/list-tugas")
    return lines[0]+"\n"+"\n\n".join(lines[1:])

