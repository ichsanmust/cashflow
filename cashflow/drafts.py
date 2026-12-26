"""Draf transaksi dari bot: dibaca AI atau diketik, dicek pemilik di kartu, lalu disimpan sekali.
Setiap fungsi yang mengubah draf langsung commit, supaya kartu tetap benar walau app mati di tengah jalan."""
from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cashflow import categories, ledger
from cashflow.ai.receipt import Receipt
from cashflow.bot.text_input import clean, parse_deduction, parse_when
from cashflow.ledger import TEXT_MAX, TxInput
from cashflow.models import Draft, Transaction
from cashflow.money import format_rp, parse_amount, total

KEEP_SECONDS = 7 * 86400
FIELDS = ("time", "description", "amount", "deduction")


def _add(s: Session, d: Draft) -> Draft | None:
    """None bila pesan yang sama sudah punya draf (Telegram bisa mengirim update dua kali)."""
    s.add(d)
    try:
        s.commit()
    except IntegrityError:
        s.rollback()
        return None
    return d


def new_reading(s: Session, chat_id: int, message_id: int, file_id: str, caption: str | None, now: int,
                card_message_id: int) -> Draft | None:
    return _add(s, Draft(status="reading", chat_id=chat_id, source_message_id=message_id, file_id=file_id,
                         card_message_id=card_message_id,
                         caption=clean(caption or "")[:TEXT_MAX].strip() or None, created_ts=now))


def new_open(s: Session, chat_id: int, message_id: int, tx: TxInput, now: int) -> Draft | None:
    return _add(s, Draft(status="open", chat_id=chat_id, source_message_id=message_id, tx_type=tx.tx_type,
                         occurred_ts=tx.occurred_ts, description=tx.description, amount=tx.amount,
                         deduction=tx.deduction, deduction_note=tx.deduction_note, category_id=tx.category_id,
                         created_ts=now))


def for_message(s: Session, chat_id: int, message_id: int) -> Draft | None:
    return s.scalar(select(Draft).where(Draft.chat_id == chat_id, Draft.source_message_id == message_id))


def next_reading(s: Session) -> Draft | None:
    """Draf gambar tertua yang belum dibaca."""
    return s.scalar(select(Draft).where(Draft.status == "reading").order_by(Draft.id).limit(1))


def next_undelivered(s: Session, skip: set[int] = frozenset()) -> Draft | None:
    """Isinya sudah berubah, tetapi app mati atau Telegram putus sebelum kartunya ikut berubah."""
    return s.scalar(select(Draft).where(Draft.undelivered, Draft.id.not_in(skip)).order_by(Draft.id).limit(1))


def redraw(s: Session, draft_id: int) -> None:
    """Kartunya di chat ketinggalan dari isi draf: antrekan untuk ditampilkan ulang."""
    s.execute(update(Draft).where(Draft.id == draft_id, Draft.status != "reading").values(undelivered=True))
    s.commit()


def delivered(s: Session, draft_id: int) -> None:
    s.execute(update(Draft).where(Draft.id == draft_id, Draft.undelivered).values(undelivered=False))
    s.commit()


def edited_by(s: Session, chat_id: int, message_id: int) -> Draft | None:
    """Draf yang sudah diubah oleh ketikan ini, supaya update yang diulang tidak dibaca sebagai perintah baru."""
    return s.scalar(select(Draft).where(Draft.chat_id == chat_id, Draft.edit_message_id == message_id).limit(1))


def _move(s: Session, draft_id: int, before: tuple[str, ...], after: str) -> bool:
    """Pindah status hanya bila masih di `before`; False berarti sudah didahului. Tanpa commit."""
    moved = s.execute(update(Draft).where(Draft.id == draft_id, Draft.status.in_(before))
                      .values(status=after, editing=None).execution_options(synchronize_session=False))
    return moved.rowcount == 1


def take(d: Draft, r: Receipt, source_hash: str) -> None:
    """Isian hasil baca AI. Dipakai juga oleh form web, dengan Draft yang tidak masuk database."""
    d.source_hash = source_hash
    d.tx_type = r.tx_type   # None: pemilik harus memilih dulu
    d.time_guessed = r.occurred_ts is None
    d.occurred_ts = d.created_ts if r.occurred_ts is None else r.occurred_ts
    d.description = d.caption or r.description
    d.amount, d.deduction, d.deduction_note = r.amount, r.deduction, r.deduction_note
    d.printed_total = r.printed_total
    # tipe kosong berarti transfer: adminnya dibayar pengirim, kecuali total tercetaknya memang sudah dikurangi
    d.sender_fee = r.tx_type is None and r.deduction > 0 and (
        r.amount is None or r.printed_total != r.amount - r.deduction)


def fill(s: Session, d: Draft, r: Receipt, source_hash: str) -> None:
    """Hasil baca AI masuk ke draf. Diabaikan bila draf sudah tidak menunggu dibaca."""
    if _move(s, d.id, ("reading",), "open"):
        s.refresh(d)
        take(d, r, source_hash)
        d.undelivered = True
    s.commit()
    s.refresh(d)


def opening(s: Session, draft_id: int) -> int:
    """Catat sebelum membuka gambarnya; hasilnya berapa kali ini dimulai tanpa pernah selesai."""
    d = s.get(Draft, draft_id)
    d.attempts += 1
    s.commit()
    return d.attempts


def opened(s: Session, draft_id: int) -> None:
    s.get(Draft, draft_id).attempts = 0
    s.commit()


def fail(s: Session, d: Draft, problem: str) -> None:
    if _move(s, d.id, ("reading",), "failed"):
        s.refresh(d)
        d.problem, d.undelivered = problem[:1000], True
    s.commit()
    s.refresh(d)


