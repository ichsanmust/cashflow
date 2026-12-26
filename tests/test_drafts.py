from dataclasses import replace
from datetime import datetime

import pytest

from cashflow import categories, drafts, ledger
from cashflow.ai.receipt import Receipt
from cashflow.ledger import TxInput
from cashflow.models import Draft, Transaction
from cashflow.timeutil import wib_ts
from conftest import NOW

CHAT = 777
TX = TxInput("out", NOW, "transfer", 10_000, 1_000, "admin", 1)
RECEIPT = Receipt("in", NOW - 3600, "Gaji Desember", 1_000_000, 30_000, "pajak", 970_000)


def reading(session, message_id=10, caption=None, now=NOW):
    return drafts.new_reading(session, CHAT, message_id, "file-1", caption, now, 500)


def opened(session, message_id=10, tx=TX):
    return drafts.new_open(session, CHAT, message_id, tx, NOW)


def filled(session, receipt=RECEIPT, **kw):
    d = reading(session, **kw)
    drafts.fill(session, d, receipt, "hash-1")
    drafts.set_category(session, d.id, 1)
    return d


def count(session):
    return session.query(Transaction).count()


def test_double_save_makes_one_transaction(session):
    d = opened(session)
    t = drafts.save(session, d.id, NOW)
    assert (t.tx_type, t.amount, t.deduction, t.deduction_note, t.draft_id) == ("out", 10_000, 1_000, "admin", d.id)
    assert drafts.save(session, d.id, NOW) is None
    assert count(session) == 1 and session.get(Draft, d.id).status == "saved"


def test_save_sees_status_changed_elsewhere(session, session_factory):
    d = opened(session)
    assert d.status == "open"
    with session_factory() as other:
        assert drafts.save(other, d.id, NOW) is not None
    assert drafts.save(session, d.id, NOW) is None
    assert count(session) == 1


def test_cannot_save_cancelled_incomplete_reading_or_missing(session):
    a = opened(session, 1)
    assert drafts.cancel(session, a.id) is True and drafts.cancel(session, a.id) is False
    b = filled(session, replace(RECEIPT, amount=None), message_id=2)
    c = reading(session, 3)
    d = opened(session, 4, TxInput("in", NOW, "gaji", 100, 200, category_id=1))   # potongan melebihi nilai
    for draft_id in (a.id, b.id, c.id, d.id, 999):
        assert drafts.save(session, draft_id, NOW) is None
    assert count(session) == 0
    assert drafts.problems(session, b) == ["Nilai belum terbaca"]
    assert drafts.problems(session, d) == ["Potongan tidak boleh melebihi nilai"]


def test_same_message_makes_one_draft(session):
    assert reading(session) is not None and reading(session) is None and opened(session) is None
    assert session.query(Draft).count() == 1


def test_fill_from_receipt(session):
    d = filled(session)
    assert (d.status, d.tx_type, d.occurred_ts, d.description, d.amount, d.deduction, d.deduction_note, d.printed_total,
            d.time_guessed) == ("open", "in", NOW - 3600, "Gaji Desember", 1_000_000, 30_000, "pajak", 970_000, False)
    t = drafts.save(session, d.id, NOW + 5)
    assert t.source_hash == "hash-1" and t.created_ts == NOW + 5


def test_transfer_waits_for_a_type(session):
    ledger.create(session, TxInput("out", NOW, "Transfer", 1_000_000), NOW)
    d = filled(session, replace(RECEIPT, tx_type=None))
    assert d.tx_type is None and drafts.problems(session, d) == ["Pilih Pemasukan atau Pengeluaran"]
    assert drafts.warnings(session, d) == ["Mungkin sudah tercatat: Transfer, Rp 1.000.000"]
    assert drafts.save(session, d.id, NOW) is None
    drafts.set_type(session, d.id, "in")
    assert drafts.save(session, d.id, NOW).tx_type == "in"


@pytest.mark.parametrize("printed,tx_type,kept", [
    (52_500, "in", 0), (None, "in", 0), (47_500, "in", 2_500), (52_500, "out", 2_500)])
def test_sender_fee_does_not_lower_income(session, printed, tx_type, kept):
    d = filled(session, Receipt(None, NOW, "Transfer", 50_000, 2_500, "admin", printed))
    drafts.set_type(session, d.id, tx_type)
    assert (d.deduction, d.deduction_note) == (kept, "admin" if kept else None)


