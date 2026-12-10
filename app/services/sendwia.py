"""Adapter SendWia (WhatsApp Official, paket Developer).

PENTING: struktur payload webhook `conversation.message.received` dan endpoint kirim pesan
SendWia BELUM dikonfirmasi (dokumentasi ada di dashboard: Developer > API Docs).
Semua asumsi format dikumpulkan di file ini saja, supaya cukup file ini yang diubah
setelah contoh payload asli didapat. Bagian yang wajib dicek ditandai `CEK API DOCS`.

Yang sudah dikonfirmasi CS SendWia (10 Des 2026):
- Event pesan masuk: conversation.message.received (teks dan media).
- Media dikirim sebagai URL unduhan dari server SendWia, berlaku 24 jam.
- Autentikasi API memakai header X-API-KEY.
- Biaya per pesan tidak dikirim lewat webhook.
"""

import hmac
from dataclasses import dataclass, field

import httpx

from app.config import get_settings
from app.services.money import normalisasi_nomor

EVENT_PESAN_MASUK = "conversation.message.received"


@dataclass
class PesanMasuk:
    message_id: str
    nomor: str  # format 62...
    jenis: str  # text | image | document | lainnya
    teks: str = ""
    media_url: str | None = None  # JANGAN disimpan atau dicatat di log
    mime_type: str | None = None
    mentah: dict = field(default_factory=dict, repr=False)


def _ambil(d: dict, *kunci_kunci: str):
    """Ambil nilai pertama yang ada dari beberapa kemungkinan nama kunci (termasuk 'a.b')."""
    for kunci in kunci_kunci:
        nilai = d
        for bagian in kunci.split("."):
            if not isinstance(nilai, dict) or bagian not in nilai:
                nilai = None
                break
            nilai = nilai[bagian]
        if nilai not in (None, ""):
            return nilai
    return None


def parse_pesan_masuk(payload: dict) -> PesanMasuk | None:
    """Ubah payload webhook menjadi PesanMasuk. None bila bukan pesan masuk.

    CEK API DOCS: nama kunci di bawah adalah tebakan sementara yang mencoba beberapa
    kemungkinan umum. Ganti dengan nama kunci pasti dari contoh payload SendWia.
    """
    event = _ambil(payload, "event", "type", "event_type")
    if event and event != EVENT_PESAN_MASUK:
        return None
    data = _ambil(payload, "data", "message", "payload") or payload

    message_id = _ambil(data, "id", "message_id", "messageId", "wamid")
    nomor = _ambil(data, "from", "sender", "phone", "contact.phone", "customer.phone")
    if not message_id or not nomor:
        raise ValueError("Payload SendWia tidak dikenali: message_id/nomor tidak ditemukan")

    media_url = _ambil(data, "media_url", "mediaUrl", "media.url", "url")
    jenis = (_ambil(data, "type", "message_type", "messageType") or ("image" if media_url else "text")).lower()
    return PesanMasuk(
        message_id=str(message_id),
        nomor=normalisasi_nomor(str(nomor)),
        jenis=jenis,
        teks=_ambil(data, "text", "body", "text.body", "caption", "message") or "",
        media_url=media_url,
        mime_type=_ambil(data, "mime_type", "mimetype", "media.mime_type"),
        mentah=payload,
    )


def payload_tanpa_media(payload: dict) -> dict:
    """Salinan payload untuk disimpan: semua nilai yang tampak seperti URL dihapus."""
    def bersihkan(nilai):
        if isinstance(nilai, dict):
            return {k: bersihkan(v) for k, v in nilai.items()}
        if isinstance(nilai, list):
            return [bersihkan(v) for v in nilai]
        if isinstance(nilai, str) and nilai.startswith(("http://", "https://")):
            return "[url dihapus]"
        return nilai
    return bersihkan(payload)


def verifikasi_webhook(header_nilai: str | None) -> bool:
    """CEK API DOCS: cara SendWia memverifikasi webhook (tanda tangan atau token).

    Sementara: bandingkan nilai header SENDWIA_WEBHOOK_HEADER dengan SENDWIA_WEBHOOK_SECRET.
    Tanpa secret, permintaan ditolak kecuali WEBHOOK_TANPA_VERIFIKASI=true (hanya untuk uji).
    """
    s = get_settings()
    if not s.sendwia_webhook_secret:
        return s.webhook_tanpa_verifikasi
    return bool(header_nilai) and hmac.compare_digest(header_nilai, s.sendwia_webhook_secret)


def unduh_media(url: str) -> tuple[bytes, str | None]:
    """Unduh foto dari URL SendWia (berlaku 24 jam). Kembalikan (isi, content-type).

    CEK API DOCS: apakah URL butuh header X-API-KEY. Header tetap dikirim, aman bila tidak perlu.
    """
    s = get_settings()
    with httpx.Client(timeout=30) as c:
        r = c.get(url, headers={"X-API-KEY": s.sendwia_api_key}, follow_redirects=True)
        r.raise_for_status()
        return r.content, r.headers.get("content-type")


class BatasKirim(Exception):
    """API menolak karena batas kirim. retry_after dalam detik."""

    def __init__(self, retry_after: float):
        super().__init__(f"batas kirim, coba lagi {retry_after} detik")
        self.retry_after = retry_after


def kirim_teks(nomor: str, teks: str) -> str | None:
    """Kirim pesan teks. Kembalikan ID pesan keluar bila ada.

    CEK API DOCS: path endpoint (SENDWIA_SEND_PATH) dan nama field body.
    """
    s = get_settings()
    if not s.sendwia_send_path:
        raise RuntimeError("SENDWIA_SEND_PATH belum diisi; lihat Developer > API Docs SendWia")
    body = {"to": nomor, "message": teks}  # CEK API DOCS: nama field
    with httpx.Client(base_url=s.sendwia_api_base, timeout=30) as c:
        r = c.post(s.sendwia_send_path, json=body, headers={"X-API-KEY": s.sendwia_api_key})
    if r.status_code == 429:
        raise BatasKirim(float(r.headers.get("Retry-After", "60")))
    r.raise_for_status()
    hasil = r.json() if r.content else {}
    return _ambil(hasil, "id", "message_id", "data.id", "data.message_id")
