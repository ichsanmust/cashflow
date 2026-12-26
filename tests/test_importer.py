from datetime import datetime
from io import BytesIO

import pytest
from openpyxl import Workbook

from cashflow import categories, importer, ledger
from cashflow.importer import commit, from_excel, guess_columns, guess_order, open_file, read
from cashflow.models import Transaction
from cashflow.timeutil import wib_ts
from conftest import NOW

CSV = ("Timestamp,Tipe,Keterangan,Nilai\n25/12/2026 9:05:00,Pengeluaran,Kopi,25.000\n"
       "25/12/2026 9:05:00,Pengeluaran,Kopi,25.000\n,Pemasukan,Gaji,1000000\n")
COLS = {"time": 0, "type": 1, "description": 2, "amount": 3}
FULL = {**COLS, "deduction": 4, "deduction_note": 5}


def plan(s, text, columns, order):
    return importer.plan(s, importer.from_csv(text), columns, order)


def at(*parts):
    return wib_ts(datetime(*parts))


def one(session, *cells, order="dmy", columns=FULL):
    p = plan(session, "a,b,c,d,e,f\n" + ",".join(f'"{c}"' for c in cells) + "\n", columns, order)
    return p.ready[0] if p.ready else p.bad[0][1]


def test_plan(session):
    p = plan(session, CSV, COLS, "dmy")
    assert len(p.ready) == 2 and p.bad == [(4, "Waktu kosong")]   # nomor baris seperti di spreadsheet
    t = p.ready[0]
    assert (t.tx_type, t.occurred_ts, t.description, t.amount, t.deduction) == ("out", at(2026, 12, 25, 9, 5), "Kopi", 25_000, 0)


def test_commit_and_reimport_adds_nothing(session):
    assert commit(session, plan(session, CSV, COLS, "dmy"), NOW) == 2
    session.rollback()   # sudah tersimpan
    assert [t.created_ts for t in session.query(Transaction)] == [NOW, NOW]
    p = plan(session, CSV, COLS, "dmy")
    assert p.ready == [] and p.existing == 2


def test_reimport_with_new_rows_adds_only_those(session):
    commit(session, plan(session, CSV, COLS, "dmy"), NOW)
    row = "25/12/2026 9:05:00,Pengeluaran,Kopi,25.000\n"
    p = plan(session, CSV + row + "26/12/2026,Masuk,Jual,5000\n", COLS, "dmy")
    assert p.existing == 2 and [t.description for t in p.ready] == ["Kopi", "Jual"]


def test_same_row_is_recognised_without_its_deduction(session):
    """Kolom potongan baru dicocokkan belakangan, atau potongannya diubah di web: tetap transaksi yang sama."""
    text = "a,b,c,d,e,f\n25/12/2026,Masuk,Gaji,1000000,30000,pajak\n"
    commit(session, plan(session, text, COLS, "dmy"), NOW)
    p = plan(session, text, FULL, "dmy")
    assert p.ready == [] and p.existing == 1


@pytest.mark.parametrize("raw", ["1.5", "12.5", "0.5", "25,5", "1,250.5", "Rp 12.5", "12.5,-"])
def test_fraction_is_not_rounded(session, raw):   # 12.500 di sheet berbahasa Inggris bisa terekspor sebagai 12.5
    assert "pecahan" in one(session, "25/12/2026", "Masuk", "x", raw)
    assert "pecahan" in one(session, "25/12/2026", "Masuk", "x", "50000", raw)


@pytest.mark.parametrize("raw,want", [("25000.00", 25_000), ("1,5jt", 1_500_000), ("25.000,00", 25_000), ("25,000", 25_000)])
def test_whole_amounts_still_read(session, raw, want):
    assert one(session, "25/12/2026", "Masuk", "x", raw).amount == want


def warn(session, *dates, order="dmy", amount="5000"):
    return plan(session, "a,b,c,d\n" + "".join(f"{d},Masuk,x,{amount}\n" for d in dates), COLS, order).warnings


def test_date_order_warnings(session):
    assert warn(session, "25/12/2026", "03/04/2026", "2026-12-25") == []
    w, = warn(session, "25/12/2026", "03/04/2026", "12/25/2026", "12/26/2026")
    assert "2 tanggal" in w and "baris 4" in w and "bulan/hari" in w
    w, = warn(session, "25/12/2026", "12/25/2026", order="mdy")
    assert "1 tanggal" in w and "baris 2" in w and "hari/bulan" in w
    w, = warn(session, "03/04/2026")
    assert "tidak bisa dipastikan" in w
    assert warn(session, "2026-12-25") == [] == warn(session, "05/05/2026")


