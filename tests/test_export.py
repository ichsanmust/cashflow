"""Export CSV per tahun: kolomnya sama dengan impor, jadi hasilnya bisa diimpor lagi apa adanya."""
import csv
import io
from datetime import datetime

from cashflow import categories, ledger
from cashflow.ledger import TxInput
from cashflow.models import Transaction
from cashflow.timeutil import wib_ts
from conftest import NOW
from test_import_api import COMMIT, PREVIEW, send

URL = "/api/export"


def ts(*a):
    return wib_ts(datetime(*a))


ROWS = [
    TxInput("in", ts(2026, 1, 1, 0, 0, 0), "Gaji", 10_000_000, 250_000, "BPJS, pajak", 3),
    TxInput("out", ts(2026, 5, 6, 7, 8, 9), 'Kopi "susu", 2 gelas', 50, category_id=2),
    TxInput("out", ts(2026, 5, 6, 7, 8, 9), 'Kopi "susu", 2 gelas', 50),   # kembar: memang dua kali beli
    TxInput("out", ts(2026, 6, 1, 9, 30), "=1+1", 12_500, 2_500, "-admin"),
    TxInput("out", ts(2026, 6, 2, 9, 30), "'=x", 12_500),
    TxInput("out", ts(2026, 6, 3, 9, 30), "Makan  siang\nkantor \u2615", 30_000),
    TxInput("out", ts(2026, 6, 4, 9, 30), "Teh\0 manis", 5_000),
    TxInput("out", ts(2026, 6, 5, 9, 30), "Roti; =1+1; keju", 8_000),
    TxInput("out", ts(2026, 12, 31, 23, 59, 59), "Terompet", 20_000),
]


def fill(session_factory):
    with session_factory() as s:
        for tx in [TxInput("out", ts(2025, 12, 31, 23, 59, 59), "Tahun lalu", 1000), *ROWS,
                   TxInput("out", ts(2027, 1, 1), "Tahun depan", 1000)]:
            ledger.create(s, tx, NOW)
        s.commit()


def test_file_has_the_import_columns_and_only_that_year(client, session_factory):
    fill(session_factory)
    r = client.get(URL, params={"year": "2026"})
    assert r.status_code == 200 and r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == 'attachment; filename="cashflow-2026.csv"'
    assert r.headers["cache-control"] == "no-store" and r.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"), newline="")))
    assert rows[:3] == [["Waktu", "Tipe", "Kategori", "Keterangan", "Nilai", "Potongan", "Keterangan potongan"],
                        ["2026-01-01 00:00:00", "Pemasukan", "Saving", "Gaji", "10000000", "250000", "BPJS, pajak"],
                        ["2026-05-06 07:08:09", "Pengeluaran", "Playing", 'Kopi "susu", 2 gelas', "50", "", ""]]
    assert len(rows) == 1 + len(ROWS) and rows[-1][2:4] == ["", "Terompet"]


def test_text_never_becomes_a_formula(client, session_factory):
    fill(session_factory)
    rows = list(csv.reader(io.StringIO(client.get(URL, params={"year": "2026"}).content.decode("utf-8-sig"), newline="")))
    assert rows[4][3] == "'=1+1" and rows[4][6] == "'-admin"
    assert not [c for r in rows for c in r if c.startswith(("=", "+", "-", "@"))]
    # Excel berbahasa Indonesia memisah di titik koma
    text = client.get(URL, params={"year": "2026"}).content.decode("utf-8-sig")
    assert not [c for line in text.splitlines() for c in line.split(";")[1:] if c.strip().startswith(("=", "+", "-", "@"))]


def test_old_text_with_a_leading_quote_is_still_recognised(client, session_factory):
    with session_factory() as s:
        ledger.create(s, TxInput("out", ts(2026, 1, 2, 10), "'-Kopi", 5000), NOW)   # diimpor sebelum ada export
        s.commit()
    body = send(client, PREVIEW, "Waktu,Tipe,Keterangan,Nilai\n2026-01-02 10:00:00,Keluar,'-Kopi,5000\n").json()
    assert (body["ready"], body["existing"]) == (0, 1)


def test_importing_it_again_adds_nothing(client, session_factory):
    fill(session_factory)
    data = client.get(URL, params={"year": "2026"}).content
    body = send(client, PREVIEW, data).json()
    assert (body["ready"], body["existing"], body["bad_count"], body["problem"]) == (0, len(ROWS), 0, None)


def test_an_empty_database_gets_everything_back(client, session_factory):
    fill(session_factory)
    data = client.get(URL, params={"year": "2026"}).content
    with session_factory() as s:
        s.query(Transaction).delete()
        s.commit()
    body = send(client, PREVIEW, data).json()
    r = send(client, COMMIT, data, {"columns": body["columns"], "date_order": body["date_order"]})
    assert r.json() == {"added": len(ROWS), "existing": 0, "bad_count": 0}
    with session_factory() as s:
        got = [(t.tx_type, t.occurred_ts, t.description, t.amount, t.deduction, t.deduction_note, t.category_id) for t in ledger.list_year(s, 2026)]
    want = [(t.tx_type, t.occurred_ts, " ".join(t.description.replace("\0", "").replace("; =", ", =").split()), t.amount, t.deduction, t.deduction_note, t.category_id) for t in ROWS]
    assert sorted(got, key=str) == sorted(want, key=str)


def test_category_named_like_a_formula(client, session_factory):
    with session_factory() as s:
        for n, name in enumerate(("=A1", "a; =1+1", "'=B1"), 1):
            ledger.create(s, TxInput("out", ts(2026, 1, n), "x", 5000, category_id=categories.add(s, name).id), NOW)
        s.commit()
    data = client.get(URL, params={"year": "2026"}).content
    assert [r[2] for r in csv.reader(io.StringIO(data.decode("utf-8-sig")))] == ["Kategori", "'=A1", "a, =1+1", "''=B1"]
    with session_factory() as s:
        s.query(Transaction).delete()
        s.commit()
    body = send(client, PREVIEW, data).json()
    assert body["ready"] == 3 and {t["category"] for t in body["sample"]} == {"=A1", "a; =1+1", "'=B1"}


def test_year_without_transactions_and_bad_year(client):
    r = client.get(URL, params={"year": "2031"})
    assert r.status_code == 200 and len(r.text.strip().splitlines()) == 1
    assert client.get(URL, params={"year": "abc"}).status_code == 422


def test_needs_login(anon_client):
    assert anon_client.get(URL).status_code == 401


def test_summary_has_a_total_for_every_year(client, session_factory):
    assert client.get("/api/summary").json()["yearly"] == []
    with session_factory() as s:
        for tx in (TxInput("in", ts(2023, 12, 31, 23, 59), "a", 1000, 100), TxInput("out", ts(2024, 1, 1), "b", 200, 50),
                   TxInput("in", ts(2026, 3, 1), "c", 5000)):
            ledger.create(s, tx, NOW)
        s.commit()
    want = [{"year": 2023, "in": 900, "out": 0, "net": 900}, {"year": 2024, "in": 0, "out": 250, "net": -250},
            {"year": 2025, "in": 0, "out": 0, "net": 0}, {"year": 2026, "in": 5000, "out": 0, "net": 5000}]
    for year in ("2023", "2026"):   # sama untuk tahun mana pun yang dipilih
        assert client.get("/api/summary", params={"year": year}).json()["yearly"] == want
