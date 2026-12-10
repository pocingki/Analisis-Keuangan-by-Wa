"""Logika utama: dari pesan masuk sampai transaksi tersimpan dan balasan terjadwal."""

import logging
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    AiUsage, AuditLog, Category, Client, ConversationState, InboundEvent, Member, ModelPrice,
    Receipt, Transaction, TransactionItem,
)
from app.services import ai, finance, google, sendwia
from app.services.costs import HARGA_AWAL, HargaModel, biaya_ai_rp, biaya_tagih_ai
from app.services.defaults import TEKS_BANTUAN
from app.services.money import format_rupiah, normalisasi_nomor, parse_rupiah
from app.services.replies import ringkasan_tercatat
from app.worker.tasks import jadwalkan_balasan, jadwalkan_sinkron, sinkron_kategori
from app.worker.queue import antrean

log = logging.getLogger(__name__)
POLA_KODE = re.compile(r"#?T\d{4,}", re.IGNORECASE)


# ---------- bantu ----------

def _member_aktif(db: Session, nomor: str) -> Member | None:
    return db.scalar(
        select(Member).join(Client).where(Member.nomor_wa == nomor, Member.aktif, Client.aktif)
    )


def _harga(db: Session, model: str) -> HargaModel:
    p = db.scalar(select(ModelPrice).where(ModelPrice.model == model)
                  .order_by(ModelPrice.berlaku_mulai.desc()))
    if p:
        return HargaModel(p.harga_input_rp, p.harga_cache_rp, p.harga_output_rp)
    return HARGA_AWAL[model]


def _catat_ai(db: Session, client_id: int, jenis: str, p: ai.Pemakaian) -> None:
    asli = biaya_ai_rp(_harga(db, p.model), p.token_masuk, p.token_cache, p.token_keluar)
    db.add(AiUsage(client_id=client_id, jenis=jenis, model=p.model, token_masuk=p.token_masuk,
                   token_cache=p.token_cache, token_keluar=p.token_keluar, biaya_asli_rp=asli,
                   biaya_tagih_rp=biaya_tagih_ai(asli, get_settings().pengali_ai)))


def _audit(db: Session, m: Member, aksi: str, objek: str, sebelum=None, sesudah=None) -> None:
    db.add(AuditLog(client_id=m.client_id, member_id=m.id, aksi=aksi, objek=objek,
                    sebelum=sebelum, sesudah=sesudah))


def _kategori(db: Session, client_id: int, nama: str | None, jenis: str) -> Category | None:
    q = select(Category).where(Category.client_id == client_id, Category.aktif,
                               Category.jenis.in_([jenis, "keduanya"]))
    if nama:
        c = db.scalar(q.where(Category.nama.ilike(nama)))
        if c:
            return c
    return db.scalar(q.where(Category.nama == "Lainnya"))


def _nama_kategori(db: Session, client_id: int, jenis: str) -> list[str]:
    return list(db.scalars(select(Category.nama).where(
        Category.client_id == client_id, Category.aktif, Category.jenis.in_([jenis, "keduanya"]))))


def _kode_baru(db: Session, client_id: int) -> str:
    client = db.scalar(select(Client).where(Client.id == client_id).with_for_update())
    client.kode_terakhir += 1
    return f"#T{client.kode_terakhir:04d}"


def _transaksi_by_kode(db: Session, client_id: int, kode: str) -> Transaction | None:
    kode = "#" + kode.lstrip("#").upper()
    return db.scalar(select(Transaction).where(Transaction.client_id == client_id, Transaction.kode == kode))


def _simpan_state(db: Session, m: Member, t: Transaction) -> None:
    st = db.get(ConversationState, m.id) or ConversationState(member_id=m.id)
    st.transaksi_terakhir_id = t.id
    db.merge(st)


def _tanggal(nilai: str | None) -> date:
    try:
        return date.fromisoformat(nilai) if nilai else date.today()
    except ValueError:
        return date.today()


