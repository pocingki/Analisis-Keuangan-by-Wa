"""AI lewat Helipod AI Gateway (kompatibel OpenAI SDK).

AI hanya menerjemahkan pesan menjadi data/aksi terstruktur. Semua hitungan dan perubahan
data dilakukan kode. Setiap fungsi mengembalikan `Pemakaian` untuk dicatat di ai_usage.
"""

import base64
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Callable

from openai import OpenAI

from app.config import get_settings


@dataclass
class Pemakaian:
    model: str
    token_masuk: int
    token_cache: int
    token_keluar: int


def _klien() -> OpenAI:
    s = get_settings()
    return OpenAI(base_url=s.helipod_base_url, api_key=s.helipod_api_key)


def _pemakaian(model: str, resp) -> Pemakaian:
    u = resp.usage
    cache = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
    return Pemakaian(model, u.prompt_tokens, cache, u.completion_tokens)


def _json(teks: str) -> dict:
    """Ambil objek JSON dari jawaban model (toleran terhadap ```json ... ```)."""
    m = re.search(r"\{.*\}", teks or "", re.DOTALL)
    if not m:
        raise ValueError("Jawaban AI bukan JSON")
    return json.loads(m.group(0))


PROMPT_STRUK = """Kamu membaca foto struk belanja Indonesia. Balas HANYA JSON:
{{"jenis": "pengeluaran", "tanggal": "YYYY-MM-DD atau null", "merchant": "string atau null",
 "total": angka rupiah bulat atau null, "metode_bayar": "string atau null",
 "kategori": salah satu dari {kategori},
 "items": [{{"nama": "string", "qty": angka, "harga": angka}}],
 "confidence": 0 sampai 1, "catatan": "string atau null"}}
Aturan: field yang tidak terbaca isi null, jangan menebak. Jika gambar bukan struk, total null
dan catatan "bukan struk". Kategori yang tidak cocok: "Lainnya"."""


def baca_struk(gambar: bytes, mime: str | None, kategori: list[str]) -> tuple[dict, Pemakaian]:
    s = get_settings()
    data_uri = f"data:{mime or 'image/jpeg'};base64,{base64.b64encode(gambar).decode()}"
    resp = _klien().chat.completions.create(
        model=s.model_struk,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT_STRUK.format(kategori=json.dumps(kategori, ensure_ascii=False))},
            {"type": "image_url", "image_url": {"url": data_uri}},
        ]}],
    )
    return _json(resp.choices[0].message.content), _pemakaian(s.model_struk, resp)


PROMPT_TEKS = """Kamu asisten pencatat keuangan lewat WhatsApp. Hari ini {hari_ini}.
Kategori pengeluaran: {kat_keluar}. Kategori pemasukan: {kat_masuk}.
Golongkan pesan pengguna dan balas HANYA JSON salah satu bentuk ini:
1. Catatan transaksi:
 {{"intent": "catat", "transaksi": [{{"jenis": "pengeluaran|pemasukan", "nominal": angka rupiah bulat,
   "kategori": "...", "keterangan": "...", "tanggal": "YYYY-MM-DD", "metode_bayar": "string atau null"}}]}}
   (rb/k = ribu, jt = juta; satu pesan bisa berisi beberapa transaksi)
2. Pertanyaan tentang keuangan pengguna: {{"intent": "tanya"}}
3. Pengaturan: {{"intent": "aksi", "aksi": "tambah_kategori|ganti_kategori|hapus_kategori|tambah_anggota|hapus_anggota|link_sheet|minta_foto|laporan",
   "args": {{...}}}}
   args: tambah_kategori {{"nama","jenis"}}, ganti_kategori {{"lama","baru"}}, hapus_kategori {{"nama"}},
   tambah_anggota {{"nomor","nama"}}, hapus_anggota {{"nomor"}}, minta_foto {{"kode"}},
   laporan {{"mulai":"YYYY-MM-DD","akhir":"YYYY-MM-DD"}}
4. Koreksi: {{"intent": "koreksi", "kode": "#T0001", "field": "nominal|kategori|tanggal|keterangan|jenis|metode_bayar", "nilai": ...}}
5. Ambigu (jenis atau nominal tidak jelas): {{"intent": "tanya_balik", "pertanyaan": "..."}}
6. Lainnya: {{"intent": "lainnya"}}
Jangan menebak nominal yang tidak disebut."""


