"""Aturan isian nominal di money.js, dijalankan dengan node; dilewati kalau node tidak terpasang."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

MONEY = Path(__file__).resolve().parents[1] / "cashflow" / "web" / "static" / "money.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node tidak terpasang")

# Kotak isian tiruan: menyunting seperti browser, lalu memanggil groupInput seperti transactions.js.
HARNESS = """
import { groupInput, parseAmount } from "./money.mjs";

function field(value = "") {
  const f = {
    value, selectionStart: value.length, selectionEnd: value.length,
    setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; },
  };
  const edit = (inputType, data, text, from, to, transfer) => {
    const before = f.value;
    f.value = before.slice(0, from) + text + before.slice(to);
    f.setSelectionRange(from + text.length, from + text.length);
    groupInput(f, { inputType, data, dataTransfer: transfer }, before);
  };
  f.type = (s) => { for (const c of s) edit("insertText", c, c, f.selectionStart, f.selectionEnd); return f; };
  f.put = (s, how = "insertFromPaste", via = "data") => {
    const transfer = via === "transfer" ? { getData: () => s } : null;
    edit(how, via === "data" ? s : null, s, f.selectionStart, f.selectionEnd, transfer);
    return f;
  };
  f.backspace = () => {
    const end = f.selectionEnd;
    const start = f.selectionStart === end ? end - 1 : f.selectionStart;
    edit("deleteContentBackward", null, "", start, end);
    return f;
  };
  f.all = () => { f.setSelectionRange(0, f.value.length); return f; };
  f.at = (n) => { f.setSelectionRange(n, n); return f; };
  f.result = () => [f.value, parseAmount(f.value)];
  return f;
}

const cases = {
"""


def _run(cases: dict[str, str], tmp_path) -> dict:
    shutil.copy(MONEY, tmp_path / "money.mjs")   # .mjs: node lama pun membacanya sebagai modul
    body = ",\n".join(f"{json.dumps(name)}: () => {expr}" for name, expr in cases.items())
    script = tmp_path / "run.mjs"
    script.write_text(HARNESS + body + "\n};\nconsole.log(JSON.stringify(Object.fromEntries("
                      "Object.entries(cases).map(([k, f]) => [k, f()]))));\n")
    done = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# (yang dilakukan, isi kotak sesudahnya, nominal yang dikirim; None = ditolak dengan pesan)
CASES = [
    # diketik satu per satu
    ('field().type("25000")', "25.000", 25000),
    ('field().type("25.000")', "25.000", 25000),
    ('field().type("1250000")', "1.250.000", 1250000),
    ('field().type("1.5")', "1.5", None),
    ('field().type("12.5")', "12.5", None),
    ('field().type("25.00")', "25.00", None),
    ('field().type("25,5")', "25,5", None),
    ('field().type("1.500")', "1.500", 1500),
    # tempel, seret, dan ganti otomatis
    ('field().put("25000")', "25.000", 25000),
    ('field().put("25.000")', "25.000", 25000),
    ('field().put("1.5")', "1.5", None),
    ('field().put("1.5").type("0")', "1.50", None),
    ('field("25.000").all().put("1.5")', "1.5", None),
    ('field().put("10.000,00")', "10.000,00", None),
    ('field().put("12.5", "insertFromDrop", "transfer")', "12.5", None),
    ('field().put("12.5", "insertReplacementText", "transfer")', "12.5", None),
    ('field().put("12.5", "insertFromDrop", "unknown").type("0")', "12.50", None),
    ('field("25.000").all().put("1.5", "historyUndo", "unknown")', "1.5", None),
    # hapus dan sunting di tengah
    ('field("25.000").backspace()', "2.500", 2500),
    ('field("1.250.000").backspace().backspace()', "12.500", 12500),
    ('field("25.000").at(1).type("9")', "295.000", 295000),
    ('field().type("1.5").backspace().backspace().type("500")', "1.500", 1500),
    ('field().type("25000").all().type("7")', "7", 7),
    # terlalu besar: tidak dipotong menjadi angka lain
    ('field().type("9999999999999")', "9.999.999.999.999", None),
    ('field().put("1000000000000000")', "1.000.000.000.000.000", None),
    ('field().type("9999999999999").backspace()', "999.999.999.999", 999999999999),
]


def test_amount_is_never_silently_changed(tmp_path):
    got = _run({expr: f"{expr}.result()" for expr, _, _ in CASES}, tmp_path)
    assert got == {expr: [value, amount] for expr, value, amount in CASES}


def test_caret_stays_behind_the_typed_digit(tmp_path):
    got = _run({"mid": 'field("25.000").at(1).type("9").selectionStart',
                "end": 'field().type("25000").selectionStart'}, tmp_path)
    assert got == {"mid": 2, "end": 6}