def test_sender_fee_after_a_wrong_tap_and_typed_deduction(session):
    transfer = Receipt(None, NOW, "Transfer", 100_000, 2_500, "admin", 102_500)
    a = filled(session, transfer)
    drafts.set_type(session, a.id, "out")
    assert a.deduction == 2_500
    drafts.set_type(session, a.id, "in")
    assert (a.deduction, a.deduction_note) == (0, None)
    b = filled(session, transfer, message_id=11)
    drafts.start_edit(session, b.id, "deduction")
    drafts.apply_edit(session, b, "5000 pajak", NOW, 77)
    drafts.set_type(session, b.id, "in")
    assert (b.deduction, b.deduction_note) == (5_000, "pajak")


def test_caption_becomes_description(session):
    assert filled(session, caption="  THR \n 2026 ").description == "THR 2026"
    assert filled(session, message_id=11, caption="   ").description == "Gaji Desember"
    assert len(filled(session, message_id=12, caption="x" * 1000).description) == 255


def test_missing_time_uses_message_time(session):
    d = filled(session, replace(RECEIPT, occurred_ts=None), now=NOW - 50)
    assert d.occurred_ts == NOW - 50 and d.time_guessed is True
    assert any("Waktu" in w for w in drafts.warnings(session, d))
    drafts.start_edit(session, d.id, "time")
    drafts.apply_edit(session, d, "24/12 08:00", NOW, 77)
    assert d.time_guessed is False and d.occurred_ts == wib_ts(datetime(2026, 12, 24, 8, 0))


def test_fill_ignores_draft_no_longer_reading(session):
    d = reading(session)
    drafts.cancel(session, d.id)
    drafts.fill(session, d, RECEIPT, "h")
    assert d.status == "cancelled" and d.amount is None


def test_only_one_draft_is_edited(session):
    a, b = opened(session, 1), opened(session, 2)
    drafts.start_edit(session, a.id, "amount")
    drafts.start_edit(session, b.id, "description")
    assert drafts.editing(session, CHAT).id == b.id
    assert session.get(Draft, a.id).editing is None
    drafts.stop_edit(session, CHAT)
    assert drafts.editing(session, CHAT) is None


def test_saved_or_cancelled_draft_is_not_edited(session):
    a, b = opened(session, 1), opened(session, 2)
    drafts.start_edit(session, a.id, "amount")
    drafts.save(session, a.id, NOW)
    assert drafts.editing(session, CHAT) is None
    assert drafts.start_edit(session, a.id, "amount") is None
    drafts.cancel(session, b.id)
    assert drafts.start_edit(session, b.id, "amount") is None and drafts.set_type(session, b.id, "in") is None


@pytest.mark.parametrize("field,text,attr,want", [
    ("amount", "12rb", "amount", 12_000), ("description", "  kopi  susu ", "description", "kopi susu"),
    ("deduction", "2rb layanan", "deduction_note", "layanan"), ("deduction", "2rb", "deduction_note", "admin"),
    ("deduction", "0", "deduction_note", None)])
def test_apply_edit(session, field, text, attr, want):
    d = opened(session)
    drafts.start_edit(session, d.id, field)
    drafts.apply_edit(session, d, text, NOW, 77)
    session.expire_all()
    assert getattr(d, attr) == want and d.editing is None


@pytest.mark.parametrize("field,text", [
    ("amount", "abc"), ("amount", "0"), ("description", "  "), ("description", "x" * 256), ("deduction", "pajak"),
    ("time", "kemarin")])
def test_bad_edit_keeps_draft_and_editing(session, field, text):
    d = opened(session)
    drafts.start_edit(session, d.id, field)
    with pytest.raises(ValueError):
        drafts.apply_edit(session, d, text, NOW, 77)
    session.expire_all()
    assert d.editing == field and (d.amount, d.description, d.deduction, d.occurred_ts) == (10_000, "transfer", 1_000, NOW)


def test_date_typed_after_new_year_is_this_year(session):
    d = opened(session, tx=replace(TX, occurred_ts=wib_ts(datetime(2026, 12, 31, 23, 50))))
    drafts.start_edit(session, d.id, "time")
    drafts.apply_edit(session, d, "1/1 00:05", wib_ts(datetime(2027, 1, 1, 0, 10)), 77)
    assert d.occurred_ts == wib_ts(datetime(2027, 1, 1, 0, 5))