def test_tiny_amounts_warn(session):
    w, = warn(session, "25/12/2026", "26/12/2026", amount="25")
    assert "2 baris" in w and "Rp 25" in w and "baris 2" in w


def test_extra_cells_make_the_row_bad(session):
    p = plan(session, "a,b,c,d\n25/12/2026,Keluar,x,25,000\n25/12/2026,Keluar,x,5000,,\n", COLS, "dmy")
    assert len(p.ready) == 1 and p.bad[0][0] == 2 and "kolom" in p.bad[0][1]


def test_commit_is_all_or_nothing(session):
    p = plan(session, CSV, COLS, "dmy")
    p.ready[1].amount = 0
    with pytest.raises(ValueError):
        commit(session, p, NOW)
    session.commit()
    assert session.query(Transaction).count() == 0


def test_date_order(session):
    assert one(session, "03/04/2026", "Masuk", "x", "1").occurred_ts == at(2026, 4, 3, 12, 0)
    assert one(session, "03/04/2026", "Masuk", "x", "1", order="mdy").occurred_ts == at(2026, 3, 4, 12, 0)
    assert "Waktu tidak dikenali" in one(session, "25/12/2026", "Masuk", "x", "1", order="mdy")


@pytest.mark.parametrize("raw,want", [
    ("2026-12-25", (2026, 12, 25, 12, 0)), ("2026-12-25 08:15:30", (2026, 12, 25, 8, 15, 30)),
    ("2026-12-25T08:15", (2026, 12, 25, 8, 15)), ("25-12-26 9.05", (2026, 12, 25, 9, 5)),
    ("25/12/2026 9.05.07", (2026, 12, 25, 9, 5, 7)), ("25/12/2026 9:05:00 PM", (2026, 12, 25, 21, 5)),
    ("25/12/2026 12:05 AM", (2026, 12, 25, 0, 5)), ("1/1/2027 0:30", (2027, 1, 1, 0, 30))])
def test_time_formats(session, raw, want):
    assert one(session, raw, "Masuk", "x", "1").occurred_ts == at(*want)


@pytest.mark.parametrize("sep", [";", "\t", ","])
def test_separators_and_bom(session, sep):
    p = plan(session, "\ufeff" + CSV.replace(",", sep), COLS, "dmy")
    assert len(p.ready) == 2


def test_amounts_types_and_deduction(session):
    t = one(session, "25/12/2026", " MASUK ", "Gaji", "Rp1.000.000", "30.000", "pajak")
    assert (t.tx_type, t.amount, t.deduction, t.deduction_note) == ("in", 1_000_000, 30_000, "pajak")
    assert one(session, "25/12/2026", "keluar", "x", "Rp10.000", "-", "").deduction == 0
    assert one(session, "25/12/2026", "Pemasukan", "x", "25000", "", "").amount == 25_000


@pytest.mark.parametrize("cells,word", [
    (("kemarin", "Masuk", "x", "1"), "Waktu"), (("25/12/2026", "", "x", "1"), "Tipe kosong"),
    (("25/12/2026", "Transfer", "x", "1"), "Tipe"), (("25/12/2026", "Masuk", "", "1"), "Keterangan"),
    (("25/12/2026", "Masuk", "x", ""), "Nilai kosong"), (("25/12/2026", "Masuk", "x", "-5"), "Nilai"),
    (("25/12/2026", "Masuk", "x", "0"), "Nilai"), (("25/12/1926", "Masuk", "x", "1"), "Waktu"),
    (("25/12/2026", "Masuk", "x", "1", "abc"), "Potongan"), (("25/12/2026", "Masuk", "x", "1", "5"), "Potongan"),
    (("25/12/2026", "Masuk", "x" * 256, "1"), "255"), (("25/12/2026",), "Tipe kosong; Keterangan")])
def test_bad_rows_say_why(session, cells, word):
    assert word in one(session, *cells)


def test_blank_and_multiline_rows_keep_spreadsheet_numbers(session):
    text = 'a,b,c,d\n25/12/2026,Masuk,"dua\nbaris",5\n\n,,,\n25/12/2026,Masuk,x,abc\n'
    p = plan(session, text, COLS, "dmy")
    assert p.ready[0].description == "dua baris" and [n for n, _ in p.bad] == [5]


