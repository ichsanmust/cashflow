from cashflow.bot.cards import render, render_menu, render_prompt
from cashflow.models import Draft
from cashflow.timeutil import wib_ts
from datetime import datetime

NINE = wib_ts(datetime(2026, 12, 25, 9, 0))


def draft(**kw):
    return Draft(**{**dict(id=7, status="open", tx_type="in", occurred_ts=NINE, description="Gaji Desember",
                           amount=1_000_000, deduction=30_000, deduction_note="pajak"), **kw})


def labels(buttons):
    return [[label for label, _ in row] for row in buttons]


def test_card_text():
    text, buttons = render(draft(), [], [])
    assert text == ("Pemasukan\nWaktu      : 25 Des 2026, 09:00\nKeterangan : Gaji Desember\n"
                    "Nilai      : Rp 1.000.000\nPotongan   : Rp 30.000 (pajak)\nTotal      : Rp 970.000")
    assert labels(buttons) == [["✓ Pemasukan", "Pengeluaran"], ["Simpan", "Ubah", "Batal"]]
    assert [data for _, data in buttons[1]] == ["d:7:save", "d:7:edit", "d:7:cancel"]


def test_expense_card():
    text, _ = render(draft(tx_type="out", amount=10_000, deduction=1_000, deduction_note="admin"), [], [])
    assert text.endswith("Nilai      : Rp 10.000\nAdmin      : Rp 1.000\nTotal      : Rp 11.000")
    text, _ = render(draft(tx_type="out", amount=10_000, deduction=0, deduction_note=None), [], [])
    assert "Admin" not in text and text.endswith("Total      : Rp 10.000")


def test_no_save_button_when_incomplete():
    text, buttons = render(draft(amount=None, deduction=0), [], ["Nilai belum terbaca"])
    assert "Nilai      : belum terbaca" in text and "Total" not in text
    assert "Belum bisa disimpan:\n- Nilai belum terbaca" in text
    assert labels(buttons) == [["✓ Pemasukan", "Pengeluaran"], ["Ubah", "Batal"]]


def test_warnings_shown():
    text, buttons = render(draft(), ["satu", "dua"], [])
    assert text.endswith("Perlu dicek:\n- satu\n- dua") and "Simpan" in labels(buttons)[1]


def test_finished_card_has_no_buttons():
    assert render(draft(status="saved"), ["x"], [])[0].endswith("\n\nTersimpan")
    text, buttons = render(draft(status="cancelled"), [], [])
    assert text.endswith("\n\nDibatalkan") and buttons == []


def test_edit_menu_and_prompt():
    text, buttons = render_menu(draft())
    assert labels(buttons) == [["Waktu", "Keterangan"], ["Nilai", "Potongan"], ["Kembali"]]
    assert buttons[1][0][1] == "d:7:f:amount"
    text, buttons = render_prompt(draft(tx_type="out", editing="deduction"))
    assert "Ketik admin." in text and labels(buttons) == [["Kembali"]]


def test_card_asks_for_the_type():
    text, buttons = render(draft(tx_type=None), [], ["Pilih Pemasukan atau Pengeluaran"])
    assert text.startswith("Pemasukan atau pengeluaran?\n") and "Total" not in text
    assert labels(buttons) == [["Pemasukan", "Pengeluaran"], ["Ubah", "Batal"]]
    assert [data for _, data in buttons[0]] == ["d:7:type:in", "d:7:type:out"]
