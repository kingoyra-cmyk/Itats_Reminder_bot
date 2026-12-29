# ITATS Reminder 2.1.0

29 Desember 2026 · Basis GitHub ab83945

## Presensi dan notifikasi

- Validasi per baris memisahkan tugas dan presensi. Satu tugas rusak tidak membatalkan presensi yang valid. Batas masukan 300 entri per daftar.
- Pengujian Bahasa Indonesia mencakup presensi aktif setelah 30 riwayat lama.
- Saat antrean kosong, relay WhatsApp dapat memicu pemeriksaan pada pukul 06.00 hingga sebelum 21.00 WIB. Maksimal satu pemicu relay per menit. Jeda dapat bertambah jika relay terputus atau sibuk. Jadwal cadangan Vercel berjalan setiap 15 menit.
- Uji pengiriman mencakup percobaan ulang Telegram dan WhatsApp. Respons HTTP sukses hanya menunjukkan permintaan dilayani.
- Rilis ini tidak mengubah pilihan broadcast akun lama. Gunakan /ikut dan /stop untuk mengatur pengumuman.

## Acuan produksi

- itats-reminder pada dpl_7Q3LpcUEvEJRyiLuT4HVqs45JtBx. Berkas bot_multi.py, itats_service.py dan main_link.py berbeda dari sumber GitHub. Pertahankan deployment ini sampai sumber produksi lengkap bisa dibandingkan.
- itats-reminder-v2 pada dpl_4RGp4JxTdoNSRCnw4jRehbz2dK3g. Skema pembuatan tabel lokal di deployment memakai consent default 1. Repositori dan skema PostgreSQL tetap memakai 0 agar pendaftaran baru tidak dianggap sebagai persetujuan. Nilai default tabel produksi yang sudah ada tidak dapat disimpulkan dari berkas Python.
- Nomor versi berlaku untuk sumber dan paket relay. Tidak ada perubahan database atau penggantian layanan produksi pada saat pencatatan rilis.

## Verifikasi

Jalankan python -m unittest dari akar proyek lalu ulangi dari folder alpha. Jalankan python hybrid/package_build.py untuk membuat paket terpisah. Uji relay dengan npm ci dan npm run check dalam folder hasil ekstraksi wa.zip. Simpan sesi WA di volume privat. Jangan mengganti instalasi aktif dengan arsip sumber.