def test_edit_needs_an_open_waiting_draft(session):
    d = opened(session)
    with pytest.raises(ValueError):
        drafts.apply_edit(session, d, "5rb", NOW, 77)
    drafts.start_edit(session, d.id, "amount")
    drafts.cancel(session, d.id)
    assert d.status == "cancelled" and d.editing is None   # objek yang sudah dimuat ikut berubah
    with pytest.raises(ValueError):
        drafts.apply_edit(session, d, "5rb", NOW, 77)
    assert d.amount == 10_000


def test_set_type(session):
    d = opened(session)
    for want in ("in", "in", "out"):
        assert drafts.set_type(session, d.id, want).tx_type == want


def test_warnings(session):
    d1 = filled(session, Receipt("out", NOW, "transfer", 10_000, 1_000, "admin", 12_000))
    assert drafts.warnings(session, d1) == ["Total di struk Rp 12.000, hitungan Rp 11.000"]
    midnight = wib_ts(datetime(2026, 12, 25))
    ledger.create(session, TxInput("out", midnight, "kopi", 25_000), now=NOW)
    ledger.create(session, TxInput("in", NOW, "jual", 30_000), now=NOW)
    ledger.create(session, TxInput("out", midnight - 1, "kemarin", 40_000), now=NOW)
    session.commit()

    def same(tx, mid):
        return drafts.warnings(session, opened(session, mid, tx))
    assert same(TxInput("out", NOW, "x", 25_000), 20) == ["Mungkin sudah tercatat: kopi, Rp 25.000"]
    assert same(TxInput("out", NOW, "x", 30_000), 21) == []   # tipe beda
    assert same(TxInput("out", NOW, "x", 40_000), 22) == []   # hari beda


def test_same_image_warns_even_after_edit(session):
    drafts.save(session, filled(session).id, NOW)
    unread = filled(session, replace(RECEIPT, amount=None), message_id=12)
    assert drafts.warnings(session, unread) == ["Mungkin sudah tercatat: Gaji Desember, Rp 1.000.000"]
    d = filled(session, replace(RECEIPT, amount=5, deduction=0, printed_total=None), message_id=11)
    assert drafts.warnings(session, d) == ["Mungkin sudah tercatat: Gaji Desember, Rp 1.000.000"]


def test_next_reading_is_oldest_first(session):
    a, b = reading(session, 1), reading(session, 2)
    assert drafts.next_reading(session).id == a.id
    drafts.fail(session, a, "alasan")
    assert a.status == "failed" and drafts.next_reading(session).id == b.id
    drafts.fill(session, b, RECEIPT, "h")
    assert drafts.next_reading(session) is None


def test_cleanup_removes_after_7_days(session):
    old = drafts.new_open(session, CHAT, 1, TX, NOW - 7 * 86400 - 1)
    drafts.save(session, old.id, NOW)
    keep = drafts.new_open(session, CHAT, 2, TX, NOW - 7 * 86400 + 1)
    drafts.cleanup(session, NOW)
    assert [d.id for d in session.query(Draft)] == [keep.id]
    assert count(session) == 1


def test_category_is_required_and_stored(session):
    d = opened(session, tx=replace(TX, category_id=None))
    assert drafts.problems(session, d) == ["Pilih kategori"] and drafts.save(session, d.id, NOW) is None
    for want in (2, 2, 3):
        assert drafts.set_category(session, d.id, want).category_id == want
    assert drafts.save(session, d.id, NOW).category_id == 3
    assert drafts.set_category(session, d.id, 1) is None   # sudah tersimpan


def test_unusable_category_is_not_chosen(session):
    categories.change(session, 2, active=False)
    session.commit()
    d = opened(session)
    for bad in (2, 99):
        assert drafts.set_category(session, d.id, bad).category_id == 1


def test_category_turned_off_or_deleted_while_open(session):
    a, b = opened(session, 1), opened(session, 2, replace(TX, category_id=2))
    categories.change(session, 1, active=False)
    categories.delete(session, 2)
    session.commit()
    for d in (a, b):
        assert drafts.problems(session, d) == ["Pilih kategori"] and drafts.save(session, d.id, NOW) is None
    assert count(session) == 0


def test_missing_parts_are_listed_together(session):
    d = opened(session, tx=TxInput(None, NOW, "x", None))
    assert drafts.problems(session, d) == ["Pilih Pemasukan atau Pengeluaran", "Nilai belum terbaca", "Pilih kategori"]
