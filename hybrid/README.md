# Deployment terintegrasi

Bangun paket dari direktori utama dengan \`python hybrid/package_build.py\`. Unggah hanya paket yang sesuai untuk tiap layanan.

- \`main.zip\` memuat webhook Telegram utama dan pemantau Classroom. Gunakan TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, REMINDER_DATABASE_URL, WEBHOOK_SECRET, CRON_SECRET dan konfigurasi Classroom pemantau.
- \`web.zip\` memuat dashboard, penautan perangkat, dan antrean notifikasi. Siapkan peran itats_v2_app lalu jalankan schema.sql, app_access.sql dan local_sync.sql berurutan di database baru.
- \`wa.zip\` menjalankan relay Baileys. Pertahankan sesi pada volume privat.
- Atur ITATS_BRIDGE_SECRET yang sama pada main dan web. Gunakan nilai acak minimal 32 karakter. Gunakan WEBHOOK_SECRET dan CRON_SECRET terpisah per proyek. Jangan gunakan kembali token bot utama untuk bot uji.
- Menu bot utama dikelola oleh telegram_menu.py. Periksa ID bot dan domain sebelum memasang ke lingkungan baru.

## Riwayat presensi
Vercel Hobby menjalankan cadangan tiap 15 menit. Saat antrean kosong, polling relay WA memicu pemantau dengan tanda tangan HMAC khusus menit berjalan. Target satu pemeriksaan per menit bergantung pada relay, beban antrean dan latensi.
Pemantau utama menyimpan first_seen, last_seen dan present hari ini di reminder_state.data per akun (detected), serta 500 upaya Telegram terakhir (telegram_history, waktu UTC). Status sent berarti Telegram menerima permintaan. Upaya diulang pada pemeriksaan berikutnya selama masih relevan, maksimal tiga per penerima per kejadian per hari.
Di Supabase, itats_v2.monitor_history mencatat ringkasan dan perubahan antrean termasuk WA jika migrasi record_attendance_and_channel_history terpasang. Saat ACK gagal, antrean mencoba lagi setelah 60 detik, maksimal tiga upaya. Kegagalan jaringan setelah pesan diterima dapat menyebabkan duplikasi.

## Catatan konfigurasi layanan v2 dan pengujian terpisah


1. Buat proyek Supabase khusus pengujian. Jalankan schema.sql pada SQL Editor di proyek tersebut saja. Gunakan URL PostgreSQL pooler dari Connect sebagai V2_DATABASE_URL di Vercel. Jangan mengekspos skema itats_v2 ke Data API.
2. Jalankan python hybrid/package_build.py dari direktori utama untuk membangun ulang web.zip dan wa.zip. Ekstrak web.zip ke direktori bersih dan hubungkan ke proyek Vercel baru (bukan proyek produksi lama). Gunakan Python Functions. Simpan variabel di bawah melalui Settings sebelum menerbitkan.
3. Di Vercel isi V2_HOST (hostname stabil tanpa https:// atau path), V2_DATABASE_URL, TG_TOKEN khusus bot uji, ADMIN_TG (ID Telegram numerik), REMINDER_KEY (kunci Fernet), ADMIN_PASSWORD, PANEL_SECRET, WEBHOOK_SECRET, CRON_SECRET, WA_RELAY_SECRET. Semua rahasia berbeda, minimal 32 karakter acak, tanpa spasi. WEBHOOK_SECRET harus URL-safe. Simpan kunci secara privat. V2_HOST harus sama dengan hostname dashboard dan semua webhook.
4. Atur setWebhook Telegram untuk bot uji menuju https://HOST/hooks/telegram dengan secret_token yang sesuai WEBHOOK_SECRET. Pastikan URL webhook dapat dijangkau tanpa login Vercel. Dashboard di https://HOST/ dilindungi kata sandi sendiri. Monitor menggunakan Vercel Schedules POST /hooks/monitor dengan CRON_SECRET.
5. Buat deployment Node.js 24 khusus di Bot-Hosting, unggah hanya isi wa.zip. Tetapkan V2_URL=https://HOST serta WA_RELAY_SECRET yang sama. Jalankan npm ci --ignore-scripts lalu npm start. Scan QR di konsol privat menggunakan Perangkat Tertaut pada nomor kedua. Direktori data/wa memuat kunci sesi, simpan secara persisten dan privat. Jalankan satu instance. Paket gratis perlu diperbarui secara manual setiap empat hari.
6. Uji dengan akun sendiri. Telegram /start dan /hubungkanwa, lanjut /taut di WA dan /konfirmasiwa di Telegram. /ikut memberi izin broadcast. /stop menghentikan broadcast, STOP di WA memutus tautan. Admin membuat pratinjau lalu /batal untuk uji tanpa pengiriman. Pastikan persetujuan sebelum mengirim.
7. V2 tidak memindahkan akun atau sesi lama. Sesi dari integrasi kampus terverifikasi diperlukan untuk tugas nyata. Tidak ada login Classroom otomatis. Jangan kirim cookie melalui pesan. Uji 1–4 akun dahulu. Dengan target semenit sekali pukul 06.00–20.59 WIB dan tiap 15 menit di luar jam itu, monitor membaca hingga 4 akun; 8 pesan Telegram per flush. Antrean WA diambil maksimal 5 pesan per batch, polling saat kosong 30 detik. Penundaan dan duplikat masih mungkin jika koneksi putus sebelum konfirmasi. Status Telegram menunjukkan aktivitas baru, bukan jaminan uptime.
8. Rollback dengan menghentikan deployment uji dan menonaktifkan webhook bot uji. Jangan menghapus data produksi. Tes lokal memakai SQLite dan transport simulasi, bukan bukti kapasitas PostgreSQL atau koneksi WA asli.
