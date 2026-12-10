# Analisis Keuangan by WA

Bot WhatsApp untuk mencatat pemasukan dan pengeluaran dari foto struk atau teks, menyimpannya ke Google Sheets per pelanggan, dan menjawab pertanyaan keuangan lewat chat. Dijual lewat satu reseller yang memantau biaya per pelanggan di dashboard.

Spesifikasi lengkap: [Spesifikasi bot keuangan WhatsApp](https://claude.ai/artifact/8DywJRogtMJah6WkhSvcCH).

## Arsitektur

```
Pelanggan (WA) -> SendWia (WABA resmi) -> POST /webhook/sendwia -> antrean (Redis/RQ) -> worker
worker -> Helipod AI (baca struk, pahami teks, tanya jawab)
       -> PostgreSQL (sumber data utama)
       -> Google Drive (foto struk) + Google Sheets (cermin transaksi)
       -> SendWia (balasan, dicatat sebagai biaya pesan Meta)
```

- Webhook hanya memverifikasi, menyimpan event, dan membalas 200. Semua kerja berat di worker.
- Nomor yang tidak terdaftar didiamkan dan tidak diproses AI.
- URL media SendWia tidak pernah disimpan, dicatat di log, atau dikirim ke pelanggan.
- Semua angka di jawaban bot berasal dari query database (`app/services/finance.py`), bukan hitungan AI.

## Struktur

| Path | Isi |
| --- | --- |
| `app/main.py` | Webhook SendWia dan dashboard reseller |
| `app/handlers/router.py` | Logika pesan: struk, catatan manual, batal, koreksi, tanya, pengaturan |
| `app/services/sendwia.py` | Adapter SendWia (satu-satunya file yang bergantung pada format payload SendWia) |
| `app/services/ai.py` | Panggilan ke Helipod AI Gateway |
| `app/services/google.py` | Google Drive dan Sheets |
| `app/services/finance.py` | Query ringkasan, per kategori, daftar transaksi |
| `app/services/costs.py` | Biaya AI (harga Helipod x 2) dan biaya pesan Meta |
| `app/models.py` | Skema database |
| `app/worker/tasks.py` | Job antrean: proses pesan, kirim balasan, sinkron sheet |
| `scripts/uji_biaya_struk.py` | Uji biaya dan akurasi baca struk di Helipod |
| `scripts/google_token.py` | Ambil refresh token Google |

## Status

Kerangka lengkap sudah ada, tetapi **belum pernah dijalankan dengan layanan asli**. Sebelum dipakai:

1. **SendWia** (cek di dashboard, menu Developer > API Docs), lalu sesuaikan `app/services/sendwia.py` di bagian bertanda `CEK API DOCS`:
   - contoh payload `conversation.message.received` untuk teks dan foto,
   - endpoint dan body untuk kirim pesan (`SENDWIA_SEND_PATH`),
   - cara verifikasi webhook (`SENDWIA_WEBHOOK_HEADER`, `SENDWIA_WEBHOOK_SECRET`),
   - apakah URL foto butuh `X-API-KEY`.
2. **Helipod**: jalankan `scripts/uji_biaya_struk.py` untuk memastikan input gambar bisa lewat gateway, mengukur biaya per struk, dan mengecek ID model.
3. **Google**: siapkan OAuth (lihat di bawah), template spreadsheet dengan tab `Transaksi`, `Ringkasan`, dan `Kategori`.

Belum dibuat: penggabungan beberapa struk beruntun menjadi satu balasan (untuk menekan biaya pesan Meta), pembuatan sheet dan folder otomatis, monitoring webhook dan saldo SendWia.

## Menjalankan

```bash
cp .env.example .env      # isi semua nilai
docker compose up -d --build
```

- Dashboard: `http://SERVER:8000/` (login `DASHBOARD_USER` / `DASHBOARD_PASSWORD`).
- Webhook untuk didaftarkan di SendWia: `https://DOMAIN/webhook/sendwia`, event `conversation.message.received`. Pasang HTTPS di depan aplikasi (misalnya Caddy atau Nginx).
- Tabel dibuat otomatis saat aplikasi pertama kali jalan.

## Google Drive dan Sheets

Login memakai OAuth akun Google developer, bukan service account, karena service account tidak punya kuota penyimpanan Drive sendiri.

1. Google Cloud Console: aktifkan Google Drive API dan Google Sheets API, buat OAuth Client ID jenis Desktop app.
2. Di PC: `pip install google-auth-oauthlib`, lalu `python scripts/google_token.py client_secret.json`.
3. Salin tiga nilai yang dicetak ke `.env`.

Untuk pelanggan baru: salin template spreadsheet, buat folder Drive, lalu isi ID keduanya saat menambah pelanggan di dashboard. Spreadsheet dibagikan ke pelanggan dengan akses lihat saja.

## Biaya di dashboard

- Biaya AI = token dari respons Helipod x harga per 1 juta token x 2. Biaya asli disimpan di `ai_usage.biaya_asli_rp` dan tidak pernah tampil ke reseller.
- Harga awal Helipod ada di `app/services/costs.py`. Untuk mengubah harga tanpa ubah kode, tambahkan baris di tabel `model_prices`.
- Biaya pesan Meta = jumlah balasan bot x `TARIF_META_LAYANAN_RP` (bawaan Rp397 = Rp356,65 + PPN 11%), termasuk balasan yang masuk kuota gratis Meta.

## Tes

```bash
pip install -r requirements-dev.txt
pytest
```