def pahami_teks(teks: str, kat_keluar: list[str], kat_masuk: list[str],
                hari_ini: date) -> tuple[dict, Pemakaian]:
    s = get_settings()
    resp = _klien().chat.completions.create(
        model=s.model_teks,
        messages=[
            {"role": "system", "content": PROMPT_TEKS.format(
                hari_ini=hari_ini.isoformat(),
                kat_keluar=", ".join(kat_keluar), kat_masuk=", ".join(kat_masuk))},
            {"role": "user", "content": teks},
        ],
    )
    return _json(resp.choices[0].message.content), _pemakaian(s.model_teks, resp)


ALAT_TANYA = [
    {"type": "function", "function": {
        "name": "ringkasan", "description": "Total pemasukan, pengeluaran, dan saldo pada periode",
        "parameters": {"type": "object", "properties": {
            "mulai": {"type": "string", "description": "YYYY-MM-DD"},
            "akhir": {"type": "string", "description": "YYYY-MM-DD"}},
            "required": ["mulai", "akhir"]}}},
    {"type": "function", "function": {
        "name": "total_per_kategori", "description": "Total per kategori pada periode",
        "parameters": {"type": "object", "properties": {
            "mulai": {"type": "string"}, "akhir": {"type": "string"},
            "jenis": {"type": "string", "enum": ["pemasukan", "pengeluaran"]}},
            "required": ["mulai", "akhir", "jenis"]}}},
    {"type": "function", "function": {
        "name": "daftar_transaksi", "description": "Daftar transaksi terbaru (maks 20) dengan filter",
        "parameters": {"type": "object", "properties": {
            "mulai": {"type": "string"}, "akhir": {"type": "string"},
            "kategori": {"type": "string"}, "jenis": {"type": "string"}},
            "required": ["mulai", "akhir"]}}},
]

PROMPT_TANYA = """Kamu menjawab pertanyaan keuangan pengguna lewat WhatsApp. Hari ini {hari_ini}.
Semua angka WAJIB berasal dari hasil fungsi; jangan menghitung atau mengarang angka sendiri.
Jawab singkat dalam satu pesan, bahasa Indonesia yang natural, format rupiah seperti Rp1.240.000.
Pertanyaan di luar catatan keuangan pengguna: jelaskan bahwa kamu hanya menangani catatan keuangan."""


def jawab_pertanyaan(pertanyaan: str, hari_ini: date,
                     jalankan_alat: Callable[[str, dict], dict]) -> tuple[str, list[Pemakaian]]:
    s = get_settings()
    klien = _klien()
    pesan = [
        {"role": "system", "content": PROMPT_TANYA.format(hari_ini=hari_ini.isoformat())},
        {"role": "user", "content": pertanyaan},
    ]
    pemakaian: list[Pemakaian] = []
    for _ in range(4):  # batasi putaran pemanggilan alat
        resp = klien.chat.completions.create(model=s.model_teks, messages=pesan, tools=ALAT_TANYA)
        pemakaian.append(_pemakaian(s.model_teks, resp))
        m = resp.choices[0].message
        if not m.tool_calls:
            return (m.content or "").strip(), pemakaian
        pesan.append(m.model_dump(exclude_none=True))
        for call in m.tool_calls:
            hasil = jalankan_alat(call.function.name, json.loads(call.function.arguments or "{}"))
            pesan.append({"role": "tool", "tool_call_id": call.id,
                          "content": json.dumps(hasil, ensure_ascii=False, default=str)})
    return "Maaf, pertanyaan ini belum bisa saya jawab. Coba tanyakan lebih spesifik.", pemakaian
