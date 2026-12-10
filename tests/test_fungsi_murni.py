from datetime import date

import pytest

from app.services.costs import HARGA_AWAL, biaya_ai_rp, biaya_meta, biaya_tagih_ai
from app.services.money import format_rupiah, normalisasi_nomor, parse_rupiah
from app.services.replies import ringkasan_tercatat


@pytest.mark.parametrize("teks, nilai", [
    ("parkir 5rb", 5_000),
    ("gaji 8jt", 8_000_000),
    ("terima DP klien 1,5jt via BCA", 1_500_000),
    ("bensin 25k", 25_000),
    ("Rp87.500", 87_500),
    ("belanja 87,500", 87_500),
    ("bayar listrik 450 ribu", 450_000),
    ("modal 2 juta", 2_000_000),
    ("tidak ada angka", None),
])
def test_parse_rupiah(teks, nilai):
    assert parse_rupiah(teks) == nilai


def test_format_rupiah():
    assert format_rupiah(87500) == "Rp87.500"
    assert format_rupiah(1240000) == "Rp1.240.000"
    assert format_rupiah(-5000) == "-Rp5.000"


@pytest.mark.parametrize("masuk, keluar", [
    ("0812-3456-789", "628123456789"),
    ("+62 812 3456 789", "628123456789"),
    ("8123456789", "628123456789"),
])
def test_normalisasi_nomor(masuk, keluar):
    assert normalisasi_nomor(masuk) == keluar


def test_biaya_ai_terra():
    # 3.000 token masuk (tanpa cache) + 400 keluar di Terra
    asli = biaya_ai_rp(HARGA_AWAL["gpt-6.1-terra"], 3_000, 0, 400)
    assert asli == pytest.approx(102.35)
    assert biaya_tagih_ai(asli) == pytest.approx(204.70)


def test_biaya_ai_cache_dipotong_dari_input():
    harga = HARGA_AWAL["gpt-6-luna"]
    tanpa_cache = biaya_ai_rp(harga, 1_000_000, 0, 0)
    dengan_cache = biaya_ai_rp(harga, 1_000_000, 1_000_000, 0)
    assert tanpa_cache == pytest.approx(2_047)
    assert dengan_cache == pytest.approx(205)


def test_biaya_meta_semua_dihitung():
    assert biaya_meta(2_100, 397) == 833_700


def test_ringkasan_tercatat():
    teks = ringkasan_tercatat("#T0142", "pengeluaran", "Belanja Harian", "Indomaret",
                              date(2026, 12, 10), 87_500)
    assert teks.splitlines()[:4] == ["Tercatat #T0142", "Pengeluaran - Belanja Harian",
                                     "Indomaret, 10 Des 2026", "Rp87.500"]
