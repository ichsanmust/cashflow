import io
from datetime import datetime

import pytest
from openpyxl import Workbook

from cashflow import importer
from cashflow.models import Transaction
from cashflow.sheets import layout
from cashflow.sheets.layout import ALL, DELETED, EDITED, LayoutProblem, check, fingerprint, needs_approval, requests
from cashflow.timeutil import fmt_wib, wib_ts
from conftest import NOW
from sheets_fake import FakeBook

NEW_YEAR = wib_ts(datetime(2027, 1, 1, 0, 30))
AT = "2026-12-26 10:00:00"


NAMES = {1: "Living", 2: "Playing", 3: "Saving"}


def to_rows(txs, names=NAMES):
    return layout.to_rows(txs, names)


def compare(year, old, db, names=NAMES, before=None):
    return layout.compare(year, old, db, set(names.values()), {str(i): n for i, n in (before or {}).items()})


def tx(id, desc, amount, **changes):
    return Transaction(**{"id": id, "tx_type": "out", "occurred_ts": NOW + id, "description": desc, "amount": amount, "deduction": 0,
                          "deduction_note": None, "category_id": 1, "created_ts": NOW, "updated_ts": NOW, **changes})


def cells(t):
    return to_rows([t])[0].cells


def sync(book, txs, year=2026, months=None, now=AT):
    db, seen = to_rows(txs), book.read()
    check(year, seen)
    out = requests(year, seen, db, compare(year, seen.old, db), now, months)
    book.apply(out)
    return out


# ---- perbandingan ----------------------------------------------------------------
def test_order_alone_is_not_a_change():
    db = to_rows([tx(1, "Kopi", 5000), tx(2, "Makan", 20000), tx(3, "Gaji", 8_000_000, tx_type="in")])
    d = compare(2026, [r.cells for r in reversed(db)], db)
    assert (d.edited, d.deleted, d.moved_out) == ([], [], False)


def test_edited_row_keeps_its_old_content():
    old, new = tx(1, "Kopi", 5000), tx(1, "Kopi", 7000, updated_ts=NOW + 60)
    d = compare(2026, [cells(old)], to_rows([new]))
    assert d.edited == [(cells(old), fmt_wib(NOW + 60))] and d.deleted == []


def test_saving_without_a_change_is_not_an_edit():
    d = compare(2026, [cells(tx(1, "Kopi", 5000))], to_rows([tx(1, "Kopi", 5000, updated_ts=NOW + 60)]))
    assert d.edited == [] and d.deleted == []


def test_deleted_twin_is_still_reported():
    a, b = tx(1, "Parkir", 2000, occurred_ts=NOW), tx(2, "Parkir", 2000, occurred_ts=NOW)
    assert compare(2026, [cells(a), cells(b)], to_rows([a])).deleted == [cells(b)]


def test_restored_by_import_is_not_deleted():
    d = compare(2026, [cells(tx(1, "Kopi", 5000, occurred_ts=NOW))], to_rows([tx(9, "Kopi", 5000, occurred_ts=NOW, created_ts=NOW + 99)]))
    assert d.deleted == [] and d.edited == []


def test_recorded_again_with_another_deduction_keeps_the_old_one():
    old = tx(1, "Makan", 75000, deduction=2500, deduction_note="Admin", occurred_ts=NOW)
    d = compare(2026, [cells(old)], to_rows([tx(9, "Makan", 75000, occurred_ts=NOW, created_ts=NOW + 99, updated_ts=NOW + 99)]))
    assert d.edited == [(cells(old), fmt_wib(NOW + 99))] and d.deleted == []


def test_twins_with_different_deductions_match_exactly():
    a, b = tx(1, "Makan", 1000, occurred_ts=NOW), tx(2, "Makan", 1000, deduction=5, occurred_ts=NOW)
    again = [tx(8, "Makan", 1000, deduction=5, occurred_ts=NOW, created_ts=NOW + 9), tx(9, "Makan", 1000, occurred_ts=NOW, created_ts=NOW + 9)]
    d = compare(2026, [cells(a), cells(b)], to_rows(again))
    assert d.edited == [] and d.deleted == []


def test_reused_id_does_not_hide_a_lost_transaction():
    old = cells(tx(1, "Kopi", 5000))
    assert compare(2026, [old], to_rows([tx(1, "Bensin", 50000, created_ts=NOW + 99)])).deleted == [old]


