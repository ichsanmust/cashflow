import re
from pathlib import Path

import pytest

from cashflow import importer
from cashflow.web import import_api

STATIC = Path(__file__).resolve().parents[1] / "cashflow" / "web" / "static"


@pytest.mark.parametrize("url, script", [("/", "summary.js"), ("/transactions", "transactions.js"),
                                         ("/transactions?month=2026-12", "transactions.js"),
                                         ("/settings", "settings.js")])
def test_pages_load_without_inline_script(client, url, script):
    r = client.get(url)
    assert r.status_code == 200
    assert f'src="/static/{script}"' in r.text
    for tag in re.findall(r"<script\b[^>]*>", r.text):
        assert "src=" in tag
    assert not re.search(r"\son[a-z]+\s*=", r.text)   # tanpa handler inline
    assert client.get(f"/static/{script}").status_code == 200


@pytest.mark.parametrize("url", ["/", "/transactions", "/settings"])
def test_pages_need_login(anon_client, url):
    r = anon_client.get(url)
    assert r.status_code == 303 and r.headers["location"] == "/login"


@pytest.mark.parametrize("name", ["summary.js", "transactions.js", "money.js", "settings.js", "info.js", "privacy.js", "charts.js",
                                  "sheets.js", "categories.js", "widget.js"])
def test_scripts_never_use_inner_html(name):
    assert "innerHTML" not in (STATIC / name).read_text()


def test_settings_page_has_every_form(client):
    text = client.get("/settings").text
    for name in ("settings-form", "ai-manage", "telegram-group", "test-telegram", "ai-active", "import-form", "password-form"):
        assert f'id="{name}"' in text


def test_settings_page_has_the_sheets_backup_after_import(client):
    text = client.get("/settings").text
    main = text[text.index('<div class="stack main-col">'):text.index('<div class="stack side-col">')]
    assert main.index('id="import-box"') < main.index('<details class="section" id="sheets-box">') < main.index('id="sheets-form"')
    assert client.get("/static/sheets.js").status_code == 200
    assert 'from "/static/sheets.js"' in (STATIC / "settings.js").read_text()


def test_settings_side_column_rules_cannot_match_the_main_column():
    """Warna aksen dan tombol selebar kartu milik kolom samping; di kolom utama teks tombol biru jadi tak terbaca."""
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "app.css").read_text(), flags=re.S)
    selectors = [s.strip() for block in re.findall(r"([^{}]+)\{", css) for s in block.split(",")]
    side_only = [s for s in selectors if s.startswith(".settings") and ("nth-child" in s or ".stack >" in s
                                                                        or ("col" in s and ".actions" in s))]
    assert side_only and all(".side-col" in s for s in side_only if ".main-col" not in s)
    assert not [s for s in selectors if ".main-col" in s and "nth-child" in s]
    assert ".settings .stack .actions" not in selectors and ".settings .stack .actions .btn" not in selectors
    html = (STATIC / "settings.html").read_text()
    columns = re.findall(r'<div class="(stack[^"]*)">', html)
    assert columns == ["stack main-col", "stack side-col"]


def test_settings_page_checks_the_same_size_limit_as_the_server():
    js = (STATIC / "settings.js").read_text()
    found = re.search(r"const MAX_IMPORT = ([\d *]+);", js)
    assert found and eval(found[1]) == import_api.MAX_BODY


@pytest.mark.parametrize("url, boxes", [("/", ("now", "totals", "chart", "years-chart", "months")), ("/transactions", ("list",)),
                                        ("/settings", ("ai-list", "ai-active"))])
def test_tables_and_charts_start_with_a_loader(client, url, boxes):
    text = client.get(url).text
    for name in boxes:
        assert re.search(rf'id="{name}"[^>]*><div class="table-loading"><span class="spinner"', text), name
    assert re.search(r"^\.spinner \{[^}]*animation: spin", (STATIC / "app.css").read_text(), flags=re.M)


def test_transactions_can_be_filtered_by_type(client):
    text = client.get("/transactions?month=2026-12&type=in").text
    assert re.findall(r'data-type="(\w*)">(\w+)<', text) == [("", "Semua"), ("in", "Pemasukan"), ("out", "Pengeluaran")]


@pytest.mark.parametrize("name", ["summary.js", "charts.js", "transactions.js", "settings.js"])
def test_shown_amounts_can_be_hidden(name):
    """Angka uang di halaman lewat privacy.js. formatRp langsung hanya untuk isian form dan batas nominal."""
    lines = [line for line in (STATIC / name).read_text().splitlines() if re.search(r"\b(formatRp|shortRp)\(", line)]
    allowed = ("printed", "formatRp(count)", "MAX_AMOUNT")
    assert [line for line in lines if not any(a in line for a in allowed)] == []


def test_transactions_have_a_search_box_and_pages(client):
    text = client.get("/transactions").text
    for name in ("search", "found", "pager", "page-prev", "page-next"):
        assert f'id="{name}"' in text
    assert 'maxlength="100"' in text   # sama dengan batas server


def test_charts_start_folded(client):
    text = client.get("/").text
    for name in ("chart-sec", "years-sec", "months-sec", "cat-sec"):
        tag = text[text.index(f'<details class="section" id="{name}"'):]
        assert " open" not in tag[:tag.index(">")]


def test_home_screen_icon(anon_client):
    assert 'rel="apple-touch-icon" href="/static/apple-touch-icon.png"' in anon_client.get("/login").text
    r = anon_client.get("/static/apple-touch-icon.png")   # iPhone mengambilnya tanpa login
    assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_settings_page_manages_categories_above_import(client):
    text = client.get("/settings").text
    assert text.index('<details class="section" id="categories-box">') < text.index('id="import-box"')
    for name in ("cat-list", "category-form", "cat-name", "cat-add", "import-template"):
        assert f'id="{name}"' in text
    assert client.get("/static/categories.js").status_code == 200
    assert 'from "/static/categories.js"' in (STATIC / "settings.js").read_text()


def test_import_form_offers_every_column_the_server_knows():
    js = (STATIC / "settings.js").read_text()
    fields = js[js.index("const IMPORT_FIELDS"):js.index("const ORDERS")]
    assert re.findall(r'\["(\w+)",', fields) == list(importer.FIELDS)


def test_categories_show_in_the_form_list_filter_and_summary(client):
    listing = client.get("/transactions?month=2026-12&category=none").text
    assert 'id="cat-filter"' in listing
    summary = client.get("/").text
    assert summary.index('id="months-sec"') < summary.index('id="cat-sec"')
    for name in ("cat-type", "cat-totals", "cat-months"):
        assert f'id="{name}"' in summary
    js = (STATIC / "transactions.js").read_text()
    assert '"/api/categories"' in js and "category_id: category" in js and "&category=" in js
    assert "&category=" in (STATIC / "summary.js").read_text()   # nama parameter yang sama dengan halaman Transaksi


def test_settings_page_has_the_widget_card_after_sheets(client):
    text = client.get("/settings").text
    assert text.index('id="sheets-box"') < text.index('id="widget-box"') < text.index('<div class="stack side-col">')
    assert 'from "/static/widget.js"' in (STATIC / "settings.js").read_text()


def test_widget_script_has_one_address_to_fill_in_and_no_secret(anon_client):
    text = anon_client.get("/static/widget-scriptable.js").text
    assert text.count("__ALAMAT__") == 1 and "http" not in text.lower().replace("http ${kode}", "")
