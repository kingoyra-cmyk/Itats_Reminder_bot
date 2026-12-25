"""Alat lokal untuk operator tepercaya. Jalankan di server bot uji."""

import argparse, os, time, json, html
from pathlib import Path
from .core import Bot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", help="ID Telegram privat milik penguji")
    parser.add_argument("--input", help="Berkas JSON tugas")
    args = parser.parse_args()
    if not Path("data/v2.db").exists():
        parser.error("Jalankan bot uji dan kirim /start terlebih dulu.")
    bot = Bot("data/v2.db", os.environ["REMINDER_KEY"].encode())
    if args.target or args.input:
        if not (args.target and args.input):
            parser.error("Gunakan --target dan --input bersamaan.")
        user = bot.q("SELECT id FROM users WHERE tg=?", (args.target,)).fetchone()
        if not user:
            parser.error("ID belum terdaftar.")
        tasks = json.loads(Path(args.input).read_text(encoding="utf8"))
        now = int(time.time())
        for item in tasks:
            if "due" not in item:
                item["due"] = now + int(item.pop("hours")) * 3600
        bot.sync(user[0], tasks, now)
        print("Data diproses. Pengiriman mengikuti preferensi pengguna.")
    counts = bot.q(
        "SELECT count(*),count(wa),count(session),sum(paused) FROM users"
    ).fetchone()
    cards = "".join(
        f"<section>{title}<strong>{n or 0}</strong></section>"
        for title, n in zip(
            ("Pengguna", "WA terhubung", "Sesi tersimpan", "Dijeda"), counts
        )
    )
    rows = "".join(
        f"<tr><td>{html.escape(ch)}</td><td>{html.escape(state)}</td><td>{n}</td></tr>"
        for ch, state, n in bot.q(
            "SELECT ch,state,count(*) FROM queue GROUP BY ch,state"
        )
    )
    Path("data/status.html").write_text(
        f"""<!doctype html><html lang=id><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1"><title>ITATS Reminder</title>
<style>body{{margin:6% auto;padding:16px;max-width:900px;background:#f4f6f8;color:#16293a;font:16px system-ui}}main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px}}section,table{{background:white;border:1px solid #dce3eb;border-radius:6px;padding:18px}}strong{{display:block;color:#106458;font-size:32px}}table{{width:100%;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #edf0f3}}</style>
<p>ITATS REMINDER / ADMIN</p><h1>Ringkasan layanan</h1><main>{cards}</main>
<h2>Riwayat antrean</h2><table><tr><th>Kanal</th><th>Status</th><th>Jumlah</th></tr>{rows}</table>
<p>Snapshot lokal · {time.strftime('%Y-%m-%d %H:%M %Z')} · Sent berarti diterima layanan pengiriman.</p></html>""",
        encoding="utf8",
    )
    print("Laporan lokal tersedia di data/status.html")


if __name__ == "__main__":
    main()