def _buat_transaksi(db: Session, m: Member, data: dict, sumber: str,
                    receipt: Receipt | None = None) -> Transaction:
    jenis = data.get("jenis") if data.get("jenis") in ("pemasukan", "pengeluaran") else "pengeluaran"
    kat = _kategori(db, m.client_id, data.get("kategori"), jenis)
    t = Transaction(
        kode=_kode_baru(db, m.client_id), client_id=m.client_id, member_id=m.id,
        tanggal=_tanggal(data.get("tanggal")), jenis=jenis, category_id=kat.id if kat else None,
        keterangan=data.get("keterangan"), merchant=data.get("merchant"), nominal=int(data["nominal"]),
        metode_bayar=data.get("metode_bayar"), sumber=sumber, receipt_id=receipt.id if receipt else None,
    )
    db.add(t)
    db.flush()
    for it in data.get("items") or []:
        db.add(TransactionItem(transaction_id=t.id, nama_item=str(it.get("nama", ""))[:200],
                               qty=it.get("qty"), harga=it.get("harga")))
    _simpan_state(db, m, t)
    _audit(db, m, "catat", t.kode, sesudah={"nominal": t.nominal, "jenis": t.jenis})
    return t


def _balas(m: Member, teks: str) -> None:
    jadwalkan_balasan(m.client_id, m.nomor_wa, teks)


# ---------- pintu masuk ----------

def tangani(db: Session, event: InboundEvent, media_url: str | None) -> None:
    m = _member_aktif(db, event.nomor_pengirim)
    if not m:
        return  # nomor tidak terdaftar: diam, tidak diproses AI
    pesan = sendwia.parse_pesan_masuk(event.payload)
    if media_url and pesan.jenis in ("image", "document"):
        _proses_struk(db, m, media_url, pesan.mime_type)
    elif pesan.teks.strip():
        _proses_teks(db, m, pesan.teks.strip())
    db.commit()


def _proses_struk(db: Session, m: Member, media_url: str, mime: str | None) -> None:
    client = db.get(Client, m.client_id)
    try:
        isi, ctype = sendwia.unduh_media(media_url)
    except Exception:
        log.warning("gagal unduh media untuk member %s", m.id)  # URL sengaja tidak dicatat
        _balas(m, "Foto gagal diterima. Mohon kirim ulang fotonya.")
        return
    mime = mime or ctype
    data, pemakaian = ai.baca_struk(isi, mime, _nama_kategori(db, m.client_id, "pengeluaran"))
    _catat_ai(db, m.client_id, "struk", pemakaian)

    receipt = Receipt(client_id=m.client_id, member_id=m.id, ocr_json=data, confidence=data.get("confidence"))
    db.add(receipt)
    db.flush()
    if not data.get("total"):
        db.commit()
        _balas(m, "Nominal di foto tidak terbaca. Mohon ketik nominalnya, misalnya \"belanja Indomaret 87rb\".")
        return

    t = _buat_transaksi(db, m, {**data, "nominal": data["total"], "keterangan": data.get("merchant")},
                        "struk", receipt)
    if client.drive_folder_id:
        file_id, link = google.unggah_foto(client.drive_folder_id, f"{t.kode.lstrip('#')}_{t.tanggal}.jpg", isi, mime)
        receipt.drive_file_id, receipt.drive_link = file_id, link
    db.commit()
    jadwalkan_sinkron(t.id)
    kat = db.get(Category, t.category_id).nama if t.category_id else "Lainnya"
    _balas(m, ringkasan_tercatat(t.kode, t.jenis, kat, t.merchant, t.tanggal, t.nominal,
                                 perlu_dicek=(data.get("confidence") or 0) < 0.7))


def _proses_teks(db: Session, m: Member, teks: str) -> None:
    rendah = teks.lower()
    if rendah in ("bantuan", "menu", "help"):
        _balas(m, TEKS_BANTUAN)
        return
    if rendah.startswith("batal"):
        _batal(db, m, teks)
        return

    data, pemakaian = ai.pahami_teks(teks, _nama_kategori(db, m.client_id, "pengeluaran"),
                                     _nama_kategori(db, m.client_id, "pemasukan"), date.today())
    _catat_ai(db, m.client_id, "teks", pemakaian)
    intent = data.get("intent")
    if intent == "catat":
        _catat_manual(db, m, data.get("transaksi") or [])
    elif intent == "tanya":
        _tanya(db, m, teks)
    elif intent == "aksi":
        _aksi(db, m, data.get("aksi"), data.get("args") or {})
    elif intent == "koreksi":
        _koreksi(db, m, data)
    elif intent == "tanya_balik":
        _balas(m, data.get("pertanyaan") or "Bisa diperjelas nominal dan jenisnya?")
    else:
        _balas(m, 'Maaf, saya belum paham. Ketik "bantuan" untuk melihat cara pakai.')