def test_guess_columns():
    assert guess_columns(["Timestamp", "Tipe", "Keterangan", "Nilai", "Potongan", "Keterangan Potongan"]) == dict(
        time=0, type=1, description=2, amount=3, deduction=4, deduction_note=5, category=None)
    assert guess_columns(["Stempel waktu", "Waktu", "Tipe (Pemasukan / Pengeluaran)", "nilai (Rp)", "KETERANGAN"]) == dict(
        time=1, type=2, description=4, amount=3, deduction=None, deduction_note=None, category=None)
    for form_time in ("Timestamp", "Stempel waktu", "Cap waktu"):
        for real in ("Tanggal Transaksi", "Waktu transaksi", "Tanggal"):
            assert guess_columns([form_time, real])["time"] == 1
        assert guess_columns([form_time, "x"])["time"] == 0
    assert guess_columns(["Timestamp (WIB)", "x"])["time"] == 0
    assert set(guess_columns(["a", "b"]).values()) == {None}


def test_guess_order():
    assert guess_order(["", "03/04/2026", "12/25/2026"]) == "mdy"
    assert guess_order(["03/04/2026"]) == "dmy" == guess_order(["25/12/2026"]) == guess_order(["2026-12-25"])


@pytest.mark.parametrize("text", ["", "\n\n", "satu kolom\n1\n"])
def test_read_rejects(text):
    with pytest.raises(ValueError):
        read(text)


@pytest.mark.parametrize("columns", [{}, {**COLS, "amount": None}, {**COLS, "amount": 9}, {**COLS, "amount": -1},
                                     {**COLS, "amount": True}, {**COLS, "amount": 2}])
def test_bad_columns(session, columns):
    with pytest.raises(ValueError):
        plan(session, CSV, columns, "dmy")


def test_bad_order(session):
    with pytest.raises(ValueError):
        plan(session, CSV, COLS, "ymd")


def test_mixed_notes_are_sent_together(session):
    from sqlalchemy import event
    text = "a,b,c,d,e,f\n" + "".join(f"25/12/2026,Masuk,x{i},50,{'5,pajak' if i % 2 else ','}\n" for i in range(50))
    p, seen = plan(session, text, FULL, "dmy"), []
    event.listen(session.get_bind(), "before_cursor_execute", lambda *a: seen.append(a[2]))
    commit(session, p, NOW)
    assert len([q for q in seen if q.startswith("INSERT")]) == 1
    assert session.query(Transaction).filter_by(deduction_note=None).count() == 25


def test_large_file_is_quick(session):
    text = "a,b,c,d\n" + "".join(f"25/12/2026 9:05,Masuk,x{i},{i + 1}\n" for i in range(5000))
    assert commit(session, plan(session, text, COLS, "dmy"), NOW) == 5000
    assert ledger.totals(session.query(Transaction))["in"] == sum(range(1, 5001))
    assert plan(session, text, COLS, "dmy").existing == 5000


HEAD = ["Timestamp", "Jumlah", "Tipe", "Keterangan"]


def xlsx(*rows, before=(), after=()):
    """Sheet utama seperti spreadsheet pemilik, bisa diapit sheet lain."""
    wb = Workbook()
    wb.remove(wb.active)
    for name, content in [*before, ("Form_Responses1", rows), *after]:
        ws = wb.create_sheet(name)
        for row in content:
            ws.append(row)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def test_excel_like_the_owners_sheet(session):
    t = open_file(xlsx(HEAD, [datetime(2025, 1, 1, 4, 23, 5), 65000, "Pengeluaran", "Paket Netflix Basic"],
                       [], [datetime(2025, 1, 5, 13, 25, 20), 85521.0, "Pengeluaran", "Travel sukabumi bandung"],
                       [datetime(2025, 2, 1), 12.5, "Pemasukan", "Rusak"]))
    p = importer.plan(session, t, guess_columns(t.headers), "mdy")   # tanggal Excel tidak bergantung pada urutan
    assert [(x.occurred_ts, x.amount, x.tx_type, x.description) for x in p.ready] == [
        (at(2025, 1, 1, 4, 23, 5), 65_000, "out", "Paket Netflix Basic"),
        (at(2025, 1, 5, 13, 25, 20), 85_521, "out", "Travel sukabumi bandung")]
    assert p.warnings == [] and [n for n, _ in p.bad] == [5] and "pecahan" in p.bad[0][1]


