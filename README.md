# ITATS Reminder 2.1

[Catatan rilis 2.1](RELEASE_2.1.md)

Bot pengingat tugas dan presensi Classroom ITATS melalui Telegram dan WhatsApp.
Gunakan \`/start\` untuk memulai, \`/cek\` untuk tugas dan presensi, serta \`/help\` untuk panduan.
Akun kelas utama memakai pemantau bersama. Penautan akun pribadi via \`/hubungkan\` memerlukan penghubung lokal. Jangan mengirim cookie, kata sandi, atau kode penautan di chat.

## Layanan terintegrasi

Lihat [panduan deployment](hybrid/README.md) untuk bot utama, dashboard, dan pengirim WhatsApp.
Gunakan \`.env.example\` sebagai daftar variabel. Simpan nilai asli di pengelola rahasia masing-masing layanan.
Konfigurasi domain dan ID bot di kode merujuk ke instalasi ITATS Reminder. Sesuaikan untuk instalasi lain.

## Pengujian lokal

    python -m pip install -r requirements-worker.txt
    python -m unittest test_main_link test_hybrid test_admin test_whatsapp
    python -m unittest discover -s alpha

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

## Pengguna

- Telegram pribadi /start lalu /hubungkanwa atau /wa. Kirim /taut KODE ke nomor WA bot.
  Kembalikan /konfirmasiwa KODE ke Telegram asal dalam lima menit.
- /cek dan /presensi memakai hasil sinkronisasi terakhir. /tugas dan /prioritas mengurutkan
  tugas dari tenggat terdekat. Prioritas dihitung dari sisa waktu. Low di atas 72 jam, Medium 24–72 jam, High mulai 1 hingga kurang dari 24 jam, Mendesak di bawah 1 jam. Catatan /nilai tidak memengaruhi urutan. /nilai ID 8 4 20 berarti kesulitan 8, estimasi 4 jam, progres 20%.
- /ikut untuk pengumuman. /stop untuk keluar dari pengumuman. STOP di WA atau /putuswa
  untuk putus tautan. /pause dan /resume untuk pengingat pribadi.
- Admin Telegram memakai /broadcast, /broadcastwa atau /broadcasttg dengan teks.
  Periksa pratinjau, lalu /kirim KODE atau /batal KODE. /broadcaststatus KODE memeriksa antrean.
- Untuk demo data contoh dari direktori alpha, lihat README.md di sana.
- Adaptor Classroom memakai sesi per pengguna dari Bot.connect setelah verifikasi pemilik.
  Tidak ada login baru via chat. Jangan kirim cookie. Tanpa sesi hanya simulasi dan
  pengumuman yang tersedia. Format sesi berupa dictionary session_cookie, xsrf_token,
  cf_clearance dan user_agent. Data nyata perlu diverifikasi sebelum produksi.
- ID tugas memakai data-id atau gabungan nama mata kuliah dan judul. Judul identik
  dapat bertabrakan jika ID hilang. Tugas yang hilang tidak dianggap selesai otomatis.
- Target pemeriksaan 5/10/30 menit sesuai jam dan urgensi. Pesan menunggu sampai
  koneksi siap. Penundaan jaringan dan antrean memengaruhi waktu penerimaan.

## Arsip panduan Telegram lama

# 🤖 Bot Pengingat Classroom ITATS

Bot cerdas pemantau **Tugas & Presensi Kuliah** di **[Classroom ITATS](https://classroom.itats.ac.id)** secara otomatis, terintegrasi langsung dengan notifikasi interaktif **Telegram**.

---

## ✨ Fitur Utama
- 🔑 **Login Otomatis (Auto-Grab Cookie):** Cukup login normal di jendela browser yang terbuka otomatis, sesi dan cookie langsung tersedot tanpa perlu buka F12 / DevTools sama sekali!
- **Akun pribadi** Setiap mahasiswa memerlukan sesi sendiri untuk menerima data akademik.
- 🔔 **Pengingat Presensi Otomatis:** Memeriksa mata kuliah yang presensinya dibuka hari ini. Jika belum hadir, bot akan otomatis mengirim peringatan darurat ke Telegram sebelum batas waktu habis.
- 📚 **Pemantau Tugas Belum Selesai:** Mengecek jumlah tugas secara berkala dan memberi tahu jika ada tugas baru.
- 🔄 **Auto Keep-Alive Session:** Memperpanjang sesi login secara otomatis saat pengecekan berjalan sehingga sesi tidak mudah kedaluwarsa.
- 💬 **Perintah Chat Interaktif:** Ketik `/cek` kapan saja di Telegram untuk melihat rekap tugas & jadwal presensi hari ini secara instan.

---

## 📁 Struktur File
- **`bot.py`**: Entry point utama bot pengingat (Multi-User Engine).
- **`auto_login.py`**: Script otomatisasi penyedot cookie dari browser Edge/Chrome.
- **`database.py`**: Manajemen database SQLite untuk data pengguna.
- **`itats_service.py`**: Layanan scraping dan parser Classroom ITATS.
- **`login_otomatis.bat`**: Double-click untuk login dan ambil cookie otomatis.
- **`run.bat`**: Double-click untuk menjalankan bot pemantau di Windows.
- **`test_telegram.bat`**: Double-click untuk tes pengiriman notifikasi ke Telegram.
- **`requirements.txt`**: Daftar dependensi library Python.

---

## ⚙️ Cara Pemasangan & Penggunaan

### 1. Install Dependensi
```bash
pip install -r requirements.txt
```

### 2. Konfigurasi [.env](file:///c:/AntiGravity/itats_reminder/.env)
Salin `.env.example` menjadi `.env`, lalu masukkan token Telegram kamu:
```env
TELEGRAM_BOT_TOKEN=token_bot_kamu
TELEGRAM_CHAT_ID=id_telegram_kamu
```

### 3. Login Classroom Otomatis (Tanpa F12)
Double-click file **`login_otomatis.bat`**:
- Jendela login ITATS akan terbuka otomatis.
- Masukkan NPM & Password kamu.
- Begitu berhasil login, jendela akan otomatis tertutup dan cookie langsung tersimpan ke `.env` serta database!

### 4. Jalankan Bot
Double-click file **`run.bat`** *(atau ketik `python bot.py`)*.

---

## 📱 Perintah Telegram
- `/start` - Registrasi Telegram tanpa akses ke data admin
- `/cek` — Melihat status tugas & presensi kuliah hari ini
- `/status` — Melihat status akun dan koneksi pemantau
- `/hubungkan` — Panduan menghubungkan akun ITATS pribadi (khusus teman beda prodi/kelas)
- `/pause` — Menjeda notifikasi berkala
- `/resume` — Mengaktifkan kembali notifikasi
- `/logout` — Berhenti berlangganan notifikasi

---

## 💡 Panduan Hubungkan Akun Pribadi (Beda Prodi / Kelas)

### Akun pribadi dari HP

- Teman beda kelas membuka https://t.me/ItatsReminder_Bot?start=personal atau mengirim `/hubungkan`.
- Bot memisahkan akun tersebut dari pengingat kelas utama. Gunakan `/status` untuk melihat status.
- Integrasi autentikasi resmi ITATS belum terverifikasi. Login di Classroom pada HP saja tidak menghubungkan bot.
- Jangan mengirim kata sandi, OTP, cURL, atau cookie sesi melalui Telegram.
- Akun pribadi yang sudah memiliki sesi tetap dapat dicek melalui `/cek`.
- `/logout` menghapus pendaftaran bot. Untuk menghubungkan ulang, gunakan jalur akun pribadi.


