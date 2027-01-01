# ITATS Reminder Admin · Android 1.0.2

Aplikasi pribadi untuk membuka [dashboard admin](https://itats-reminder-v2.vercel.app/) dari HP. Aplikasi menggunakan WebView dan membutuhkan internet. Verifikasi sidik jari atau PIN perangkat melindungi akses aplikasi. Dashboard tetap memerlukan login admin.

## Instalasi

1. Buka [GitHub Actions](https://github.com/kingoyra-cmyk/Itats_Reminder_bot/actions/workflows/admin-android.yml) dan pilih build sukses dari cabang `mobile/admin-android`.
2. Di bagian **Artifacts**, unduh satu ZIP sesuai perangkat. Masuk ke GitHub dengan akun yang memiliki akses repositori.
3. Ekstrak ZIP dan buka APK. Jika diminta, izinkan instalasi dari aplikasi pengelola berkas yang dipakai, lalu nonaktifkan kembali izin tersebut setelah selesai.

| Artefak | Untuk | Ukuran APK build 1.0.2 |
|---|---|---:|
| `ITATS-Reminder-Admin-arm64` | Android ARM64 | 17,1 MB |
| `ITATS-Reminder-Admin-universal` | Jika arsitektur HP belum diketahui | 46,7 MB |

Artefak tersedia selama 7 hari. Keduanya memakai ID paket `id.team.itats_admin`. Build uji menggunakan kunci sementara pada runner. Jika Android menolak pembaruan karena tanda tangan berbeda, pastikan kamu bisa login kembali sebelum menghapus versi lama. Menghapus aplikasi juga menghapus data lokal. Jangan distribusikan build uji ini ke publik.

## Perubahan 1.0.2

- Nama aplikasi menjadi **ITATS Reminder Admin**.
- Tombol muat ulang memakai kembali WebView dan dinonaktifkan saat halaman dimuat.
- Jika pemuatan halaman macet selama 25 detik, aplikasi menyediakan tombol muat ulang.
- Pilihan tema terang, gelap, dan mengikuti sistem tetap tersedia.

## Uji di HP

- Batalkan verifikasi dan pastikan dashboard tetap terkunci. Buka kembali dengan PIN atau sidik jari.
- Periksa Beranda, Akun, Siaran, Riwayat, dan Atur. Uji pengiriman hanya ke akun sendiri.
- Coba muat ulang ketika offline, sambungkan kembali jaringan, lalu coba lagi.
- Pindah aplikasi dan pastikan layar terkunci saat kembali. Keluar dari dashboard setelah selesai.

Notifikasi operasional memakai kanal admin bot. Pendaftaran paket di Firebase Spark belum mengaktifkan notifikasi FCM di APK.

## Build lokal

Siapkan Bash, Python 3, Flutter stable, Android SDK, JDK, dan `ANDROID_HOME`. Dari akar repositori pada cabang Android jalankan `bash mobile/build.sh`. Skrip memeriksa kode, tanda tangan APK, dan label aplikasi. Hasilnya berada di `mobile/ITATS-Reminder-Admin-arm64.apk` dan `mobile/ITATS-Reminder-Admin-universal.apk`.
