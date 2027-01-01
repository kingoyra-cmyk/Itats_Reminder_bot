# ITATS Reminder Admin · Android 1.0.2

Cabang `mobile/admin-android` digunakan untuk membangun APK admin. Untuk kode bot yang digunakan di server, lihat [cabang main](https://github.com/kingoyra-cmyk/Itats_Reminder_bot/tree/main). Salinan backend di cabang Android berbeda dari versi produksi.

**[Panduan instalasi dan pengujian](mobile/README.md)** · [Build Android](https://github.com/kingoyra-cmyk/Itats_Reminder_bot/actions/workflows/admin-android.yml) · [Panduan bot dan daftar perintah](https://github.com/kingoyra-cmyk/Itats_Reminder_bot/blob/main/README.md)

## Struktur aplikasi

```text
.
├── .github/
│   └── workflows/
│       └── admin-android.yml   # Build dan unggah kedua APK
└── mobile/
    ├── main.dart              # WebView, tema, navigasi, kunci perangkat
    ├── build.sh               # Konfigurasi Android dan verifikasi APK
    ├── README.md              # Panduan pengguna dan pengembang
    └── .gitignore             # Berkas lokal yang tidak disimpan di Git
```

## Versi 1.0.2

Nama aplikasi sekarang **ITATS Reminder Admin**. Refresh memakai kembali WebView. Pemuatan yang macet dapat dicoba ulang setelah 25 detik. Pilih ARM64 untuk HP Android 64-bit yang kompatibel atau universal jika arsitektur perangkat belum diketahui.

APK tersedia sebagai artefak GitHub Actions selama 7 hari. Perubahan isi dashboard web dapat tampil setelah refresh. Perubahan aplikasi Android seperti nama launcher memerlukan instalasi APK baru.
