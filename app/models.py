"""Skema database. Database adalah sumber data utama; Google Sheets hanya cermin."""

from datetime import date, datetime

from sqlalchemy import (
    JSON, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Client(Base):
    """Pelanggan reseller (satu sheet + satu folder Drive)."""

    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(120))
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    spreadsheet_id: Mapped[str | None] = mapped_column(String(120))
    drive_folder_id: Mapped[str | None] = mapped_column(String(120))
    kode_terakhir: Mapped[int] = mapped_column(Integer, default=0)  # penomoran #T0001
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    members: Mapped[list["Member"]] = relationship(back_populates="client")


class Member(Base):
    """Nomor WA yang boleh memakai bot. Satu nomor hanya di satu client."""

    __tablename__ = "members"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    nomor_wa: Mapped[str] = mapped_column(String(20), unique=True)  # format 62...
    nama: Mapped[str | None] = mapped_column(String(120))
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    ditambahkan_oleh: Mapped[str | None] = mapped_column(String(40))

    client: Mapped[Client] = relationship(back_populates="members")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("client_id", "nama"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    nama: Mapped[str] = mapped_column(String(80))
    jenis: Mapped[str] = mapped_column(String(20))  # pemasukan | pengeluaran | keduanya
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)


class Receipt(Base):
    """Foto struk. Tidak ada kolom URL media SendWia, sengaja."""

    __tablename__ = "receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"))
    drive_file_id: Mapped[str | None] = mapped_column(String(120))
    drive_link: Mapped[str | None] = mapped_column(String(300))
    ocr_json: Mapped[dict | None] = mapped_column(JSON)
    confidence: Mapped[float | None] = mapped_column(Float)
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("client_id", "kode"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kode: Mapped[str] = mapped_column(String(12))  # #T0001
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"))
    tanggal: Mapped[date] = mapped_column(Date)
    jenis: Mapped[str] = mapped_column(String(20))  # pemasukan | pengeluaran
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    keterangan: Mapped[str | None] = mapped_column(Text)
    merchant: Mapped[str | None] = mapped_column(String(120))
    nominal: Mapped[int] = mapped_column(BigInteger)  # rupiah, tanpa desimal
    metode_bayar: Mapped[str | None] = mapped_column(String(40))
    sumber: Mapped[str] = mapped_column(String(10))  # struk | manual
    receipt_id: Mapped[int | None] = mapped_column(ForeignKey("receipts.id"))
    status: Mapped[str] = mapped_column(String(12), default="aktif")  # aktif | dibatalkan
    sheet_row: Mapped[int | None] = mapped_column(Integer)
    sync_status: Mapped[str] = mapped_column(String(12), default="pending")
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    diubah_pada: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    category: Mapped[Category | None] = relationship()
    receipt: Mapped[Receipt | None] = relationship()


class TransactionItem(Base):
    __tablename__ = "transaction_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"))
    nama_item: Mapped[str] = mapped_column(String(200))
    qty: Mapped[float | None] = mapped_column(Float)
    harga: Mapped[int | None] = mapped_column(BigInteger)


class InboundEvent(Base):
    """Event webhook mentah, untuk deduplikasi. Payload disimpan tanpa URL media."""

    __tablename__ = "inbound_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    wa_message_id: Mapped[str] = mapped_column(String(120), unique=True)
    nomor_pengirim: Mapped[str] = mapped_column(String(20))
    jenis_pesan: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSON)
    status_proses: Mapped[str] = mapped_column(String(20), default="baru")
    diterima_pada: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ConversationState(Base):
    __tablename__ = "conversation_state"
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), primary_key=True)
    transaksi_terakhir_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"))
    konteks_singkat: Mapped[str | None] = mapped_column(Text)
    diperbarui_pada: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"))
    aksi: Mapped[str] = mapped_column(String(40))
    objek: Mapped[str | None] = mapped_column(String(60))
    sebelum: Mapped[dict | None] = mapped_column(JSON)
    sesudah: Mapped[dict | None] = mapped_column(JSON)
    waktu: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AiUsage(Base):
    __tablename__ = "ai_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    jenis: Mapped[str] = mapped_column(String(12))  # struk | teks | tanya
    model: Mapped[str] = mapped_column(String(60))
    token_masuk: Mapped[int] = mapped_column(Integer)
    token_cache: Mapped[int] = mapped_column(Integer, default=0)
    token_keluar: Mapped[int] = mapped_column(Integer)
    biaya_asli_rp: Mapped[float] = mapped_column(Float)  # tidak pernah tampil ke reseller
    biaya_tagih_rp: Mapped[float] = mapped_column(Float)  # = asli x pengali_ai
    waktu: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MetaMessageCost(Base):
    __tablename__ = "meta_message_costs"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    wa_message_id: Mapped[str] = mapped_column(String(120), unique=True)
    kategori: Mapped[str] = mapped_column(String(20), default="service")
    tarif_rp: Mapped[float] = mapped_column(Float)
    biaya_tagih_rp: Mapped[float] = mapped_column(Float)
    waktu: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ModelPrice(Base):
    """Harga Helipod per 1 juta token (rupiah). Riwayat disimpan."""

    __tablename__ = "model_prices"
    id: Mapped[int] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(String(60))
    harga_input_rp: Mapped[float] = mapped_column(Float)
    harga_cache_rp: Mapped[float] = mapped_column(Float)
    harga_output_rp: Mapped[float] = mapped_column(Float)
    berlaku_mulai: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