def test_moving_to_another_year_is_an_edit():
    old, new = tx(1, "Kopi", 5000), tx(1, "Kopi", 5000, occurred_ts=NEW_YEAR)
    d = compare(2026, [cells(old)], to_rows([new]))
    assert len(d.edited) == 1 and d.deleted == [] and d.moved_out


def test_new_year_follows_wib():
    r = to_rows([tx(1, "Kembang api", 50000, occurred_ts=NEW_YEAR)])[0]
    assert (r.year, r.month) == (2027, 1)


def test_values_as_google_sends_them():
    raw = cells(tx(1, "Kopi", 75000))
    sent = (*raw[:4], 75000.0, None, "", 1.0, raw[8])
    assert compare(2026, [sent], to_rows([tx(1, "Kopi", 75000)])) == compare(2026, [raw], to_rows([tx(1, "Kopi", 75000)]))
    assert compare(2026, [sent], to_rows([tx(1, "Kopi", 75000)])).edited == []


def test_rows_typed_by_hand_are_kept():
    d = compare(2026, [("2026-12-01", "Pengeluaran", "", "Ketik sendiri", 1000)], to_rows([tx(1, "Kopi", 5000)]))
    assert d.deleted == [("2026-12-01", "Pengeluaran", "", "Ketik sendiri", 1000, "", "", "", "")]


@pytest.mark.parametrize("gone, left, stop", [(10, 5, False), (11, 5, True), (1, 0, True), (0, 0, False)])
def test_brake(gone, left, stop):
    txs = [tx(i, f"T{i}", 1000) for i in range(1, gone + left + 1)]
    old, db = [cells(t) for t in txs], to_rows(txs[gone:])
    assert needs_approval(compare(2026, old, db), old, db) is stop


# ---- kategori --------------------------------------------------------------------
def test_changed_category_keeps_the_old_row():
    old = cells(tx(1, "Kopi", 5000))
    d = compare(2026, [old], to_rows([tx(1, "Kopi", 5000, category_id=2, updated_ts=NOW + 60)]))
    assert d.edited == [(old, fmt_wib(NOW + 60))] and d.deleted == []


def test_emptied_category_is_an_edit():
    assert len(compare(2026, [cells(tx(1, "Kopi", 5000))], to_rows([tx(1, "Kopi", 5000, category_id=None)])).edited) == 1


@pytest.mark.parametrize("amount, edits", [(5000, 0), (6000, 1)])
def test_filled_or_renamed_category_alone_is_not_an_edit(amount, edits):
    now = [tx(1, "Kopi", amount)]
    assert len(compare(2026, [cells(tx(1, "Kopi", 5000, category_id=None))], to_rows(now)).edited) == edits
    new_names = {**NAMES, 1: "Hidup"}
    assert len(compare(2026, [cells(tx(1, "Kopi", 5000))], to_rows(now, new_names), new_names).edited) == edits


def test_old_name_used_by_another_category():
    old = [cells(tx(1, "Kopi", 5000)), cells(tx(2, "Teh", 5000, category_id=2)), cells(tx(3, "Roti", 5000))]
    swapped = {1: "Playing", 2: "Living", 3: "Saving"}
    now = to_rows([tx(1, "Kopi", 5000), tx(2, "Teh", 5000, category_id=2), tx(3, "Roti", 5000, category_id=3)], swapped)
    assert [c[3] for c, _ in compare(2026, old, now, swapped, NAMES).edited] == ["Roti"]   # hanya yang benar-benar pindah


def test_restored_with_a_new_id_and_another_category_name():
    old = [cells(tx(i, "Kopi", 5000, occurred_ts=NOW, category_id=c)) for i, c in ((1, None), (2, 1), (3, 2))]
    names = {**NAMES, 1: "Hidup"}
    again = [tx(10 + i, "Kopi", 5000, occurred_ts=NOW, created_ts=NOW + 99, category_id=c) for i, c in enumerate((3, 1, 2))]
    d = compare(2026, old, to_rows(again, names), names)
    assert d.edited == [] and d.deleted == []


