from sqlalchemy import BigInteger, Boolean, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from cashflow.db import Base


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class BotState(Base):
    """Key/value state aplikasi dan bot."""
    __tablename__ = "bot_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(255))
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_failed_ts: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # failures decay after LOCK_SECONDS


class AIConnection(Base):
    """Koneksi AI dari halaman Setting; yang dipakai ditunjuk settings.ai_connection_id."""
    __tablename__ = "ai_connections"
    __table_args__ = (UniqueConstraint("name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(16))  # openai | anthropic
    base_url: Mapped[str] = mapped_column(String(255))
    model: Mapped[str] = mapped_column(String(100))
    thinking: Mapped[str] = mapped_column(String(8))  # auto | on | off
    api_key_enc: Mapped[str] = mapped_column(Text)


class AIUsage(Base):
    """Satu panggilan AI untuk membaca gambar."""
    __tablename__ = "ai_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[int] = mapped_column(BigInteger, index=True)  # waktu gambarnya dikirim
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)  # NULL: tidak dilaporkan penyedia
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # sidik file, sama dengan di transaksinya


class UserSession(Base):
    __tablename__ = "user_sessions"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    created_ts: Mapped[int] = mapped_column(BigInteger)
    expires_ts: Mapped[int] = mapped_column(BigInteger)


class Category(Base):
    """Pilihan kategori dari halaman Setting. Yang sudah dipakai tidak dihapus, hanya dinonaktifkan."""
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Transaction(Base):
    """Satu pemasukan atau pengeluaran. Total tidak disimpan: selalu dari cashflow.money.total."""
    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("draft_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tx_type: Mapped[str] = mapped_column(String(3))  # in | out
    occurred_ts: Mapped[int] = mapped_column(BigInteger, index=True)
    description: Mapped[str] = mapped_column(String(255))
    amount: Mapped[int] = mapped_column(BigInteger)
    deduction: Mapped[int] = mapped_column(BigInteger, default=0)  # potongan (in) atau admin (out)
    deduction_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    draft_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # unik: satu draf, satu transaksi
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # sha256 gambar
    category_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)  # NULL: data lama
    created_ts: Mapped[int] = mapped_column(BigInteger)
    updated_ts: Mapped[int] = mapped_column(BigInteger)


class Draft(Base):
    """Kartu di chat Telegram yang belum tentu disimpan. Gambarnya sendiri tidak pernah disimpan."""
    __tablename__ = "drafts"
    __table_args__ = (UniqueConstraint("chat_id", "source_message_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String(10), index=True)  # reading | open | saved | cancelled | failed
    chat_id: Mapped[int] = mapped_column(BigInteger)
    source_message_id: Mapped[int] = mapped_column(BigInteger)
    card_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)  # id file di Telegram
    caption: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    problem: Mapped[str | None] = mapped_column(String(1000), nullable=True)  # alasan gagal, untuk pemilik
    undelivered: Mapped[bool] = mapped_column(Boolean, default=False)  # hasil bacanya belum tampil di chat
    edit_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # ketikan terakhir yang dipakai
    editing: Mapped[str | None] = mapped_column(String(16), nullable=True)  # isian yang sedang ditunggu dari pemilik
    tx_type: Mapped[str | None] = mapped_column(String(3), nullable=True)
    occurred_ts: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    deduction: Mapped[int] = mapped_column(BigInteger, default=0)
    deduction_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    printed_total: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    time_guessed: Mapped[bool] = mapped_column(Boolean, default=False)
    sender_fee: Mapped[bool] = mapped_column(Boolean, default=False)  # potongan dari AI ini bisa jadi admin pengirim
    category_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # NULL: belum dipilih
    attempts: Mapped[int] = mapped_column(Integer, default=0)  # berapa kali app mati saat membuka gambarnya
    created_ts: Mapped[int] = mapped_column(BigInteger, index=True)  # waktu pesan di Telegram
