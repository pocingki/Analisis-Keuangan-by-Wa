"""Format teks balasan bot. Satu balasan per kejadian, untuk menekan biaya pesan Meta."""

from datetime import date

from app.services.money import format_rupiah

_BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def tanggal_pendek(t: date) -> str:
    return f"{t.day} {_BULAN[t.month - 1]} {t.year}"


def ringkasan_tercatat(kode: str, jenis: str, kategori: str, merchant: str | None,
                        tanggal: date, nominal: int, perlu_dicek: bool = False) -> str:
    baris = [
        f"Tercatat {kode}",
        f"{jenis.capitalize()} - {kategori}",
        f"{merchant + ', ' if merchant else ''}{tanggal_pendek(tanggal)}",
        format_rupiah(nominal),
    ]
    if perlu_dicek:
        baris.append("Mohon dicek, sebagian isi struk kurang jelas terbaca.")
    baris.append("")
    baris.append(f'Balas "batal" untuk membatalkan, atau "ubah {kode} ..." untuk koreksi.')
    return "\n".join(baris)


def ringkasan_gabungan(items: list[tuple[str, str, int]]) -> str:
    """Satu balasan untuk beberapa transaksi beruntun: [(kode, keterangan, nominal)]."""
    baris = [f"Tercatat {len(items)} transaksi:"]
    baris += [f"{k} {ket} {format_rupiah(n)}" for k, ket, n in items]
    baris.append("")
    baris.append('Balas "batal #kode" atau "ubah #kode ..." bila ada yang salah.')
    return "\n".join(baris)
