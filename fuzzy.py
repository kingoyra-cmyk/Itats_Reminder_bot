"""Fuzzy Sugeno orde nol untuk urgensi keseluruhan tugas."""
from math import isfinite


def baca_jam(teks: str) -> float:
    jam = float(teks.replace(",", "."))
    if not isfinite(jam) or jam < 0:
        raise ValueError("Sisa jam harus nol atau positif")
    return jam


def derajat_banyak(jumlah: int) -> float:
    # 1 tugas sepenuhnya sedikit, 5 atau lebih sepenuhnya banyak.
    return (min(max(jumlah, 1), 5) - 1) / 4


def beban_tugas(jumlah: int) -> str:
    """Sugeno satu input untuk pengingat tanpa informasi deadline."""
    if jumlah <= 0:
        return "Tidak ada tugas yang perlu diprioritaskan."
    banyak = derajat_banyak(jumlah)
    sedikit = 1 - banyak
    # Dua bobot berjumlah 1. Konsekuen sedikit = 20, banyak = 90.
    skor = round(sedikit * 20 + banyak * 90)
    tingkat = "Ringan" if skor < 40 else "Sedang" if skor < 70 else "Berat"
    return (f"Beban tugas (Fuzzy Sugeno) *{tingkat}* ({skor}/100)\n"
            "Untuk cek urgensi, ketik /cek 6 jika deadline terdekat 6 jam lagi.")


def urgensi(jumlah: int, jam: float) -> str:
    if jumlah < 0 or not isfinite(jam) or jam < 0:
        raise ValueError("Input tidak valid")
    if jumlah == 0:
        return "Tidak ada tugas yang perlu diprioritaskan."

    banyak = derajat_banyak(jumlah)
    sedikit = 1 - banyak
    # <= 6 jam sepenuhnya dekat, >= 48 jam sepenuhnya jauh.
    dekat = max(0, min(1, (48 - jam) / 42))
    jauh = 1 - dekat

    # Bobot aturan (AND perkalian) dan nilai keluaran konstan.
    aturan = [
        (sedikit * jauh, 20),
        (banyak * jauh, 50),
        (sedikit * dekat, 70),
        (banyak * dekat, 90),
    ]
    skor = round(sum(w * nilai for w, nilai in aturan) / sum(w for w, _ in aturan))
    tingkat = "Rendah" if skor < 40 else "Sedang" if skor < 70 else "Tinggi"
    return (f"Deadline terdekat dalam {jam:g} jam.\n"
            f"Urgensi tugas (Fuzzy Sugeno) *{tingkat}* ({skor}/100)")
