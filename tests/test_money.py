import pytest

from cashflow.money import MAX_AMOUNT, format_rp, parse_amount, total


@pytest.mark.parametrize("raw,want", [
    ("25000", 25000), ("25.000", 25000), ("25,000", 25000), ("1.250.000", 1250000),
    ("25rb", 25000), ("25 ribu", 25000), ("25k", 25000), ("1jt", 1000000),
    ("1,5jt", 1500000), ("1.5 juta", 1500000), ("Rp 10.000", 10000),
    ("Rp10.000,00", 10000), ("10,000.00", 10000), ("87500.00", 87500), ("0", 0),
    ("10000.0", 10000), (" RP. 25RB ", 25000), ("0,5jt", 500000), ("Rp 25.000,-", 25000), ("Rp25.000.-", 25000),
    ("IDR 25.000", 25000), ("25.000 rupiah", 25000), ("25rb rupiah", 25000), ("999.999.999.999", MAX_AMOUNT)])
def test_parse_amount(raw, want):
    assert parse_amount(raw) == want


@pytest.mark.parametrize("raw,want", [("1.234,49", 1234), ("1.234,50", 1235), ("2,5", 3)])
def test_parse_amount_rounds_half_up(raw, want):
    assert parse_amount(raw) == want


@pytest.mark.parametrize("raw", [
    "", "abc", "-5000", "1.250jt", "1.2.3", "10.0000", "1000000000000", "1.000,000.00", "1.000.00",
    "25rb5", "10.", ".5", "0.500", "9999999jt", "9" * 40, "9" * 40 + "rb", "9" * 26 + "jt", "25.000-", "Rp", "٢٥"])
def test_parse_amount_rejects(raw):   # 1.250jt ambigu: 1,25 juta atau 1.250 juta
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_total():
    assert total("in", 1_000_000, 30_000) == 970_000
    assert total("out", 10_000, 1_000) == 11_000
    assert total("out", 10_000, 0) == total("in", 10_000, 0) == 10_000
    with pytest.raises(ValueError):
        total("masuk", 1, 0)


def test_format_rp():
    assert format_rp(1_250_000) == "Rp 1.250.000"
    assert format_rp(-5_000) == "-Rp 5.000"
    assert format_rp(0) == "Rp 0"