# ---------- jenis pesan ----------

def _catat_manual(db: Session, m: Member, daftar: list[dict]) -> None:
    hasil = []
    for d in daftar:
        if not d.get("nominal"):
            continue
        hasil.append(_buat_transaksi(db, m, d, "manual"))
    if not hasil:
        _balas(m, "Nominalnya belum ada. Contoh: \"parkir 5rb\".")
        return
    db.commit()
    for t in hasil:
        jadwalkan_sinkron(t.id)
    if len(hasil) == 1:
        t = hasil[0]
        kat = db.get(Category, t.category_id).nama if t.category_id else "Lainnya"
        _balas(m, ringkasan_tercatat(t.kode, t.jenis, kat, None, t.tanggal, t.nominal))
    else:
        from app.services.replies import ringkasan_gabungan
        _balas(m, ringkasan_gabungan([(t.kode, t.keterangan or "", t.nominal) for t in hasil]))


def _batal(db: Session, m: Member, teks: str) -> None:
    kode = POLA_KODE.search(teks)
    if kode:
        t = _transaksi_by_kode(db, m.client_id, kode.group(0))
    else:
        st = db.get(ConversationState, m.id)
        t = db.get(Transaction, st.transaksi_terakhir_id) if st and st.transaksi_terakhir_id else None
    if not t or t.status == "dibatalkan":
        _balas(m, "Transaksi tidak ditemukan atau sudah dibatalkan.")
        return
    t.status = "dibatalkan"
    _audit(db, m, "batal", t.kode)
    db.commit()
    jadwalkan_sinkron(t.id)
    _balas(m, f"{t.kode} ({format_rupiah(t.nominal)}) dibatalkan.")


def _koreksi(db: Session, m: Member, data: dict) -> None:
    t = _transaksi_by_kode(db, m.client_id, str(data.get("kode") or ""))
    field, nilai = data.get("field"), data.get("nilai")
    if not t:
        _balas(m, "Kode transaksi tidak ditemukan.")
        return
    sebelum = {field: str(getattr(t, field, ""))}
    if field == "nominal":
        n = nilai if isinstance(nilai, int) else parse_rupiah(str(nilai))
        if not n:
            _balas(m, "Nominal koreksi tidak terbaca.")
            return
        t.nominal = int(n)
    elif field == "kategori":
        kat = _kategori(db, m.client_id, str(nilai), t.jenis)
        t.category_id = kat.id if kat else None
    elif field == "tanggal":
        t.tanggal = _tanggal(str(nilai))
    elif field in ("keterangan", "metode_bayar"):
        setattr(t, field, str(nilai))
    elif field == "jenis" and nilai in ("pemasukan", "pengeluaran"):
        t.jenis = nilai
    else:
        _balas(m, "Bagian yang ingin dikoreksi belum jelas.")
        return
    _audit(db, m, "koreksi", t.kode, sebelum=sebelum, sesudah={field: str(nilai)})
    db.commit()
    jadwalkan_sinkron(t.id)
    _balas(m, f"{t.kode} diperbarui: {field} sekarang {format_rupiah(t.nominal) if field == 'nominal' else nilai}.")


def _tanya(db: Session, m: Member, teks: str) -> None:
    jawaban, pemakaian = ai.jawab_pertanyaan(
        teks, date.today(), lambda nama, args: finance.jalankan_alat(db, m.client_id, nama, args))
    for p in pemakaian:
        _catat_ai(db, m.client_id, "tanya", p)
    _balas(m, jawaban)


def _laporan(db: Session, m: Member, mulai: str, akhir: str) -> str:
    r = finance.ringkasan(db, m.client_id, mulai, akhir)
    k = finance.total_per_kategori(db, m.client_id, mulai, akhir, "pengeluaran")
    baris = [f"Laporan {mulai} s.d. {akhir}",
             f"Pemasukan: {format_rupiah(r['pemasukan'])}",
             f"Pengeluaran: {format_rupiah(r['pengeluaran'])}",
             f"Saldo: {format_rupiah(r['saldo'])}"]
    if k["kategori"]:
        baris.append("")
        baris.append("Pengeluaran terbesar:")
        baris += [f"- {x['kategori']}: {format_rupiah(x['total'])} ({x['persen']}%)" for x in k["kategori"][:5]]
    return "\n".join(baris)


