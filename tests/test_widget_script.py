"""Skrip widget Scriptable, dijalankan di node dengan Scriptable tiruan; dilewati kalau node tidak terpasang."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import NOW   # 25 Des 2026 13:00 WIB

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "cashflow" / "web" / "static" / "widget-scriptable.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node tidak terpasang")

FILE, KEY = "/d/cashflow-widget.json", "cashflow-widget-token"
DATA = {"month": "2026-12", "day": 26, "in": 12_500_000, "out": 7_340_000, "net": 5_160_000, "prev_out": 8_120_000,
        "latest": [{"type": "out", "description": "Makan siang", "total": 45_000},
                   {"type": "out", "description": "Bensin", "total": 150_000},
                   {"type": "in", "description": "Transfer", "total": 500_000}]}


def run(*, data=None, saved=None, token="abc", **opts):
    given = {"now": NOW * 1000, "status": 200, "data": {**DATA, **(data or {})},
             "keychain": {KEY: token} if token else {}, "files": {FILE: json.dumps(saved)} if saved else {}, **opts}
    done = subprocess.run([NODE, str(HERE / "scriptable_stub.js"), str(SCRIPT), json.dumps(given)],
                          capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "Asia/Jakarta"})
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["completed"]
    out["saved"] = json.loads(out["files"].get(FILE, "{}"))
    return out


def nodes(node, kind):
    found = [node] if node["kind"] == kind else []
    return found + [n for child in node.get("items", []) for n in nodes(child, kind)]


def texts(out):
    return [t["text"] for t in nodes(out["widget"], "text")]


def test_shows_the_numbers_when_the_eye_is_open():
    out = run(saved={"tampil": True})
    assert texts(out) == ["Sisa Desember", "5.160.000", "Masuk", "12,50 jt", "Keluar", "7,34 jt", "Terakhir",
                          "Makan siang", "45.000", "Bensin", "150.000", "Transfer", "+500.000",
                          "Keluar 10% lebih sedikit dari 1–26 Nov", "13.00"]
    assert out["requests"] == [{"url": "https://app.test/api/widget",
                                "headers": {"Authorization": "Bearer abc", "Accept": "application/json"}}]
    assert out["widget"]["url"] == "https://app.test/"
    assert nodes(out["widget"], "image")[0]["image"] == "eye"


def test_hidden_from_the_start_without_leaking_amount_sign_or_colour():
    plus, minus = run(), run(data={"net": -5, "latest": [{**t, "type": "out"} for t in DATA["latest"]]})
    assert texts(plus) == ["Sisa Desember", "••••••", "Masuk", "••••", "Keluar", "••••", "Terakhir", "Makan siang", "••••",
                           "Bensin", "••••", "Transfer", "••••", "Keluar 10% lebih sedikit dari 1–26 Nov", "13.00"]
    assert plus["widget"] == minus["widget"]
    assert nodes(plus["widget"], "image")[0]["image"] == "eye.slash"


@pytest.mark.parametrize("content", ["", "null", "{rusak"])
def test_broken_saved_file_starts_over(content):
    out = run(files={FILE: content})
    assert "••••••" in texts(out) and out["saved"]["data"] == DATA


def test_negative_balance_is_red():
    out = run(data={"net": -1_500_000}, saved={"tampil": True})
    (t,) = [t for t in nodes(out["widget"], "text") if t["text"] == "-1.500.000"]
    assert t["textColor"] == "#ff8278"


@pytest.mark.parametrize("saved, after", [(None, True), ({"tampil": True}, False)])
def test_eye_switches_and_shows_the_widget_in_the_app(saved, after):
    eye = [s for s in nodes(run()["widget"], "stack") if s.get("url")]
    assert [s["url"] for s in eye] == ["scriptable:///run/Cashflow?aksi=mata"]
    out = run(saved=saved, inWidget=False, query={"aksi": "mata"})
    assert out["saved"]["tampil"] is after and out["presented"]
    assert ("5.160.000" in texts(out)) is after


@pytest.mark.parametrize("data, text", [
    ({"out": 9_000_000}, "Keluar 11% lebih banyak dari 1–26 Nov"),
    ({"out": 8_120_001}, "Keluar hampir sama dengan 1–26 Nov"),
    ({"prev_out": 0}, "Tidak ada pengeluaran pada 1–26 Nov"),
    ({"day": 31}, "Keluar 10% lebih sedikit dari 1–30 Nov"),
    ({"month": "2027-03", "day": 30}, "Keluar 10% lebih sedikit dari 1–28 Feb"),
    ({"month": "2027-01", "day": 1}, "Keluar 10% lebih sedikit dari 1 Des"),
])
def test_comparison(data, text):
    assert text in texts(run(data=data))


@pytest.mark.parametrize("amount, text", [(0, "0"), (999_999, "999.999"), (1_000_000, "1,00 jt"), (99_999_999, "100 jt"),
                                          (999_999_999, "1,00 M"), (125_400_000, "125 jt"), (999_999_999_999, "1,00 T")])
def test_short_amounts(amount, text):
    assert texts(run(data={"in": amount}, saved={"tampil": True}))[3] == text


def test_long_name_is_cut_and_the_amount_stays_whole():
    latest = [{"type": "out", "description": "Belanja bulanan di supermarket", "total": 1_250_000}]
    got = texts(run(data={"latest": latest}, saved={"tampil": True}))
    assert got[7:9] == ["Belanja bula…", "1.250.000"]


def test_no_transactions_yet():
    assert "Belum ada transaksi" in texts(run(data={"latest": []}))


@pytest.mark.parametrize("status", [0, 502, 503])
def test_server_unreachable_keeps_the_old_numbers_with_their_time(status):
    old = {"tampil": True, "data": DATA, "jam": (NOW - 86400) * 1000}
    out = run(status=status, saved=old, data={"net": 1})
    assert "5.160.000" in texts(out) and texts(out)[-1] == "24 Des 13.00" and out["saved"] == old
    assert "Cashflow belum bisa dihubungi. Dicoba lagi nanti." in texts(run(status=status))


def test_rejected_token_erases_the_old_numbers():
    out = run(status=401, saved={"tampil": True, "data": DATA, "jam": 1})
    assert "Token tidak berlaku lagi. Ketuk untuk memasukkan token baru." in texts(out)
    assert out["saved"] == {"tampil": True}
    assert out["widget"]["url"] == "scriptable:///run/Cashflow?aksi=token"


def test_first_run_asks_for_the_token_until_it_works():
    assert run(token=None)["prompts"] == 0   # widget tidak bisa bertanya
    out = run(token=None, inWidget=False, goodToken="benar", typed=["salah", " benar "])
    assert out["prompts"] == 2 and out["keychain"] == {KEY: "benar"} and "••••••" in texts(out)
    cancelled = run(token=None, inWidget=False)
    assert cancelled["keychain"] == {} and "Ketuk untuk memasukkan token widget." in texts(cancelled)
