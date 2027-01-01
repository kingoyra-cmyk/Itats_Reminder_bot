# ITATS Reminder

Pengingat tugas dan presensi Classroom ITATS melalui [@ItatsReminder_Bot](https://t.me/ItatsReminder_Bot) dan WhatsApp. Waktu pengingat mengikuti WIB.

**[Dashboard admin](https://itats-reminder-v2.vercel.app/)** · [Aplikasi Android 1.0.2](https://github.com/kingoyra-cmyk/Itats_Reminder_bot/blob/mobile/admin-android/mobile/README.md) · [Konfigurasi server](hybrid/README.md)

## Mulai menggunakan bot

1. Buka bot Telegram dan kirim `/start`. Periksa status akun dengan `/status`.
2. Untuk kelas pribadi, gunakan `/hubungkan` di chat pribadi bot. Jika memakai kelas bersama, pastikan kelasnya sesuai sebelum mengandalkan pengingat.
3. Untuk menerima pengingat di WhatsApp, mulai dari `/hubungkanwa` di Telegram dan ikuti petunjuk penautan.
4. Kirim `/cek` untuk melihat hasil sinkronisasi dan `/prioritas` untuk melihat tugas berdasarkan tenggat terdekat.

## Perintah pengguna

| Perintah | Kanal | Fungsi |
|---|---|---|
| `/start`, `/help` | Telegram | Mulai atau buka panduan |
| `/cek` | Telegram dan WA | Cek tugas serta presensi |
| `/prioritas` | Telegram dan WA | Urutkan tugas berdasarkan tenggat |
| `/status` | Telegram dan WA | Periksa akun dan pengingat |
| `/tugas`, `/presensi` | WA | Lihat tugas atau presensi secara terpisah |
| `/catat`, `/selesai KODE` | WA | Lengkapi detail yang belum terbaca atau tutup catatan manual |
| `/nilai` | Telegram | Catat kesulitan, durasi, dan progres tugas |
| `/pause`, `/resume` | Telegram | Jeda atau lanjutkan pengingat |
| `/ikut`, `/stop` | Telegram dan WA | Aktifkan atau hentikan pengumuman |
| `/hubungkan` | Telegram | Hubungkan Classroom pribadi |
| `/hubungkanwa`, `/konfirmasiwa` | Telegram | Mulai dan konfirmasi penautan WA sesuai petunjuk bot |
| `/putuswa` | Telegram dan WA | Putuskan tautan WhatsApp |
| `/logout` | Telegram | Keluar dan hapus data akun bot sesuai petunjuk |

Contoh catatan manual di WA — `/catat 2027-01-20 10:45 Membuat Proposal Bisnis`. Perintah `/selesai` hanya menghentikan pengingat catatan manual. Tetap kumpulkan tugas di Classroom.

## Prioritas dan pengingat

| Sisa waktu | Prioritas |
|---|---|
| Lebih dari 0 dan kurang dari 1 jam | 🔴 Mendesak |
| 1 jam sampai kurang dari 24 jam | 🟠 High |
| 24 sampai 72 jam | 🟡 Medium |
| Lebih dari 72 jam | 🟢 Low |

Tugas lewat tenggat tidak masuk daftar prioritas aktif. Pengingat berulang mengikuti pengaturan interval, jam tenang, dan status terakhir yang berhasil disinkronkan. Jika data terlambat, periksa Classroom langsung.

## Arsitektur produksi

| Layanan | Peran |
|---|---|
| Vercel · `itats-reminder` | Webhook Telegram dan pemantauan Classroom |
| Vercel · `itats-reminder-v2` | Dashboard admin, sinkronisasi dan antrean pengingat |
| Supabase · PostgreSQL | Data pengguna, tugas, presensi, konfigurasi dan status pengiriman |
| Bot-Hosting · Node.js dan Baileys | Koneksi WhatsApp persisten dan pengiriman pesan |
| Android · Flutter | Akses dashboard admin lewat WebView |

## Struktur proyek

Berkas utama di cabang `main`. Struktur APK ada di [cabang Android](https://github.com/kingoyra-cmyk/Itats_Reminder_bot/tree/mobile/admin-android).

```text
.
├── api/
│   ├── telegram.py          # Webhook Telegram
│   ├── monitor.py           # Pemantauan terjadwal
│   └── bridge.py            # Penghubung layanan
├── alpha/
│   ├── bridge.mjs           # Integrasi WhatsApp
│   └── v2/
│       ├── core.py          # Perintah dan antrean
│       └── priority.py      # Label berdasarkan sisa waktu
├── hybrid/
│   ├── README.md            # Panduan infrastruktur
│   ├── package_build.py     # Paket main, web, dan WA
│   ├── relay.mjs            # Proses pengiriman WA
│   └── schema.sql           # Skema PostgreSQL
├── admin_panel.html         # Antarmuka dashboard
├── admin_panel.py           # API dashboard
├── cloud_bot.py             # Pemantauan akun
├── hybrid_backend.py        # Sinkronisasi dan pengiriman
├── itats_service.py         # Pembacaan data Classroom
├── main_link.py             # Integrasi bot utama
├── smart_reminder.py        # Pengingat berulang
├── task_notice.py           # Format pemberitahuan tugas
├── telegram_menu.py         # Daftar perintah
├── telegram_view.py         # Tampilan pesan
├── test_smart.py            # Pengujian pengingat
└── vercel.json              # Konfigurasi Vercel
```

## Catatan perubahan

- **Bot 2.3.0** — Prioritas berdasarkan tenggat menggantikan skor Fuzzy. Perintah `/fuzzy` dan simulasi `/cek 6` dihapus.
- **Bot 2.2.0** — Pengingat tugas dan presensi per akun, jam tenang WIB, dan kontrol admin dari HP.
- **Android 1.0.2** — Nama ITATS Reminder Admin, refresh WebView, batas waktu 25 detik, serta APK ARM64 dan universal.
- [Arsip rilis 2.1](RELEASE_2.1.md)

Nomor 2.3.0 mengikuti pengumuman pembaruan. Berkas [VERSION](VERSION) masih mencatat 2.1.1. Versi APK dikelola terpisah.

## Pengembangan lokal

Gunakan Python 3.11+ dan Node.js 24. Simpan rahasia di luar Git. Jangan unggah data pengguna, kredensial, kode penautan, atau direktori sesi. Gunakan konfigurasi terpisah untuk pengujian.

```sh
python -m pip install -r requirements-worker.txt
python -m unittest test_main_link test_hybrid test_admin test_whatsapp test_smart
python -m unittest discover -s alpha
```

## Alternatif lokal dengan satu worker

Jalankan satu worker persisten, terpisah dari bot Telegram Vercel yang lama.
Worker memakai SQLite di alpha/data/v2.db. Database lama tidak otomatis dipindahkan.
Gunakan satu token Telegram baru tanpa webhook dan nomor WA kedua.
Jangan menjalankan dua worker pada database atau sesi WA yang sama.

## Uji lokal

    python -m pip install -r requirements-worker.txt
    npm ci --prefix alpha --ignore-scripts
    node alpha/bridge.mjs --check
    python -m unittest discover -s alpha
    python -m unittest test_whatsapp
    python alpha/demo.py

Gunakan Node 24 dan Python 3.11 atau lebih baru. Demo tidak mengirim pesan.
Atur TG_TOKEN, ADMIN_TG (ID Telegram numerik), ENABLE_WA=1 dan REMINDER_KEY
di pengelola rahasia server. Buat satu kunci Fernet dan simpan secara privat.
Jangan ganti kunci tanpa migrasi. Jangan unggah .env atau alpha/data.

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    python run_baileys.py

Pindai QR di terminal privat menggunakan Perangkat Tertaut dari WA nomor kedua.
Jangan menggunakan log bersama. Baileys adalah klien tidak resmi. Simpan seluruh
alpha/data pada volume persisten privat terenkripsi, termasuk sesi WA yang disimpan
Baileys dalam berkas biasa. Hanya kolom sesi Classroom v2 yang dilindungi Fernet.
Gunakan supervisor untuk memulai ulang worker setelah proses gagal.
Paket Docker dapat dibangun dengan docker build -f Dockerfile.worker -t itats-v2 .
Pasang volume di /app/alpha/data dan masukkan variabel worker saat runtime.
Hosting gratis dan kapasitas riil belum diverifikasi.
