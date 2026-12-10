"""Google Drive (foto struk) dan Google Sheets (cermin transaksi).

Login memakai OAuth akun Google milik developer (refresh token), bukan service account:
service account tidak punya kuota penyimpanan Drive sendiri, sehingga unggah foto ke folder
Drive biasa milik akun pribadi umumnya ditolak. Dengan OAuth, file tersimpan atas nama akun
developer, sesuai keputusan "sheet dan folder dibuat di akun Google pemilik produk".
"""

import io
from datetime import datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from app.config import get_settings

SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/spreadsheets"]

KOLOM_TRANSAKSI = ["Kode", "Tanggal", "Jenis", "Kategori", "Keterangan/Merchant", "Nominal (Rp)",
                   "Metode Bayar", "Sumber", "Dicatat Oleh", "Link Foto", "Status"]
TAB_TRANSAKSI = "Transaksi"


def _cred() -> Credentials:
    s = get_settings()
    return Credentials(
        None, refresh_token=s.google_refresh_token, token_uri="https://oauth2.googleapis.com/token",
        client_id=s.google_client_id, client_secret=s.google_client_secret, scopes=SCOPES,
    )


def _drive():
    return build("drive", "v3", credentials=_cred(), cache_discovery=False)


def _sheets():
    return build("sheets", "v4", credentials=_cred(), cache_discovery=False)


def unggah_foto(folder_id: str, nama_file: str, isi: bytes, mime: str | None) -> tuple[str, str]:
    """Unggah foto ke folder client, buka akses 'siapa saja yang punya link' (lihat saja).

    Kembalikan (file_id, link).
    """
    drive = _drive()
    media = MediaIoBaseUpload(io.BytesIO(isi), mimetype=mime or "image/jpeg", resumable=False)
    f = drive.files().create(
        body={"name": nama_file, "parents": [folder_id]}, media_body=media, fields="id,webViewLink",
    ).execute()
    drive.permissions().create(fileId=f["id"], body={"type": "anyone", "role": "reader"}).execute()
    return f["id"], f["webViewLink"]


def link_sheet(spreadsheet_id: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"


def baris_transaksi(t, kategori: str, pencatat: str, link_foto: str | None) -> list:
    return [t.kode, t.tanggal.isoformat(), t.jenis.capitalize(), kategori,
            t.merchant or t.keterangan or "", t.nominal, t.metode_bayar or "",
            t.sumber.capitalize(), pencatat, link_foto or "",
            "Dibatalkan" if t.status == "dibatalkan" else "Aktif"]


def tambah_baris(spreadsheet_id: str, baris: list) -> int:
    """Tambahkan baris ke tab Transaksi. Kembalikan nomor baris di sheet."""
    hasil = _sheets().spreadsheets().values().append(
        spreadsheetId=spreadsheet_id, range=f"{TAB_TRANSAKSI}!A:K",
        valueInputOption="USER_ENTERED", insertDataOption="INSERT_ROWS", body={"values": [baris]},
    ).execute()
    rentang = hasil["updates"]["updatedRange"]  # contoh: Transaksi!A12:K12
    return int(rentang.split("!")[1].split(":")[0].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))


def perbarui_baris(spreadsheet_id: str, nomor_baris: int, baris: list) -> None:
    _sheets().spreadsheets().values().update(
        spreadsheetId=spreadsheet_id, range=f"{TAB_TRANSAKSI}!A{nomor_baris}:K{nomor_baris}",
        valueInputOption="USER_ENTERED", body={"values": [baris]},
    ).execute()


def tulis_kategori(spreadsheet_id: str, daftar: list[tuple[str, str]]) -> None:
    """Tulis ulang tab Kategori: [(nama, jenis)]."""
    nilai = [["Kategori", "Jenis", f"Diperbarui {datetime.now():%Y-%m-%d %H:%M}"]]
    nilai += [[n, j, ""] for n, j in daftar]
    api = _sheets().spreadsheets().values()
    api.clear(spreadsheetId=spreadsheet_id, range="Kategori!A:C").execute()
    api.update(spreadsheetId=spreadsheet_id, range="Kategori!A1",
               valueInputOption="RAW", body={"values": nilai}).execute()
