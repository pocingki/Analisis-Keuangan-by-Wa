"""Perhitungan biaya AI (Helipod) dan biaya pesan Meta. Fungsi murni."""

from dataclasses import dataclass


@dataclass(frozen=True)
class HargaModel:
    """Harga Helipod per 1 juta token, dalam rupiah."""

    input_rp: float
    cache_rp: float
    output_rp: float


# Harga dari helipod.io/en/ai-gateway per 10 Des 2026. Bisa berubah:
# nilai di tabel model_prices yang dipakai saat aplikasi berjalan.
HARGA_AWAL: dict[str, HargaModel] = {
    "gpt-6.1-terra": HargaModel(20_470, 1_024, 102_350),
    "gpt-6-luna": HargaModel(2_047, 205, 10_235),
}


def biaya_ai_rp(harga: HargaModel, token_masuk: int, token_cache: int, token_keluar: int) -> float:
    """Biaya asli satu panggilan AI. token_masuk sudah termasuk token cache."""
    biasa = max(token_masuk - token_cache, 0)
    return (biasa * harga.input_rp + token_cache * harga.cache_rp + token_keluar * harga.output_rp) / 1_000_000


def biaya_tagih_ai(biaya_asli: float, pengali: float = 2.0) -> float:
    """Biaya AI yang ditampilkan ke reseller."""
    return biaya_asli * pengali


def biaya_meta(jumlah_balasan: int, tarif_rp: float) -> float:
    """Biaya pesan Meta untuk dashboard: semua balasan dihitung tarif normal."""
    return jumlah_balasan * tarif_rp
