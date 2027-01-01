# ITATS Admin untuk Android

Versi uji pribadi dengan nama paket id.team.itats_admin. Dashboard memakai https://itats-reminder-v2.vercel.app/ dan tetap meminta login admin. Kunci perangkat hanya melindungi akses ke aplikasi pada HP ini. Orang lain yang mengetahui PIN perangkat juga bisa membuka kunci aplikasi.

Buka GitHub Actions, pilih ITATS Admin Android dan unduh artefak ITATS-Admin setelah build berhasil. Ekstrak APK dari ZIP. Gunakan hanya build dari repositori sendiri. Versi uji memakai kunci sementara bawaan proyek Flutter pada runner. Build berikutnya dapat memerlukan instal ulang. Jangan gunakan untuk distribusi publik.

Untuk membangun sendiri gunakan Bash, Flutter stable, Android SDK dan JDK yang kompatibel. Dari root proyek jalankan `bash mobile/build.sh`. Output berada di `mobile/ITATS-Admin.apk`.

## Uji di HP

1. Coba batalkan verifikasi layar. Dashboard harus tetap terkunci.
2. Buka dengan sidik jari atau PIN, kemudian masuk ke dashboard dengan akun admin.
3. Periksa koneksi WA dan jumlah pengguna. Uji pengingat hanya dengan target akun sendiri.
4. Pindah aplikasi lalu kembali dan pastikan terkunci lagi.
5. Keluar dari dashboard setelah selesai. Jangan menyimpan sandi di kode.

Notifikasi operasional masih melalui Telegram admin. Paket Android sudah terdaftar di Firebase Spark. Pengiriman notifikasi FCM belum aktif pada versi uji ini.
