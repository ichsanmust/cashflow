from cashflow.bot import cards
from cashflow.bot.cards import render_menu, render_prompt
from cashflow.models import Draft
from cashflow.timeutil import wib_ts
from datetime import datetime

NINE = wib_ts(datetime(2026, 12, 25, 9, 0))


def draft(**kw):
    return Draft(**{**dict(id=7, status="open", tx_type="in", occurred_ts=NINE, description="Gaji Desember",
                           amount=1_000_000, deduction=30_000, deduction_note="pajak", category_id=1), **kw})


CATEGORIES = [(1, "Living"), (2, "Playing"), (3, "Saving")]


def render(d, warnings, problems, categories=CATEGORIES, category="Living"):
    return cards.render(d, warnings, problems, categories, category)


def labels(buttons):
    return [[label for label, _ in row] for row in buttons]


def test_card_text():
    text, buttons = render(draft(), [], [])
    assert text == ("<b>Pemasukan</b>\nGaji Desember\n<pre>Waktu    : 25 Des 2026, 09:00\nKategori : Living\n"
                    "Nilai    : Rp 1.000.000\nPotongan : Rp 30.000 (pajak)\nTotal    : Rp 970.000</pre>")
    assert labels(buttons) == [["✓ Pemasukan", "Pengeluaran"], ["✓ Living", "Playing", "Saving"], ["Simpan", "Ubah", "Batal"]]
    assert [data for _, data in buttons[2]] == ["d:7:save", "d:7:edit", "d:7:cancel"]


def test_expense_card():
    text, _ = render(draft(tx_type="out", amount=10_000, deduction=1_000, deduction_note="admin"), [], [])
    assert text.endswith("Nilai    : Rp 10.000\nAdmin    : Rp 1.000\nTotal    : Rp 11.000</pre>")
    text, _ = render(draft(tx_type="out", amount=10_000, deduction=0, deduction_note=None), [], [])
    assert "Admin" not in text and text.endswith("Total    : Rp 10.000</pre>")


def test_no_save_button_when_incomplete():
    text, buttons = render(draft(amount=None, deduction=0), [], ["Nilai belum terbaca"])
    assert "Nilai    : belum terbaca" in text and "Total" not in text
    assert "<b>Belum bisa disimpan</b>\n- Nilai belum terbaca" in text
    assert labels(buttons) == [["✓ Pemasukan", "Pengeluaran"], ["✓ Living", "Playing", "Saving"], ["Ubah", "Batal"]]


def test_warnings_shown():
    text, buttons = render(draft(), ["satu", "dua"], [])
    assert text.endswith("<b>Perlu dicek</b>\n- satu\n- dua") and "Simpan" in labels(buttons)[2]


def test_finished_card_has_no_buttons():
    assert render(draft(status="saved"), ["x"], [])[0].startswith("<b>Pemasukan tersimpan</b>\nGaji Desember\n")
    text, buttons = render(draft(status="cancelled"), [], [])
    assert text.startswith("<b>Pemasukan dibatalkan</b>\n") and buttons == []


def test_edit_menu_and_prompt():
    text, buttons = render_menu(draft(), "Living")
    assert labels(buttons) == [["Waktu", "Keterangan"], ["Nilai", "Potongan"], ["Kembali"]]
    assert buttons[1][0][1] == "d:7:f:amount"
    text, buttons = render_prompt(draft(tx_type="out", editing="deduction"), "Living")
    assert "Ketik biaya adminnya. Contoh: 1000" in text and labels(buttons) == [["Kembali"]]


def test_card_asks_for_the_type():
    text, buttons = render(draft(tx_type=None), [], ["Pilih Pemasukan atau Pengeluaran"])
    assert text.startswith("<b>Pemasukan atau pengeluaran?</b>\n") and "Total" not in text
    assert labels(buttons) == [["Pemasukan", "Pengeluaran"], ["✓ Living", "Playing", "Saving"], ["Ubah", "Batal"]]
    assert [data for _, data in buttons[0]] == ["d:7:type:in", "d:7:type:out"]


def test_card_without_a_category():
    text, buttons = render(draft(category_id=None), [], ["Pilih kategori"], category=None)
    assert "Kategori : belum dipilih" in text and "- Pilih kategori" in text
    assert labels(buttons)[1:] == [["Living", "Playing", "Saving"], ["Ubah", "Batal"]]
    assert [data for _, data in buttons[1]] == ["d:7:cat:1", "d:7:cat:2", "d:7:cat:3"]


def test_buttons_are_three_per_row():
    _, buttons = render(draft(category_id=5), [], [], [(i, f"K{i}") for i in range(1, 6)], "K5")
    assert labels(buttons)[1:3] == [["K1", "K2", "K3"], ["K4", "✓ K5"]]


def test_finished_card_shows_its_category():
    assert "Kategori : Living" in render(draft(status="saved"), [], [], [])[0]
    assert "Kategori" not in render(draft(status="saved", category_id=None), [], [], [], None)[0]


def test_owner_text_is_escaped():
    text, _ = render(draft(description="Tom & <b>Jerry</b>", deduction_note="a<b"), ["x < y"], [])
    assert "\nTom &amp; &lt;b&gt;Jerry&lt;/b&gt;\n" in text and "(a&lt;b)" in text and "- x &lt; y" in text


def test_cancelled_before_choosing_the_type():
    assert render(draft(status="cancelled", tx_type=None), [], [])[0].startswith("<b>Transaksi dibatalkan</b>\n")


def test_deduction_prompt_follows_the_type():
    assert "Ketik potongannya. Contoh: 30rb pajak" in render_prompt(draft(editing="deduction"), "Living")[0]


def test_examples_can_be_copied():
    assert cards.with_examples("a < b\nkeluar 25rb makan siang") == "a &lt; b\n<code>keluar 25rb makan siang</code>"