def test_excel_and_csv_of_the_same_data_are_the_same(session):
    csv = "Timestamp,Jumlah,Tipe,Keterangan\n01/01/2025 4:23:05,65.000,Pengeluaran,Netflix\n05/01/2025,5.000,Pemasukan,Jual\n"
    wb = Workbook()
    for row in (HEAD, [datetime(2025, 1, 1, 4, 23, 5), 65000, "Pengeluaran", "Netflix"], [datetime(2025, 1, 5), 5000, "Pemasukan", "Jual"]):
        wb.active.append(row)
    wb.active["A3"].number_format = "dd/mm/yyyy"   # tanggal saja: jam 12, sama dengan CSV
    out = BytesIO()
    wb.save(out)
    cols = guess_columns(HEAD)
    assert commit(session, plan(session, csv, cols, "dmy"), NOW) == 2
    p = importer.plan(session, open_file(out.getvalue()), cols, "dmy")
    assert p.ready == [] and p.existing == 2


def test_excel_sheet_and_header_are_found():
    data = xlsx(["Laporan"], HEAD, ["01/01/2025", 5000, "Masuk", "x", "total di samping", 9],
                before=[("Kosong", []), ("Resume", [["Bulan", "Sisa"], ["Januari", 5]])], after=[("Lain", [HEAD])])
    t = open_file(data)
    assert (t.sheets, t.sheet, t.headers) == (["Kosong", "Resume", "Form_Responses1", "Lain"], 2, HEAD)
    assert t.rows == [(3, ["01/01/2025", "5000", "Masuk", "x"])]
    assert open_file(data, 1).headers == ["Bulan", "Sisa"]
    for sheet, word in ((0, "judul kolom"), (9, "sheet"), (-1, "sheet")):
        with pytest.raises(ValueError, match=word):
            open_file(data, sheet)


@pytest.mark.parametrize("data,word", [(b"PK\x03\x04rusak", "Excel"), (b"\xd0\xcf\x11\xe0abc", "xlsx"), (b"\xff\xd8\0\0", "bukan CSV"),
                                       ("Ket,é\n".encode("latin-1"), "UTF-8"), (b"", "judul")])
def test_unreadable_files_are_explained(data, word):
    with pytest.raises(ValueError, match=word):
        open_file(data)


def test_size_limits(monkeypatch):
    data = xlsx(HEAD, *[["01/01/2025", 5000, "Masuk", "x"]] * 5)
    monkeypatch.setattr(importer, "MAX_ROWS", 4)
    for f in (lambda: from_excel(data), lambda: importer.from_csv("a,b\n" + "1,2\n" * 5)):
        with pytest.raises(ValueError, match="lebih dari 4 baris"):
            f()
    monkeypatch.setattr(importer, "_MAX_UNZIPPED", 100)
    with pytest.raises(ValueError, match="terlalu besar"):
        from_excel(data)


def test_progress_reaches_the_end(session):
    seen = []
    t = open_file(xlsx(HEAD, *[["01/01/2025", 5000 + i, "Masuk", "x"] for i in range(1200)]), None, lambda *a: seen.append(a))
    p = importer.plan(session, t, guess_columns(HEAD), "dmy", lambda *a: seen.append(a))
    commit(session, p, NOW, lambda *a: seen.append(a))
    assert {a[0] for a in seen} == {"Membaca file", "Memeriksa baris", "Menyimpan transaksi"}
    assert ("Memeriksa baris", 1200, 1200) in seen and seen[-1] == ("Menyimpan transaksi", 1200, 1200)


@pytest.mark.parametrize("value,fmt,ok", [
    (125.999, "General", None), (1234.996, "General", None), (65.999, "General", None), (0.5, "General", None),
    (125, "0.000", None), (125.0, "#,##0.000", None), (65000.0000001, "#,##0", 65_000), (65000, "#,##0.00", 65_000), (65000, "#,##0", 65_000)])