def _aksi(db: Session, m: Member, aksi: str | None, args: dict) -> None:
    cid = m.client_id
    client = db.get(Client, cid)
    if aksi == "tambah_kategori" and args.get("nama"):
        jenis = args.get("jenis") if args.get("jenis") in ("pemasukan", "pengeluaran") else "pengeluaran"
        db.add(Category(client_id=cid, nama=args["nama"], jenis=jenis))
        _audit(db, m, "tambah_kategori", args["nama"])
        db.commit()
        antrean.enqueue(sinkron_kategori, cid)
        _balas(m, f"Kategori {args['nama']} ditambahkan.")
    elif aksi == "ganti_kategori" and args.get("lama") and args.get("baru"):
        c = db.scalar(select(Category).where(Category.client_id == cid, Category.nama.ilike(args["lama"])))
        if not c:
            _balas(m, f"Kategori {args['lama']} tidak ditemukan.")
            return
        c.nama = args["baru"]
        _audit(db, m, "ganti_kategori", args["lama"], sesudah={"nama": args["baru"]})
        db.commit()
        antrean.enqueue(sinkron_kategori, cid)
        _balas(m, f"Kategori {args['lama']} diganti menjadi {args['baru']}.")
    elif aksi == "hapus_kategori" and args.get("nama"):
        c = db.scalar(select(Category).where(Category.client_id == cid, Category.nama.ilike(args["nama"])))
        if not c:
            _balas(m, f"Kategori {args['nama']} tidak ditemukan.")
            return
        c.aktif = False
        _audit(db, m, "hapus_kategori", c.nama)
        db.commit()
        antrean.enqueue(sinkron_kategori, cid)
        _balas(m, f"Kategori {c.nama} dinonaktifkan. Transaksi lama tetap tersimpan.")
    elif aksi == "tambah_anggota" and args.get("nomor"):
        nomor = normalisasi_nomor(str(args["nomor"]))
        ada = db.scalar(select(Member).where(Member.nomor_wa == nomor))
        if ada and ada.client_id != cid:
            _balas(m, "Nomor itu sudah terdaftar di tempat lain.")
            return
        if ada:
            ada.aktif = True
        else:
            db.add(Member(client_id=cid, nomor_wa=nomor, nama=args.get("nama"), ditambahkan_oleh=m.nomor_wa))
        _audit(db, m, "tambah_anggota", nomor)
        db.commit()
        _balas(m, f"Nomor {nomor} sekarang bisa memakai bot ini.")
    elif aksi == "hapus_anggota" and args.get("nomor"):
        nomor = normalisasi_nomor(str(args["nomor"]))
        x = db.scalar(select(Member).where(Member.client_id == cid, Member.nomor_wa == nomor))
        if not x:
            _balas(m, "Nomor itu tidak terdaftar.")
            return
        x.aktif = False
        _audit(db, m, "hapus_anggota", nomor)
        db.commit()
        _balas(m, f"Nomor {nomor} dinonaktifkan.")
    elif aksi == "link_sheet":
        _balas(m, google.link_sheet(client.spreadsheet_id) if client.spreadsheet_id else "Sheet belum disiapkan.")
    elif aksi == "minta_foto" and args.get("kode"):
        t = _transaksi_by_kode(db, cid, str(args["kode"]))
        r = db.get(Receipt, t.receipt_id) if t and t.receipt_id else None
        _balas(m, f"Foto {t.kode}: {r.drive_link}" if r and r.drive_link else "Foto untuk kode itu tidak ditemukan.")
    elif aksi == "laporan":
        hari_ini = date.today()
        mulai = args.get("mulai") or hari_ini.replace(day=1).isoformat()
        akhir = args.get("akhir") or hari_ini.isoformat()
        _balas(m, _laporan(db, m, mulai, akhir))
    else:
        _balas(m, 'Permintaan itu belum didukung. Ketik "bantuan" untuk melihat yang bisa dilakukan.')
