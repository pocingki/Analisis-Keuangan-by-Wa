"""
Uji biaya baca struk lewat Helipod AI Gateway.

Cara pakai:
  pip install openai
  set HELIPOD_AI_KEY=hel_ai_xxx          (Windows)   / export HELIPOD_AI_KEY=hel_ai_xxx (Linux/Mac)
  python uji_biaya_struk.py struk1.jpg struk2.jpg struk3.jpg

Hasil: token yang terpakai dan biaya rupiah per struk (asli dan x2 untuk reseller),
untuk setiap model di MODELS. Cocokkan juga dengan menu AI Gateway > Usage di dashboard Helipod.
"""

import base64
import mimetypes
import os
import sys

from openai import OpenAI

# Harga Helipod per 1 juta token (rupiah), dari helipod.io/en/ai-gateway per 10 Des 2026.
# Ganti ID model sesuai yang tertera di dashboard Helipod (menu AI) bila berbeda.
MODELS = {
    "gpt-6.1-terra": {"input": 20470, "cache": 1024, "output": 102350},
    "gpt-6-luna": {"input": 2047, "cache": 205, "output": 10235},
}
PENGALI_RESELLER = 2

PROMPT = """Baca foto struk ini dan balas HANYA dengan JSON:
{"jenis": "pengeluaran", "tanggal": "YYYY-MM-DD atau null", "merchant": "...",
 "total": angka rupiah tanpa titik atau null, "metode_bayar": "... atau null",
 "kategori": salah satu dari [Makan dan Minum, Belanja Harian, Transportasi,
 Tagihan dan Utilitas, Sewa, Gaji dan Upah, Bahan Baku dan Stok, Operasional,
 Pemasaran, Kesehatan, Pendidikan, Hiburan, Lainnya],
 "items": [{"nama": "...", "qty": angka, "harga": angka}],
 "confidence": 0 sampai 1, "catatan": null}
Field yang tidak terbaca isi null, jangan menebak."""


def baca_gambar(path):
    mime = mimetypes.guess_type(path)[0] or "image/jpeg"
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    return f"data:{mime};base64,{data}"


def main():
    if len(sys.argv) < 2:
        print("Pakai: python uji_biaya_struk.py foto1.jpg [foto2.jpg ...]")
        sys.exit(1)

    client = OpenAI(base_url="https://ai.helipod.io/v1", api_key=os.environ["HELIPOD_AI_KEY"])
    total = {m: 0.0 for m in MODELS}

    for path in sys.argv[1:]:
        gambar = baca_gambar(path)
        print(f"\n=== {path} ===")
        for model, harga in MODELS.items():
            try:
                r = client.chat.completions.create(
                    model=model,
                    messages=[{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": PROMPT},
                            {"type": "image_url", "image_url": {"url": gambar}},
                        ],
                    }],
                )
            except Exception as e:
                print(f"[{model}] GAGAL: {e}")
                continue

            u = r.usage
            cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
            input_biasa = u.prompt_tokens - cached
            biaya = (input_biasa * harga["input"] + cached * harga["cache"]
                     + u.completion_tokens * harga["output"]) / 1_000_000
            total[model] += biaya

            print(f"[{model}] token input {u.prompt_tokens} (cache {cached}), output {u.completion_tokens}")
            print(f"[{model}] biaya asli Rp{biaya:,.2f} | ke reseller Rp{biaya * PENGALI_RESELLER:,.2f}")
            print(f"[{model}] hasil: {r.choices[0].message.content[:300]}")

    n = len(sys.argv) - 1
    print("\n=== Rata-rata per struk ===")
    for model, t in total.items():
        rata = t / n
        print(f"{model}: asli Rp{rata:,.2f} | ke reseller Rp{rata * PENGALI_RESELLER:,.2f}")


if __name__ == "__main__":
    main()
