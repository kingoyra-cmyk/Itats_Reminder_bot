> Panduan asli paket alpha. Untuk integrasi Classroom dan server gunakan README.md di root proyek.

# ITATS Reminder v2.0 alpha

Versi uji terpisah dari AI_Reminder.py. Berkas lama dan pengujiannya dipertahankan. Versi lama menggunakan Tsukamoto dan data simulasi. Versi baru memakai Sugeno. Belum ada migrasi database, deployment, maupun koneksi ke Classroom ITATS.

## Mulai dari simulasi tanpa akun

Ekstrak ZIP lalu buka terminal di direktori yang memuat demo.py. Gunakan Python 3.12.

```
python -m pip install -r requirements.txt
python demo.py
python -m unittest -v
```

Hanya Aryo mendapat tugas baru karena Jingga sudah mengumpulkan. Pengumuman masuk ke dua kanal untuk keduanya. Seluruh pesan demo hanya dicetak di terminal. Database demo sementara.

## Uji dengan bot terpisah

Gunakan token Telegram baru untuk pengujian. Jangan menjalankan polling v1 dan v2 pada token yang sama. Siapkan Node.js 22 atau 24 jika memakai WA.

```
npm ci
node bridge.mjs --check
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Buat kunci sekali dan simpan di pengelola rahasia. Atur variabel lingkungan di server atau PowerShell. Contoh PowerShell berikut memakai input tersembunyi untuk rahasia, dengan asumsi PowerShell 7.

```powershell
$env:TG_TOKEN = Read-Host "Token bot uji" -MaskInput
$env:REMINDER_KEY = Read-Host "Kunci Fernet" -MaskInput
$env:ADMIN_TG = Read-Host "ID Telegram numerik admin"
$env:ENABLE_WA = "1"
python -m v2.run
```

Atur ENABLE_WA ke 0 untuk Telegram saja. Jangan meneruskan QR atau mengunggah data/, token, kunci, database, dan cookie. Simpan data/ di volume privat terenkripsi yang persisten. Sesi WhatsApp Baileys disimpan oleh library sebagai berkas lokal, tidak dienkripsi oleh Fernet. Baileys tidak resmi dan koneksi dapat terputus. Nomor bot tetap memerlukan perangkat utama. QR muncul di terminal server saat perlu pairing. Jika keluar permanen, hentikan proses lalu ikuti prosedur pairing ulang. Jalankan satu proses bot per database.

1. Dari Telegram pribadi kirim /start. ID Telegram dipakai untuk pendaftaran awal.
2. Kirim /hubungkanwa lalu salin perintah /taut ke chat pribadi nomor WA bot. Salin /konfirmasiwa dari WA kembali ke Telegram yang membuat kode. Kode berlaku lima menit. Verifikasi ini hanya mengaitkan kanal pesan.
3. Gunakan /tugas, /prioritas, /nilai ID 8 4 20 (kesulitan, jam, progres), /status, /pause, /resume atau /putuswa. Jeda berlaku di kedua kanal. /logout menghapus sesi, tugas, tautan WA dan antrean pemilik serta menjeda akun.
4. /ikut menyetujui pengumuman admin di kanal tertaut. /stop menghentikan pengumuman. Admin Telegram menggunakan /broadcast pesan, /broadcasttg pesan atau /broadcastwa pesan. Periksa jumlah tujuan dan kirim /kirim KODE atau /batal KODE. Draf kedaluwarsa dalam lima menit. /broadcaststatus KODE menampilkan status per kanal. Sent berarti permintaan diterima layanan, belum tentu dibaca.
5. Untuk tes tugas nyata ke akun penguji yang menyetujui, buka terminal kedua dari direktori yang sama dengan REMINDER_KEY yang sama. Ganti 12345 dengan ID Telegram penguji. Perintah ini benar-benar memasukkan pesan ke antrean. Tanpa argumen, hanya membuat laporan lokal data/status.html dengan angka agregat.

```
python -m v2.local --target 12345 --input contoh.json
python -m v2.local
```

## Menghubungkan sumber data kampus

Belum tersedia kode login/format respons Classroom aktif. Tidak ada perintah yang meminta cookie melalui chat. Gunakan konektor resmi atau integrasi kampus yang diizinkan. Jangan gunakan sesi global. Modul login tepercaya perlu mengikat identitas akun kampus ke pengguna internal, memverifikasi pemiliknya lalu memanggil bot.connect(uid, secret). Fernet mengenkripsi sesi beserta ID. Jangan mengganti kunci tanpa migrasi. Hapus data tugas lama jika berpindah pemilik akun.

Jalankan v2.run.main(fetch) dari modul integrasi. Fungsi fetch(uid, secret) memakai klien HTTP terpisah per pengguna dengan batas waktu dan mengembalikan daftar lengkap tugas. Gunakan ID stabil unik lintas mata kuliah tanpa spasi, name berupa teks, due berupa Unix timestamp detik, submitted berupa boolean. Contoh struktur ada di contoh.json, dengan hours khusus uji lokal yang harus diganti due pada konektor. Sesi tidak valid harus memunculkan v2.core.Expired. Kesalahan jaringan harus memunculkan exception lain agar sesi tetap tersimpan. Tugas yang hilang dari respons tidak otomatis dianggap selesai. Sinkronisasi awal dapat memberi tahu semua tugas aktif. Pastikan izin dan batas akses sebelum mengaktifkan.

## Perilaku dan batasan

- Tugas baru dan perubahan tenggat masuk antrean setiap kanal aktif tanpa menunggu skor. Pemeriksaan terjadwal 5 menit pada 06–21 WIB, 10 menit pada 21–24 WIB, 30 menit pada 00–06 WIB, atau 5 menit dalam enam jam terakhir. Pemrosesan berurutan per kelompok 10 akun. Durasi aktual dipengaruhi jaringan dan antrean.
- Sugeno orde nol memakai 81 kombinasi, bobot urgensi 50%, kesulitan 20%, estimasi 10% dan sisa progres 20%. Default 5/10, 4 jam, progres 0%. Ini parameter usulan. Pengingat paling dekat yang berlaku pada 24 dan 1 jam, tambahan 6 dan 3 jam untuk skor minimal 60 serta 72 jam untuk skor minimal 80. Ada jeda awal 30 menit. Tugas submitted berhenti diingatkan.
- Tiga upaya per pengiriman antrean. Timeout setelah server menerima pesan masih bisa menghasilkan duplikat. Belum ada jaminan pengiriman tepat sekali, pemulihan otomatis proses Node yang mati, atau ketersediaan 24 jam. WA yang belum siap dapat menghabiskan jatah percobaan. Gunakan bot khusus uji.
- Simulasi 200 akun mengukur pemisahan tujuan di memori. Belum mengukur beban API, blocking jaringan, koneksi, tarif, maupun kapasitas cloud. Riwayat perlu aturan retensi sebelum produksi. Belum ada broadcast per kelas, lampiran, penjadwalan broadcast atau halaman admin online. Target hosting gratis belum divalidasi.
- Untuk kembali ke demo lama, hentikan v2 dan jalankan python AI_Reminder.py --demo. Dokumentasi awal ada di README_lama.md.