@pytest.mark.parametrize("title", [ALL, "2026-12", EDITED, DELETED])
def test_file_from_before_categories_asks_for_a_new_one(title):
    head = [h for h in layout.expected_header(title) if h != "Kategori"]
    for extra in ([], ["kolom saya"]):
        book = FakeBook()
        book.add(title, [[]] * (layout.header_row(title) - 1) + [head + extra])
        with pytest.raises(LayoutProblem, match="sebelum ada kategori"):
            check(2026, book.read())


# ---- isi -------------------------------------------------------------------------
NOV = wib_ts(datetime(2026, 11, 5, 8))
DEC = [tx(1, "Gaji", 8_000_000, tx_type="in", occurred_ts=wib_ts(datetime(2026, 12, 1, 9))),
       tx(2, "Makan", 75_000, deduction=2_500, deduction_note="Admin", occurred_ts=wib_ts(datetime(2026, 12, 3, 12, 10)))]


def test_empty_file_gets_every_tab():
    book = FakeBook()
    sync(book, [*DEC, tx(3, "Kopi", 5000, occurred_ts=NOV)])
    assert book.titles() == [ALL, "2026-12", "2026-11", EDITED, DELETED] and sorted(book.protected) == sorted(book.titles())
    assert book.values("2026-12") == [
        ["Masuk", 8_000_000], ["Keluar", 77_500], ["Sisa", 7_922_500], [],
        ["Waktu", "Tipe", "Kategori", "Keterangan", "Nilai", "Potongan", "Keterangan potongan", "Total"],
        ["2026-12-01 09:00:00", "Pemasukan", "Living", "Gaji", 8_000_000, "", "", 8_000_000],
        ["2026-12-03 12:10:00", "Pengeluaran", "Living", "Makan", 75_000, 2_500, "Admin", 77_500]]
    assert book.values(ALL)[0] == ["Waktu", "Tipe", "Kategori", "Keterangan", "Nilai", "Potongan", "Keterangan potongan", "ID", "Dicatat"]
    assert [r[3] for r in book.values(ALL)[1:]] == ["Kopi", "Gaji", "Makan"]
    assert book.values(EDITED) == [[*book.values(ALL)[0], "Diedit pada"]]
    assert book.values(DELETED) == [[*book.values(ALL)[0], "Dihapus pada"]]


def test_months_stay_in_order_when_added_later():
    book = FakeBook()
    sync(book, [tx(1, "a", 1, occurred_ts=wib_ts(datetime(2026, 10, 1)))])
    sync(book, [tx(1, "a", 1, occurred_ts=wib_ts(datetime(2026, 10, 1))), *[tx(m, "b", 1, occurred_ts=wib_ts(datetime(2026, m, 1))) for m in (9, 11, 12)]])
    assert book.titles() == [ALL, "2026-12", "2026-11", "2026-10", "2026-09", EDITED, DELETED]


def test_shrinking_leaves_nothing_behind():
    book, txs = FakeBook(), [tx(i, f"T{i}", 1000) for i in range(1, 6)]
    sync(book, txs)
    sync(book, txs[:2])
    assert len(book.values(ALL)) == 3 and len(book.values("2026-12")) == 7 and len(book.values(DELETED)) == 4
    assert book.values(DELETED)[1][-1] == AT
    sync(book, [])
    assert book.values("2026-12")[:3] == [["Masuk", 0], ["Keluar", 0], ["Sisa", 0]] and len(book.values("2026-12")) == 5
    assert len(book.values(DELETED)) == 6


def test_growing_past_the_grid():
    book = FakeBook()
    sync(book, [tx(1, "a", 1)])
    sync(book, [tx(i, "a", i) for i in range(1, 251)])
    assert len(book.values(ALL)) == 251


def test_only_the_changed_months_are_written():
    book = FakeBook()
    sync(book, [*DEC, tx(3, "Kopi", 5000, occurred_ts=NOV)])
    book.tab("2026-11")["cells"][0][0] = "tidak disentuh"
    sync(book, [*DEC, tx(3, "Teh", 5000, occurred_ts=NOV), tx(4, "Lama", 1, occurred_ts=wib_ts(datetime(2026, 3, 1)))], months={12})
    assert book.values("2026-11")[0][0] == "tidak disentuh" and "2026-03" in book.titles()   # tab yang belum ada tetap dibuat
    assert [r[3] for r in book.values(EDITED)[1:]] == ["Kopi"]


