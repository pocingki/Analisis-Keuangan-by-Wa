"""Fungsi murni untuk angka rupiah (tanpa dependensi luar, mudah dites)."""

import re

_SATUAN = {
    "rb": 1_000, "ribu": 1_000, "k": 1_000,
    "jt": 1_000_000, "juta": 1_000_000,
    "m": 1_000_000_000, "miliar": 1_000_000_000, "milyar": 1_000_000_000,
}

_POLA = re.compile(
    r"(?:rp\.?\s*)?(\d+(?:[.,]\d+)*)\s*(rb|ribu|k|jt|juta|miliar|milyar|m)?\b",
    re.IGNORECASE,
)


def parse_rupiah(teks: str) -> int | None:
    """Ambil nominal rupiah pertama dari teks bebas.

    Contoh: "parkir 5rb" -> 5000, "gaji 8jt" -> 8000000, "1,5jt" -> 1500000,
    "Rp87.500" -> 87500. Mengembalikan None bila tidak ada angka.
    """
    m = _POLA.search(teks)
    if not m:
        return None
    angka, satuan = m.group(1), (m.group(2) or "").lower()
    if satuan:
        # dengan satuan, koma/titik adalah pemisah desimal: 1,5jt / 1.5jt
        nilai = float(angka.replace(",", "."))
        return int(round(nilai * _SATUAN[satuan]))
    # tanpa satuan, titik/koma adalah pemisah ribuan: 87.500 / 87,500
    return int(re.sub(r"[.,]", "", angka))


def format_rupiah(nilai: float | int) -> str:
    """87500 -> 'Rp87.500'."""
    bulat = int(round(nilai))
    tanda = "-" if bulat < 0 else ""
    return f"{tanda}Rp{abs(bulat):,}".replace(",", ".")


def normalisasi_nomor(nomor: str) -> str:
    """'0812-3456 789' / '+62812...' -> '62812...'."""
    digit = re.sub(r"\D", "", nomor)
    if digit.startswith("0"):
        digit = "62" + digit[1:]
    elif digit.startswith("8"):
        digit = "62" + digit
    return digit
