"""Dokumen dan file deploy: cashflow terisolasi, dua app lain di VPS tidak pernah diganggu."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["README.md", "docs/deploy-local.md", "docs/deploy-vps.md", "docs/deploy-vps-existing.md",
        "docs/prompt-agent-vps.md", "database/README.md"]
VPS_DOCS = ["docs/deploy-vps.md", "docs/deploy-vps-existing.md"]
# Disalin dari bagian "Peta aplikasi di VPS" yang sama di ketiga repo.
PETA = """## Peta aplikasi di VPS: saling melindungi

Tiga aplikasi berbagi satu VPS. Bagian ini sama di ketiga repo.

| App | Port | Folder | User Linux | Service | Database |
|---|---|---|---|---|---|
| BTC AI Bot | 8001 | `/opt/btc-ai-bot` | `btcbot` | `btc-ai-bot` | `btc_ai_bot` |
| BTC Crypto Trade and Investment | 8002 | `/opt/btc-trade-investment` | `btcti` | `btc-trade-investment` | `btc_trade_investment` |
| Cashflow | 8003 | `/opt/cashflow` | `cashflow` | `cashflow` | `cashflow` |
"""
PETA_LINES = [
    "1. Kerjakan hanya milik app itu. Folder, user, service, database, `.env`, kunci enkripsi, blok Caddy, baris cron, "
    "dan backup dua app lain tidak diubah dan tidak dibaca.",
    "2. Restart hanya service app itu. MySQL dan Caddy dipakai bersama: jangan di-restart; Caddy cukup `reload` "
    "setelah `validate` berhasil.",
    "3. Jangan mengembalikan backup Caddyfile lama bila sesudahnya ada blok app lain yang ditambahkan, karena blok itu "
    "ikut hilang. Hapus atau perbaiki blok app ini saja.",
    "4. Jalankan **cek kesehatan semua app** di bawah sebelum dan sesudah pekerjaan, lalu bandingkan.",
    "for s in btc-ai-bot btc-trade-investment cashflow; do",
    '  echo "$s: $(systemctl is-active "$s"), port ${port:--}, health $code"',
    "- `tidak terpasang` itu wajar, bukan masalah.",
    "- **STOP sesudahnya** bila app lain yang tadinya sehat berubah. Laporkan ke pemilik dan jangan melanjutkan.",
]
FORBIDDEN = re.compile(
    r"(systemctl\s+(--now\s+)?(restart|try-restart|stop|disable|kill|mask)\b[^\n]*"
    r"\b(caddy|mysql|btc-ai-bot|btc-trade-investment))"
    r"|(service\s+(caddy|mysql|btc-ai-bot|btc-trade-investment)\s+(restart|stop))")


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_service_is_isolated():
    t = read("deploy/cashflow.service")
    for line in ("User=cashflow", "WorkingDirectory=/opt/cashflow", "ReadWritePaths=-/opt/cashflow/data",
                 "ProtectSystem=strict", "MemoryMax=512M"):
        assert line in t


@pytest.mark.parametrize("doc", ["docs/deploy-vps-existing.md", "docs/prompt-agent-vps.md"])
def test_docs_name_all_apps(doc):
    t = read(doc)
    for name in ("btc-ai-bot", "btc-trade-investment", "cashflow", "8001", "8002", "8003"):
        assert name in t


def test_app_map_is_word_for_word():
    t = read("docs/deploy-vps-existing.md")
    assert PETA in t
    lines = t.splitlines()
    for line in PETA_LINES:
        assert line in lines


@pytest.mark.parametrize("doc", [*DOCS, "deploy/Caddyfile.example"])
def test_nothing_restarts_shared_or_other_services(doc):
    assert not FORBIDDEN.search(read(doc))


@pytest.mark.parametrize("doc", DOCS)
def test_mentioned_files_exist(doc):
    t = read(doc).replace("/opt/cashflow/", "")
    paths = re.findall(r"(?<![\w/.-])(?:\.\./)*((?:scripts|deploy|docs)/[\w./-]*|database/[\w./-]*\.md)", t)
    links = [(ROOT / doc).parent / m for m in re.findall(r"\]\((?!https?:|#)([^)#]+)", t)]
    missing = [p for p in paths if not (ROOT / p.rstrip(".")).exists()] + [str(p) for p in links if not p.exists()]
    assert not missing


@pytest.mark.parametrize("doc", VPS_DOCS)
def test_vps_install(doc):
    t = read(doc)
    # ProtectSystem=strict: tanpa folder data sebelum service start, kunci enkripsi tidak bisa dibuat
    assert t.index("install -d -m 700 /opt/cashflow/data") < t.index("systemctl enable --now cashflow")
    assert "GRANT ALL PRIVILEGES ON cashflow.* TO 'cashflow_user'@'127.0.0.1';" in t
    assert len(re.findall(r"^GRANT ", t, re.M)) == 1
    assert "data/secret.key" in t and "0 4 * * *" in t


@pytest.mark.parametrize("path", ["deploy/Caddyfile.example", "docs/deploy-vps-existing.md"])
def test_caddy_block(path):
    block = read(path).split(".sslip.io {\n")[-1].split("\n}")[0]
    assert "max_size 5MB" in block and "reverse_proxy 127.0.0.1:8003" in block