def _tx(d: Draft) -> TxInput:
    return TxInput(d.tx_type, d.occurred_ts, d.description, d.amount, d.deduction, d.deduction_note,
                   d.category_id)


def problems(s: Session, d: Draft) -> list[str]:
    """Yang menghalangi simpan."""
    out = ["Pilih Pemasukan atau Pengeluaran"] if d.tx_type is None else []
    if d.amount is None:
        out.append("Nilai belum terbaca")
    if not categories.usable(s, d.category_id):   # belum dipilih, atau dinonaktifkan selagi kartunya terbuka
        out.append("Pilih kategori")
    return out or ledger.validate(_tx(d))


def warnings(s: Session, d: Draft) -> list[str]:
    """Yang perlu dicek pemilik, tetapi tidak menghalangi simpan."""
    out = []
    if d.time_guessed:
        out.append("Waktu tidak terbaca, dipakai waktu kirim")
    if None not in (d.tx_type, d.amount, d.printed_total):
        counted = total(d.tx_type, d.amount, d.deduction)
        if d.printed_total != counted:
            out.append(f"Total di struk {format_rp(d.printed_total)}, hitungan {format_rp(counted)}")
    t = ledger.similar(s, d.tx_type, d.occurred_ts, d.amount, d.source_hash)
    if t is not None:
        out.append(f"Mungkin sudah tercatat: {t.description}, {format_rp(t.amount)}")
    return out


def save(s: Session, draft_id: int, now: int) -> Transaction | None:
    """Draf menjadi transaksi, sekali saja. None bila tidak ada, sudah diproses, atau belum lengkap."""
    d = _open(s, draft_id)
    if d is None or problems(s, d):
        return None
    if not _move(s, d.id, ("open",), "saved"):
        s.rollback()
        return None
    t = ledger.create(s, _tx(d), now, draft_id=d.id, source_hash=d.source_hash)
    s.commit()
    s.refresh(d)
    return t


def cancel(s: Session, draft_id: int) -> bool:
    moved = _move(s, draft_id, ("open", "reading"), "cancelled")
    s.commit()
    s.expire_all()
    return moved


def _open(s: Session, draft_id: int) -> Draft | None:
    d = s.get(Draft, draft_id, populate_existing=True)
    return d if d is not None and d.status == "open" else None


def start_edit(s: Session, draft_id: int, field: str) -> Draft | None:
    """Ketikan pemilik berikutnya mengisi `field` draf ini; draf lain di chat yang sama berhenti menunggu."""
    if field not in FIELDS:
        raise ValueError(f"isian tidak dikenal: {field}")
    d = _open(s, draft_id)
    if d is None:
        return None
    stop_edit(s, d.chat_id)
    d.editing = field
    s.commit()
    return d


def stop_edit(s: Session, chat_id: int) -> None:
    s.execute(update(Draft).where(Draft.chat_id == chat_id, Draft.editing.is_not(None)).values(editing=None))
    s.commit()


def editing(s: Session, chat_id: int) -> Draft | None:
    return s.scalar(select(Draft).where(Draft.chat_id == chat_id, Draft.status == "open",
                                        Draft.editing.is_not(None)).limit(1))


def apply_edit(s: Session, d: Draft, text: str, now: int, message_id: int) -> None:
    """Isi yang sedang ditunggu (`d.editing`). ValueError dengan pesan untuk pemilik bila tidak dikenali.
    `now`: waktu ketikannya, untuk menebak tahun."""
    if d.status != "open" or d.editing is None:
        raise ValueError("Kartu ini tidak sedang diubah")
    if d.editing == "time":
        d.occurred_ts = parse_when(text, d.occurred_ts, now)
        d.time_guessed = False
    elif d.editing == "description":
        value = clean(text)
        if not value or len(value) > TEXT_MAX:
            raise ValueError(f"Keterangan wajib diisi, maksimal {TEXT_MAX} karakter")
        d.description = value
    elif d.editing == "amount":
        value = parse_amount(text)
        if value == 0:
            raise ValueError("Nilai harus lebih dari 0")
        d.amount = value
    elif d.editing == "deduction":
        d.deduction, note = parse_deduction(text)
        d.deduction_note = (note or d.deduction_note) if d.deduction else None
        d.sender_fee = False   # diketik pemilik
    d.editing, d.edit_message_id = None, message_id
    s.commit()


def set_type(s: Session, draft_id: int, tx_type: str) -> Draft | None:
    """Tipe tujuan disebut, bukan dibalik: tap dua kali tetap memberi hasil yang sama."""
    d = _open(s, draft_id)
    if d is None:
        return None
    if tx_type == "in" and d.sender_fee:
        d.deduction, d.deduction_note, d.sender_fee = 0, None, False   # bukan potongan pemasukan
    d.tx_type = tx_type
    s.commit()
    return d


def set_category(s: Session, draft_id: int, category_id: int) -> Draft | None:
    """Kategori yang sudah tidak bisa dipilih diabaikan: tombolnya hilang saat kartunya ditampilkan lagi."""
    d = _open(s, draft_id)
    if d is None:
        return None
    if categories.usable(s, category_id):
        d.category_id = category_id
        s.commit()
    return d


def cleanup(s: Session, now: int) -> None:
    """Hapus draf lama; transaksi yang sudah tersimpan tidak ikut terhapus."""
    s.execute(delete(Draft).where(Draft.created_ts < now - KEEP_SECONDS))
    s.commit()


def clear(s: Session) -> None:
    """Hapus semua draf tanpa commit; untuk pindah ke bot lain."""
    s.execute(delete(Draft))
