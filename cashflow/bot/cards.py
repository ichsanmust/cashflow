"""Teks (HTML Telegram) dan tombol kartu draf. Tidak menyentuh database atau Telegram.
Tulisan dari pemilik atau AI selalu lewat _esc."""
from __future__ import annotations

from html import escape

from cashflow.bot.text_input import EXAMPLES
from cashflow.models import Draft
from cashflow.money import format_rp, total
from cashflow.timeutil import fmt_card

TYPES = {"in": "Pemasukan", "out": "Pengeluaran"}
NO_CATEGORY = "belum dipilih"
PER_ROW = 3   # tombol kategori
NO_TYPE = "Pemasukan atau pengeluaran?"
ENDED = {"saved": "tersimpan", "cancelled": "dibatalkan"}
PROMPTS = {
    "time": "Ketik waktunya. Contoh: 25/12/2026 18:30, 25/12, atau 18:30",
    "description": "Ketik keterangannya.",
    "amount": "Ketik nilainya. Contoh: 25rb atau 25.000",
}
DEDUCTION_PROMPTS = {
    "in": "Ketik potongannya. Contoh: 30rb pajak, atau 0 untuk menghapus",
    "out": "Ketik biaya adminnya. Contoh: 1000, atau 0 untuk menghapus",
}


def _esc(text: str) -> str:
    return escape(text, quote=False)


def with_examples(text: str) -> str:
    """Teks biasa menjadi HTML; contoh ketikan di dalamnya bisa disalin dengan sekali ketuk."""
    out = _esc(text)
    for line in EXAMPLES.splitlines():
        out = out.replace(_esc(line), f"<code>{_esc(line)}</code>")
    return out


def _deduction_label(d: Draft) -> str:
    return "Potongan" if d.tx_type == "in" else "Admin"


def _row(label: str, value: str) -> str:
    return f"{label:<8} : {value}"


def _text(d: Draft, category: str | None) -> str:
    """Judul dan keterangan sebagai teks biasa supaya yang panjang tetap enak dibaca; angkanya di tabel."""
    if d.status in ENDED:
        title = f"{TYPES.get(d.tx_type, 'Transaksi')} {ENDED[d.status]}"
    else:
        title = TYPES.get(d.tx_type, NO_TYPE)
    rows = [_row("Waktu", fmt_card(d.occurred_ts)),
            _row("Nilai", "belum terbaca" if d.amount is None else format_rp(d.amount))]
    if category or d.status not in ENDED:   # kartu yang selesai sebelum ada kategori tidak menyebutnya
        rows.insert(1, _row("Kategori", category or NO_CATEGORY))
    if d.deduction:
        label, note = _deduction_label(d), d.deduction_note
        shown = note and note.lower() != label.lower()
        rows.append(_row(label, format_rp(d.deduction) + (f" ({note})" if shown else "")))
    if d.amount is not None and d.tx_type is not None:
        rows.append(_row("Total", format_rp(total(d.tx_type, d.amount, d.deduction))))
    # <pre>: huruf selebar sama, supaya titik dua lurus
    return f"<b>{title}</b>\n{_esc(d.description or 'Keterangan belum diisi')}\n<pre>{_esc(chr(10).join(rows))}</pre>"


def _notes(title: str, lines: list[str]) -> str:
    return f"\n\n<b>{title}</b>\n" + "\n".join(f"- {_esc(line)}" for line in lines) if lines else ""


def render(d: Draft, warnings: list[str], problems: list[str], categories: list[tuple[int, str]],
           category: str | None) -> tuple[str, list]:
    """`categories`: pilihan untuk tombol. `category`: nama kategori draf ini, None bila belum dipilih."""
    if d.status in ENDED:
        return _text(d, category), []
    save = [] if problems else [("Simpan", f"d:{d.id}:save")]
    picks = [("✓ " * (d.category_id == i) + name, f"d:{d.id}:cat:{i}") for i, name in categories]
    return (_text(d, category) + _notes("Belum bisa disimpan", problems) + _notes("Perlu dicek", warnings),
            [[("✓ " * (d.tx_type == t) + name, f"d:{d.id}:type:{t}") for t, name in TYPES.items()],
             *(picks[i:i + PER_ROW] for i in range(0, len(picks), PER_ROW)),
             save + [("Ubah", f"d:{d.id}:edit"), ("Batal", f"d:{d.id}:cancel")]])


def render_menu(d: Draft, category: str | None) -> tuple[str, list]:
    """Pilihan isian yang mau diubah."""
    def field(label: str, name: str):
        return label, f"d:{d.id}:f:{name}"
    return _text(d, category) + "\n\nPilih yang mau diubah.", [
        [field("Waktu", "time"), field("Keterangan", "description")],
        [field("Nilai", "amount"), field(_deduction_label(d), "deduction")],
        [("Kembali", f"d:{d.id}:back")]]


def render_prompt(d: Draft, category: str | None) -> tuple[str, list]:
    """Menunggu ketikan pemilik untuk isian `d.editing`."""
    prompt = PROMPTS.get(d.editing) or DEDUCTION_PROMPTS["in" if d.tx_type == "in" else "out"]
    return f"{_text(d, category)}\n\n{prompt}", [[("Kembali", f"d:{d.id}:back")]]
