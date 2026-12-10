"""Job antrean. Jalankan worker dengan: rq worker bot --with-scheduler"""

import logging
import uuid
from datetime import timedelta

from rq import Retry

from app.config import get_settings
from app.db import SessionLocal
from app.models import Category, Client, InboundEvent, Member, MetaMessageCost, Receipt, Transaction
from app.services import google, sendwia
from app.services.costs import biaya_meta
from app.worker.queue import antrean

log = logging.getLogger(__name__)


def proses_pesan(event_id: int, media_url: str | None = None) -> None:
    """Proses satu pesan masuk. media_url hanya lewat argumen job, tidak pernah disimpan."""
    from app.handlers.router import tangani

    with SessionLocal() as db:
        event = db.get(InboundEvent, event_id)
        if not event or event.status_proses != "baru":
            return
        event.status_proses = "diproses"
        db.commit()
        try:
            tangani(db, event, media_url)
            event.status_proses = "selesai"
        except Exception:
            event.status_proses = "gagal"
            log.exception("gagal memproses event %s", event_id)
            raise
        finally:
            db.commit()


def jadwalkan_balasan(client_id: int, nomor: str, teks: str) -> None:
    antrean.enqueue(kirim_balasan, client_id, nomor, teks, retry=Retry(max=3, interval=[10, 30, 60]))


def kirim_balasan(client_id: int, nomor: str, teks: str) -> None:
    try:
        msg_id = sendwia.kirim_teks(nomor, teks)
    except sendwia.BatasKirim as e:
        antrean.enqueue_in(timedelta(seconds=e.retry_after), kirim_balasan, client_id, nomor, teks)
        return
    tarif = get_settings().tarif_meta_layanan_rp
    with SessionLocal() as db:
        db.add(MetaMessageCost(client_id=client_id, wa_message_id=msg_id or f"lokal-{uuid.uuid4()}",
                               tarif_rp=tarif, biaya_tagih_rp=biaya_meta(1, tarif)))
        db.commit()


def jadwalkan_sinkron(transaction_id: int) -> None:
    antrean.enqueue(sinkron_transaksi, transaction_id, retry=Retry(max=5, interval=[30, 60, 120, 300, 600]))


def sinkron_transaksi(transaction_id: int) -> None:
    with SessionLocal() as db:
        t = db.get(Transaction, transaction_id)
        client = db.get(Client, t.client_id)
        if not client.spreadsheet_id:
            return
        kategori = db.get(Category, t.category_id).nama if t.category_id else "Lainnya"
        pencatat = (db.get(Member, t.member_id).nama or "") if t.member_id else ""
        link = db.get(Receipt, t.receipt_id).drive_link if t.receipt_id else None
        baris = google.baris_transaksi(t, kategori, pencatat, link)
        if t.sheet_row:
            google.perbarui_baris(client.spreadsheet_id, t.sheet_row, baris)
        else:
            t.sheet_row = google.tambah_baris(client.spreadsheet_id, baris)
        t.sync_status = "ok"
        db.commit()


def sinkron_kategori(client_id: int) -> None:
    with SessionLocal() as db:
        client = db.get(Client, client_id)
        if not client.spreadsheet_id:
            return
        rows = db.query(Category).filter_by(client_id=client_id, aktif=True).order_by(Category.jenis, Category.nama)
        google.tulis_kategori(client.spreadsheet_id, [(c.nama, c.jenis) for c in rows])
