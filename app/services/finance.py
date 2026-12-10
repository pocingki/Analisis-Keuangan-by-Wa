"""Query keuangan per client. Semua angka jawaban bot berasal dari sini."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Category, Transaction


def _periode(mulai: str, akhir: str) -> tuple[date, date]:
    return date.fromisoformat(mulai), date.fromisoformat(akhir)


def _dasar(client_id: int, mulai: date, akhir: date):
    return (Transaction.client_id == client_id, Transaction.status == "aktif",
            Transaction.tanggal >= mulai, Transaction.tanggal <= akhir)


def ringkasan(db: Session, client_id: int, mulai: str, akhir: str) -> dict:
    a, b = _periode(mulai, akhir)
    rows = db.execute(
        select(Transaction.jenis, func.sum(Transaction.nominal), func.count())
        .where(*_dasar(client_id, a, b)).group_by(Transaction.jenis)
    ).all()
    total = {j: (int(s or 0), n) for j, s, n in rows}
    masuk, keluar = total.get("pemasukan", (0, 0)), total.get("pengeluaran", (0, 0))
    return {"periode": [mulai, akhir], "pemasukan": masuk[0], "jumlah_pemasukan": masuk[1],
            "pengeluaran": keluar[0], "jumlah_pengeluaran": keluar[1], "saldo": masuk[0] - keluar[0]}


def total_per_kategori(db: Session, client_id: int, mulai: str, akhir: str, jenis: str) -> dict:
    a, b = _periode(mulai, akhir)
    rows = db.execute(
        select(func.coalesce(Category.nama, "Lainnya"), func.sum(Transaction.nominal), func.count())
        .select_from(Transaction).outerjoin(Category, Transaction.category_id == Category.id)
        .where(*_dasar(client_id, a, b), Transaction.jenis == jenis)
        .group_by(Category.nama).order_by(func.sum(Transaction.nominal).desc())
    ).all()
    total = sum(int(s or 0) for _, s, _ in rows)
    return {"periode": [mulai, akhir], "jenis": jenis, "total": total,
            "kategori": [{"kategori": k, "total": int(s or 0), "jumlah": n,
                          "persen": round(100 * int(s or 0) / total, 1) if total else 0}
                         for k, s, n in rows]}


def daftar_transaksi(db: Session, client_id: int, mulai: str, akhir: str,
                     kategori: str | None = None, jenis: str | None = None) -> dict:
    a, b = _periode(mulai, akhir)
    q = (select(Transaction).outerjoin(Category, Transaction.category_id == Category.id)
         .where(*_dasar(client_id, a, b)))
    if kategori:
        q = q.where(Category.nama.ilike(kategori))
    if jenis:
        q = q.where(Transaction.jenis == jenis)
    rows = db.scalars(q.order_by(Transaction.tanggal.desc(), Transaction.id.desc()).limit(20)).all()
    return {"transaksi": [{"kode": t.kode, "tanggal": t.tanggal.isoformat(), "jenis": t.jenis,
                           "kategori": t.category.nama if t.category else "Lainnya",
                           "keterangan": t.merchant or t.keterangan, "nominal": t.nominal}
                          for t in rows]}


ALAT = {"ringkasan": ringkasan, "total_per_kategori": total_per_kategori,
        "daftar_transaksi": daftar_transaksi}


def jalankan_alat(db: Session, client_id: int, nama: str, args: dict) -> dict:
    """Dipanggil AI saat tanya jawab. client_id selalu dari pengirim, bukan dari AI."""
    fungsi = ALAT.get(nama)
    if not fungsi:
        return {"error": f"alat {nama} tidak ada"}
    try:
        return fungsi(db, client_id, **args)
    except (TypeError, ValueError) as e:
        return {"error": str(e)}
