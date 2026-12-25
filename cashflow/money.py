"""Rupiah: membaca tulisan nominal, menampilkan, dan menghitung total. Tanpa float."""
import re
from decimal import ROUND_HALF_UP, Decimal

MAX_AMOUNT = 999_999_999_999
_UNIT = {"rb": 1_000, "ribu": 1_000, "k": 1_000, "jt": 1_000_000, "juta": 1_000_000}
_SPLIT = re.compile(r"(?:(?:rp\.?|idr)\s*)?([0-9][0-9.,]*?)(?:[.,]-)?\s*(rb|ribu|k|jt|juta)?(?:\s*rupiah)?", re.IGNORECASE)
_PLAIN = re.compile(r"[0-9]+(?:[.,][0-9]{1,2})?")
_GROUPED = (re.compile(r"([1-9][0-9]{0,2}(?:\.[0-9]{3})+)(?:,([0-9]{1,2}))?"),   # 1.250.000,50
            re.compile(r"([1-9][0-9]{0,2}(?:,[0-9]{3})+)(?:\.([0-9]{1,2}))?"))   # 1,250,000.50


def _number(text: str) -> Decimal | None:
    if _PLAIN.fullmatch(text):
        return Decimal(text.replace(",", "."))
    for pattern in _GROUPED:
        m = pattern.fullmatch(text)
        if m:
            return Decimal(re.sub(r"[.,]", "", m[1]) + "." + (m[2] or "0"))
    return None


def parse_amount(text: str) -> int:
    """'25.000', '25rb', '1,5jt', 'Rp 10.000,00' -> rupiah bulat. Yang ambigu (1.250jt) ditolak."""
    m = _SPLIT.fullmatch(text.strip())
    value = None
    if m and m[2]:
        if _PLAIN.fullmatch(m[1]):
            value = Decimal(m[1].replace(",", ".")) * _UNIT[m[2].lower()]
    elif m:
        value = _number(m[1])
    if value is None:
        raise ValueError("Nilai tidak dikenali. Contoh: 25000, 25.000, 25rb, 1,5jt")
    # batas diperiksa juga sebelum dibulatkan: quantize gagal pada angka yang sangat panjang
    if value > MAX_AMOUNT + 1 or (result := int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))) > MAX_AMOUNT:
        raise ValueError(f"Nilai maksimal {format_rp(MAX_AMOUNT)}")
    return result


def format_rp(n: int) -> str:
    return f"{'-' if n < 0 else ''}Rp {abs(n):,}".replace(",", ".")


def total(tx_type: str, amount: int, deduction: int) -> int:
    """Pemasukan dikurangi potongan; pengeluaran ditambah admin."""
    if tx_type == "in":
        return amount - deduction
    if tx_type == "out":
        return amount + deduction
    raise ValueError(f"tipe tidak dikenal: {tx_type!r}")
