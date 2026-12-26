"""Teks dan tombol kartu draf. Tidak menyentuh database atau Telegram."""
from __future__ import annotations

from cashflow.models import Draft
from cashflow.money import format_rp, total
from cashflow.timeutil import fmt_card

TYPES = {"in": "Pemasukan", "out": "Pengeluaran"}
NO_CATEGORY = "belum dipilih"
PER_ROW = 3   # tombol kategori
NO_TYPE = "Pemasukan atau pengeluaran?"
ENDED = {"saved": "Tersimpan", "cancelled": "Dibatalkan"}
PROMPTS = {
    "time": "Ketik waktunya. Contoh: 25/12/2026 18:30, 25/12, atau 18:30",
    "description": "Ketik keterangannya.",
    "amount": "Ketik nilainya. Contoh: 25rb atau 25.000",
    "deduction": "Ketik {label}. Contoh: 30rb pajak, atau 0 untuk menghapus",
}


def _deduction_label(d: Draft) -> str:
    return "Potongan" if d.tx_type == "in" else "Admin"


def _row(label: str, value: str) -> str:
    return f"{label:<11}: {value}"


def _text(d: Draft, category: str | None) -> str:
    rows = [TYPES.get(d.tx_type, NO_TYPE), _row("Waktu", fmt_card(d.occurred_ts)), _row("Keterangan", d.description),
            _row("Nilai", "belum terbaca" if d.amount is None else format_rp(d.amount))]
    if category or d.status not in ENDED:   # kartu yang selesai sebelum ada kategori tidak menyebutnya
        rows.insert(2, _row("Kategori", category or NO_CATEGORY))
    if d.deduction:
        label, note = _deduction_label(d), d.deduction_note
        shown = note and note.lower() != label.lower()
        rows.append(_row(label, format_rp(d.deduction) + (f" ({note})" if shown else "")))
    if d.amount is not None and d.tx_type is not None:
        rows.append(_row("Total", format_rp(total(d.tx_type, d.amount, d.deduction))))
    return "\n".join(rows)


def _notes(title: str, lines: list[str]) -> str:
    return f"\n\n{title}:\n" + "\n".join(f"- {line}" for line in lines) if lines else ""


def render(d: Draft, warnings: list[str], problems: list[str], categories: list[tuple[int, str]],
           category: str | None) -> tuple[str, list]:
    """`categories`: pilihan untuk tombol. `category`: nama kategori draf ini, None bila belum dipilih."""
    if d.status in ENDED:
        return f"{_text(d, category)}\n\n{ENDED[d.status]}", []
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
    prompt = PROMPTS[d.editing].format(label=_deduction_label(d).lower())
    return f"{_text(d, category)}\n\n{prompt}", [[("Kembali", f"d:{d.id}:back")]]
