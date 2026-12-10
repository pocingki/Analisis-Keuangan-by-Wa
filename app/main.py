"""Aplikasi web: webhook SendWia + dashboard reseller."""

import logging
import secrets
from datetime import date

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy import extract, func, select
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import AiUsage, Category, Client, InboundEvent, Member, MetaMessageCost
from app.services import sendwia
from app.services.defaults import KATEGORI_PEMASUKAN, KATEGORI_PENGELUARAN
from app.services.money import format_rupiah, normalisasi_nomor
from app.worker.queue import antrean
from app.worker.tasks import proses_pesan, sinkron_kategori

log = logging.getLogger(__name__)
app = FastAPI(title="Bot Keuangan WhatsApp")
templates = Jinja2Templates(directory="app/dashboard/templates")
templates.env.filters["rupiah"] = format_rupiah
basic = HTTPBasic()


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict:
    return {"ok": True}


# ---------- webhook ----------

@app.post("/webhook/sendwia")
async def webhook_sendwia(request: Request) -> dict:
    s = get_settings()
    if not sendwia.verifikasi_webhook(request.headers.get(s.sendwia_webhook_header)):
        raise HTTPException(401, "verifikasi gagal")
    payload = await request.json()
    try:
        pesan = sendwia.parse_pesan_masuk(payload)
    except ValueError:
        log.warning("payload SendWia tidak dikenali (cek app/services/sendwia.py)")
        return {"ok": True}  # tetap 2xx supaya tidak dikirim ulang terus
    if not pesan:
        return {"ok": True}
    with SessionLocal() as db:
        event = InboundEvent(wa_message_id=pesan.message_id, nomor_pengirim=pesan.nomor,
                             jenis_pesan=pesan.jenis, payload=sendwia.payload_tanpa_media(payload))
        db.add(event)
        try:
            db.commit()
        except IntegrityError:
            return {"ok": True}  # duplikat
        antrean.enqueue(proses_pesan, event.id, pesan.media_url)
    return {"ok": True}


# ---------- dashboard reseller ----------

def login(cred: HTTPBasicCredentials = Depends(basic)) -> str:
    s = get_settings()
    if not s.dashboard_password:
        raise HTTPException(503, "DASHBOARD_PASSWORD belum diisi")
    ok = secrets.compare_digest(cred.username, s.dashboard_user) and \
        secrets.compare_digest(cred.password, s.dashboard_password)
    if not ok:
        raise HTTPException(401, "login salah", headers={"WWW-Authenticate": "Basic"})
    return cred.username


@app.get("/")
def ringkasan(request: Request, bulan: str | None = None, _: str = Depends(login)):
    hari_ini = date.today()
    tahun, bln = (int(x) for x in (bulan or f"{hari_ini:%Y-%m}").split("-"))
    with SessionLocal() as db:
        clients = db.scalars(select(Client).order_by(Client.nama)).all()

        def per_client(model, kolom):
            q = (select(model.client_id, func.count(), func.coalesce(func.sum(kolom), 0))
                 .where(extract("year", model.waktu) == tahun, extract("month", model.waktu) == bln)
                 .group_by(model.client_id))
            return {cid: (n, float(total)) for cid, n, total in db.execute(q)}

        ai_ = per_client(AiUsage, AiUsage.biaya_tagih_rp)  # hanya biaya x2, bukan biaya asli
        meta = per_client(MetaMessageCost, MetaMessageCost.biaya_tagih_rp)
    baris = []
    for c in clients:
        a, mt = ai_.get(c.id, (0, 0.0)), meta.get(c.id, (0, 0.0))
        baris.append({"client": c, "ai_n": a[0], "ai_rp": a[1], "meta_n": mt[0], "meta_rp": mt[1],
                      "total": a[1] + mt[1]})
    total = {k: sum(b[k] for b in baris) for k in ("ai_rp", "meta_rp", "total")}
    return templates.TemplateResponse(request, "ringkasan.html", {
        "baris": baris, "total": total, "bulan": f"{tahun:04d}-{bln:02d}"})


@app.get("/pelanggan/{client_id}")
def detail(request: Request, client_id: int, _: str = Depends(login)):
    with SessionLocal() as db:
        c = db.get(Client, client_id)
        if not c:
            raise HTTPException(404)
        members = db.scalars(select(Member).where(Member.client_id == client_id).order_by(Member.id)).all()
    return templates.TemplateResponse(request, "detail.html", {"c": c, "members": members})


@app.post("/pelanggan")
def tambah_pelanggan(nama: str = Form(...), spreadsheet_id: str = Form(""), drive_folder_id: str = Form(""),
                     _: str = Depends(login)):
    with SessionLocal() as db:
        c = Client(nama=nama, spreadsheet_id=spreadsheet_id or None, drive_folder_id=drive_folder_id or None)
        db.add(c)
        db.flush()
        db.add_all([Category(client_id=c.id, nama=n, jenis="pengeluaran") for n in KATEGORI_PENGELUARAN])
        db.add_all([Category(client_id=c.id, nama=n, jenis="pemasukan") for n in KATEGORI_PEMASUKAN])
        db.commit()
        if c.spreadsheet_id:
            antrean.enqueue(sinkron_kategori, c.id)
        return RedirectResponse(f"/pelanggan/{c.id}", status_code=303)


@app.post("/pelanggan/{client_id}/ubah")
def ubah_pelanggan(client_id: int, nama: str = Form(...), spreadsheet_id: str = Form(""),
                   drive_folder_id: str = Form(""), aktif: str = Form(""), _: str = Depends(login)):
    with SessionLocal() as db:
        c = db.get(Client, client_id)
        c.nama, c.aktif = nama, aktif == "on"
        c.spreadsheet_id, c.drive_folder_id = spreadsheet_id or None, drive_folder_id or None
        db.commit()
    return RedirectResponse(f"/pelanggan/{client_id}", status_code=303)


@app.post("/pelanggan/{client_id}/nomor")
def tambah_nomor(client_id: int, nomor: str = Form(...), nama: str = Form(""), _: str = Depends(login)):
    nomor = normalisasi_nomor(nomor)
    with SessionLocal() as db:
        ada = db.scalar(select(Member).where(Member.nomor_wa == nomor))
        if ada and ada.client_id != client_id:
            raise HTTPException(400, "Nomor sudah terdaftar di pelanggan lain")
        if ada:
            ada.aktif = True
        else:
            db.add(Member(client_id=client_id, nomor_wa=nomor, nama=nama or None, ditambahkan_oleh="dashboard"))
        db.commit()
    return RedirectResponse(f"/pelanggan/{client_id}", status_code=303)


@app.post("/nomor/{member_id}/status")
def status_nomor(member_id: int, aktif: str = Form(""), _: str = Depends(login)):
    with SessionLocal() as db:
        m = db.get(Member, member_id)
        m.aktif = aktif == "on"
        db.commit()
        return RedirectResponse(f"/pelanggan/{m.client_id}", status_code=303)
