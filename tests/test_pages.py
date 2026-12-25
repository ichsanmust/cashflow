import re
from pathlib import Path

import pytest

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


@pytest.mark.parametrize("name", ["summary.js", "transactions.js", "money.js", "settings.js"])
def test_scripts_never_use_inner_html(name):
    assert "innerHTML" not in (STATIC / name).read_text()


def test_settings_page_has_every_form(client):
    text = client.get("/settings").text
    for name in ("telegram-form", "ai-form", "owner-names", "import-form", "password-form"):
        assert f'id="{name}"' in text
