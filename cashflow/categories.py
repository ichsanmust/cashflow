"""Kategori transaksi: daftar yang dikelola pemilik di Setting. Transaksi menyimpan nomornya, jadi ganti nama langsung
berlaku untuk semuanya. Tidak ada fungsi di sini yang commit; pemanggil yang commit."""
from __future__ import annotations

import unicodedata

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cashflow.bot.text_input import clean
from cashflow.ledger import NotFound
from cashflow.models import Category, Draft, Transaction

DEFAULTS = ("Living", "Playing", "Saving")   # isi awal dari migrasi
NAME_MAX = 40
_SAME = "Kategori dengan nama itu sudah ada"
_LAST = "Minimal satu kategori harus tetap aktif"


class InUse(ValueError):
    """Permintaannya sah, tetapi keadaan kategorinya sekarang tidak mengizinkan."""


def listing(s: Session) -> list[dict]:
    """Semua kategori dengan jumlah transaksinya, untuk halaman Setting."""
    count = dict(s.execute(select(Transaction.category_id, func.count()).group_by(Transaction.category_id)).all())
    return [{"id": c.id, "name": c.name, "active": c.active, "count": count.get(c.id, 0)}
            for c in s.scalars(select(Category).order_by(Category.id))]


def active(s: Session) -> list[Category]:
    return list(s.scalars(select(Category).where(Category.active).order_by(Category.id)))


def names(s: Session) -> dict[int, str]:
    """Nomor -> nama, termasuk yang nonaktif."""
    return dict(s.execute(select(Category.id, Category.name).order_by(Category.id)).all())


def usable(s: Session, category_id: int | None) -> bool:
    """Boleh dipilih untuk transaksi baru."""
    return category_id is not None and bool(s.scalar(select(Category.active).where(Category.id == category_id)))


def _get(s: Session, category_id: int) -> Category:
    c = s.get(Category, category_id, populate_existing=True)
    if c is None:
        raise NotFound("Kategori tidak ditemukan")
    return c


def _name(s: Session, text: str, own_id: int | None = None) -> str:
    name = clean(text.replace("\0", ""))
    # karakter kontrol ditolak Excel; potongan emoji ditolak database
    if not 1 <= len(name) <= NAME_MAX or any(unicodedata.category(c) in ("Cc", "Cs") for c in name):
        raise ValueError(f"Nama kategori wajib diisi dengan teks biasa, maksimal {NAME_MAX} karakter")
    if any(other.casefold() == name.casefold() for i, other in names(s).items() if i != own_id):
        raise ValueError(_SAME)
    return name


def _store(s: Session) -> None:
    try:
        s.flush()
    except IntegrityError:   # MySQL menganggap e dan é sama, atau dua permintaan datang bersamaan
        s.rollback()
        raise ValueError(_SAME) from None


def add(s: Session, name: str) -> Category:
    c = Category(name=_name(s, name), active=True)
    s.add(c)
    _store(s)
    return c


def _keep_one(s: Session, c: Category) -> None:
    if [a.id for a in active(s)] == [c.id]:
        raise InUse(_LAST)


def change(s: Session, category_id: int, name: str | None = None, active: bool | None = None) -> Category:
    c = _get(s, category_id)
    if name is not None:
        name = _name(s, name, c.id)
    if active is False:
        _keep_one(s, c)
    if name is not None:
        c.name = name
    if active is not None:
        c.active = active
    _store(s)
    return c


def delete(s: Session, category_id: int) -> None:
    c = _get(s, category_id)
    if s.scalar(select(Transaction.id).where(Transaction.category_id == c.id).limit(1)) is not None:
        raise InUse("Kategori ini sudah dipakai transaksi. Nonaktifkan saja supaya tidak muncul lagi sebagai pilihan.")
    _keep_one(s, c)
    s.execute(update(Draft).where(Draft.category_id == c.id).values(category_id=None))   # kartu yang masih terbuka
    s.delete(c)
    s.flush()
