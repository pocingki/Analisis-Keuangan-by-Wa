"""Konfigurasi aplikasi dari variabel lingkungan (.env)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database & antrean
    database_url: str = "postgresql+psycopg://keuangan:keuangan@db:5432/keuangan"
    redis_url: str = "redis://redis:6379/0"

    # SendWia (WhatsApp)
    sendwia_api_base: str = "https://api.sendwia.com"
    sendwia_api_key: str = ""
    # Path endpoint kirim pesan. ISI SESUAI Developer > API Docs SendWia.
    sendwia_send_path: str = ""
    # Rahasia/token verifikasi webhook. ISI SESUAI API Docs SendWia.
    sendwia_webhook_secret: str = ""
    sendwia_webhook_header: str = "X-Webhook-Secret"
    # Hanya untuk uji awal sebelum metode verifikasi SendWia diketahui. Jangan true di produksi.
    webhook_tanpa_verifikasi: bool = False

    # Helipod AI Gateway (kompatibel OpenAI SDK)
    helipod_base_url: str = "https://ai.helipod.io/v1"
    helipod_api_key: str = ""
    model_struk: str = "gpt-6.1-terra"
    model_teks: str = "gpt-6-luna"

    # Google: OAuth akun Google milik developer (lihat README)
    google_client_id: str = ""
    google_client_secret: str = ""
    google_refresh_token: str = ""

    # Biaya
    pengali_ai: float = 2.0
    tarif_meta_layanan_rp: float = 397.0  # Rp356,65 + PPN 11%

    # Dashboard reseller (login sederhana)
    dashboard_user: str = "reseller"
    dashboard_password: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
