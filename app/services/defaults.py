"""Nilai bawaan untuk client baru."""

KATEGORI_PENGELUARAN = [
    "Makan dan Minum", "Belanja Harian", "Transportasi", "Tagihan dan Utilitas", "Sewa",
    "Gaji dan Upah", "Bahan Baku dan Stok", "Operasional", "Pemasaran", "Kesehatan",
    "Pendidikan", "Hiburan", "Lainnya",
]

KATEGORI_PEMASUKAN = ["Penjualan", "Gaji", "Transfer Masuk", "Lainnya"]

TEKS_BANTUAN = """Cara pakai:
- Kirim foto struk untuk mencatat pengeluaran.
- Ketik catatan, misalnya "parkir 5rb" atau "gaji 8jt".
- "batal" atau "batal #T0012" untuk membatalkan.
- "ubah #T0012 nominal 85rb" untuk koreksi.
- "laporan bulan ini" untuk ringkasan.
- Tanya bebas, misalnya "bulan ini habis berapa buat makan?"
- "tambah kategori ...", "ganti kategori A jadi B", "hapus kategori ..."
- "tambah nomor 08xx atas nama ...", "hapus nomor 08xx"
- "kirim link sheet", "minta foto #T0012\""""