def test_excel_amounts_are_never_guessed(session, value, fmt, ok):
    wb = Workbook()
    wb.active.append(HEAD)
    wb.active.append([datetime(2025, 1, 1, 5), value, "Masuk", 3.5])
    wb.active["B2"].number_format = fmt
    out = BytesIO()
    wb.save(out)
    p = importer.plan(session, open_file(out.getvalue()), guess_columns(HEAD), "dmy")
    if ok:
        assert [(t.amount, t.description) for t in p.ready] == [(ok, "3.5")]
    else:
        assert p.ready == [] and p.bad[0][1].startswith("Nilai: ")


def test_mixed_real_and_text_dates_warn(session):
    def warnings(*dates):
        t = open_file(xlsx(HEAD, *[[d, 5000, "Masuk", "x"] for d in dates]))
        return importer.plan(session, t, guess_columns(HEAD), "dmy").warnings
    mixed = warnings(datetime(2025, 5, 1), "13/01/2025", "31/01/2025")
    assert len(mixed) == 1 and "baris 2" in mixed[0] and "baris 3" in mixed[0]
    assert warnings(datetime(2025, 5, 1), datetime(2025, 5, 2)) == [] == warnings("13/01/2025")


def test_title_row_is_not_taken_as_header():
    head = ["Timestamp", "Rp", "Tipe", "Keterangan"]
    assert open_file(xlsx(["Laporan", 2025], head, ["01/01/2025", 5, "Masuk", "x"])).headers == head


def test_impossible_row_numbers_stop(monkeypatch):
    monkeypatch.setattr(importer, "_LAST_ROW", 5)
    with pytest.raises(ValueError, match="tidak bisa dibaca"):
        open_file(xlsx(HEAD, *[[]] * 8, ["01/01/2025", 5, "Masuk", "x"]))


WITH = {"time": 0, "type": 1, "category": 2, "description": 3, "amount": 4}


def with_category(session, *names, columns=WITH):
    rows = "".join(f"25/12/2026,Masuk,{name},x{i},5000\n" for i, name in enumerate(names))
    return plan(session, "Waktu,Tipe,Kategori,Keterangan,Nilai\n" + rows, columns, "dmy")


def test_category_column_is_guessed():
    assert guess_columns(["Waktu", "Tipe", "Kategori", "Keterangan", "Nilai"])["category"] == 2
    assert guess_columns(["Date", "Type", "Description", "Amount", "Category"])["category"] == 4
    assert guess_columns(HEAD)["category"] is None
    mixed = guess_columns(["Waktu", "Tipe", "Kategori/Keterangan", "Nilai"])
    assert (mixed["description"], mixed["category"]) == (2, None)


def test_category_ignores_case(session):
    assert [t.category_id for t in with_category(session, "LIVING", " playing ", "Saving").ready] == [1, 2, 3]


def test_empty_category_is_allowed_and_counted(session):
    p = with_category(session, "", "Living", "")
    assert [t.category_id for t in p.ready] == [None, 1, None] and "2 baris tanpa kategori" in p.warnings[0]
    commit(session, p, NOW)
    assert with_category(session, "", "Living", "").warnings == []   # semuanya sudah tercatat


def test_import_without_a_category_column(session):
    p = with_category(session, "Hobi", columns={**WITH, "category": None})
    assert [t.category_id for t in p.ready] == [None] and p.warnings == [] == p.bad


def test_unknown_category_is_a_bad_row(session):
    assert with_category(session, "Hobi").bad == [(2, 'Kategori tidak dikenali: "Hobi". Tambahkan dulu di Setting.')]


def test_inactive_category_is_still_known(session):
    categories.change(session, 2, active=False)
    assert with_category(session, "Playing").ready[0].category_id == 2


def test_another_category_is_the_same_transaction(session):
    commit(session, with_category(session, "Living"), NOW)
    p = with_category(session, "Playing")
    assert (p.ready, p.existing) == ([], 1)


@pytest.mark.parametrize("name", ["Living", "=A1"])
def test_template_is_fully_recognized(session, name):
    if name != "Living":
        categories.add(session, name)
    t = open_file(importer.template(name))
    columns = guess_columns(t.headers)
    assert t.headers == list(importer.FIELDS.values()) and None not in columns.values()
    p = importer.plan(session, t, columns, guess_order([]))
    x, = p.ready
    assert p.bad == [] and p.warnings == []
    assert (x.occurred_ts, x.tx_type, x.description, x.amount, x.deduction, x.deduction_note) == (
        at(2026, 1, 31, 12), "out", "Contoh, hapus baris ini", 25_000, 1_000, "Biaya admin")
    assert categories.names(session)[x.category_id] == name