def test_owner_tabs_and_columns_are_untouched():
    book = FakeBook()
    book.add("Grafik saya", [["=SUM(A1)"]])
    sync(book, DEC)
    book.tab(ALL)["cells"][1] += ["catatan saya"]
    sync(book, DEC)
    assert book.values("Grafik saya") == [["=SUM(A1)"]] and book.values(ALL)[1][9] == "catatan saya"
    assert book.titles()[0] == ALL
    book.tabs.reverse()
    sync(book, DEC)
    assert book.titles()[0] == ALL


def test_text_is_never_a_formula():
    book = FakeBook()
    sync(book, [tx(1, "=1+1", 1000), tx(2, "+62 812", 1000), tx(3, "'kutip", 1000)])
    assert [r[3] for r in book.values(ALL)[1:]] == ["=1+1", "+62 812", "'kutip"]


@pytest.mark.parametrize("title", [ALL, "2026-12", EDITED, DELETED])
@pytest.mark.parametrize("content", [[["Belanja", "Harga"], ["Beras", 1]], [[], ["Beras", 1]]])
def test_someone_elses_tab_is_refused(title, content):
    book = FakeBook()
    book.add(title, content)
    with pytest.raises(LayoutProblem, match=title):
        check(2026, book.read())


def test_owner_tab_named_like_another_year_is_fine():
    book = FakeBook()
    book.add("2025-03", [["Catatan"]])
    sync(book, DEC)
    assert book.values("2025-03") == [["Catatan"]]


def test_empty_history_tabs_have_no_format_that_append_could_count():
    out = sync(FakeBook(), DEC)
    ids = {r["addSheet"]["properties"]["title"]: r["addSheet"]["properties"]["sheetId"] for r in out if "addSheet" in r}
    formatted = {r["repeatCell"]["range"]["sheetId"] for r in out if "repeatCell" in r}
    assert ids[ALL] in formatted and not {ids[EDITED], ids[DELETED]} & formatted
    assert [r for r in out if "appendCells" in r] == []   # judulnya ditulis langsung di baris 1


def test_swapped_link_is_refused():
    book = FakeBook()
    sync(book, [tx(1, "a", 1, occurred_ts=wib_ts(datetime(2025, 5, 1)))], year=2025)
    with pytest.raises(LayoutProblem, match="tertukar"):
        check(2026, book.read())


def test_fingerprint_follows_the_content():
    a = to_rows(DEC)
    assert fingerprint(a) == fingerprint(to_rows(reversed(DEC))) != fingerprint(a[:1])
    assert fingerprint(to_rows([tx(1, "a", 1, updated_ts=NOW + 5)])) == fingerprint(to_rows([tx(1, "a", 1)]))


# ---- pemulihan -------------------------------------------------------------------
def test_download_and_import_restores_everything(session):
    txs = [*DEC, tx(3, "=1+1", 5000, occurred_ts=NOV, category_id=None), tx(4, "Parkir", 2000, occurred_ts=NOV), tx(5, "Parkir", 2000, occurred_ts=NOV),
           tx(6, "+62 812", 1500, deduction=100, deduction_note="-admin", occurred_ts=NOV)]
    book = FakeBook()
    sync(book, txs)
    wb = Workbook()
    wb.remove(wb.active)
    for title in book.titles():
        ws = wb.create_sheet(title)
        for r, row in enumerate(book.values(title), 1):
            for c, value in enumerate(row, 1):
                if value != "":
                    cell = ws.cell(r, c, value)
                    cell.data_type = "s" if isinstance(value, str) else "n"
    raw = io.BytesIO()
    wb.save(raw)
    table = importer.open_file(raw.getvalue())
    assert table.sheets[table.sheet] == ALL
    plan = importer.plan(session, table, importer.guess_columns(table.headers), "dmy")
    assert plan.bad == [] and importer.commit(session, plan, NOW + 500) == 6
    restored = session.query(Transaction).all()
    assert [r.cells[:7] for r in to_rows(restored)] == [r.cells[:7] for r in to_rows(txs)]
    d = compare(2026, book.read().old, to_rows(restored))   # sinkron berikutnya tidak memenuhi Dihapus
    assert d.deleted == [] and d.edited == []
