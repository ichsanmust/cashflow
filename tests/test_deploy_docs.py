"""Dokumen dan file deploy: cashflow terisolasi, dua app lain di VPS tidak pernah diganggu."""
import re
import subprocess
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
    assert "max_size 11MB" in block and re.search(r"reverse_proxy 127\.0\.0\.1:(8003|\$\{PORT\})\n", block + "\n")


def bash_blocks(text: str) -> list[str]:
    return re.findall(r"^ *```bash\n(.*?)^ *```", text, re.M | re.S)


def section(path: str, heading: str) -> str:
    return re.search(rf"^## {re.escape(heading)}.*?(?=^## |\Z)", read(path), re.M | re.S)[0]


def test_readme_does_not_create_dev_user_with_the_real_one():
    for block in bash_blocks(read("README.md")):
        assert not ("set-password" in block and "seed_dev.py" in block)


@pytest.mark.parametrize("doc", VPS_DOCS)
def test_imported_dev_user_gets_a_new_password(doc):
    t = read(doc)
    assert "cashflow.cli set-password --username dev" in t
    assert "`--username admin` tidak menghapus user `dev`" in t


# apt-get dan sudo tiruan; blok simulasi dari dokumen dijalankan apa adanya
@pytest.mark.parametrize("output,stop", [
    ("Inst python3-venv (3.10.6 Ubuntu [amd64])", False),
    ("Inst libpython3.10 [3.10.12-1] (3.10.12-2 Ubuntu [amd64])", True),
    ("Remv mysql-client [8.0]", True),
])
def test_package_simulation_stops_on_upgrade(output, stop):
    blocks = [b for b in bash_blocks(read("docs/deploy-vps-existing.md")) if "apt-get install -s" in b]
    assert len(blocks) == 2   # paket biasa dan Python 3.12
    for block in blocks:
        assert not re.search(r"apt(-get)? install -y", block)   # simulasi dan pemasangan tidak satu blok
        out = subprocess.run(["bash", "-c", f"apt-get() {{ echo '{output}'; }}\n{block}"],
                             capture_output=True, text=True).stdout
        assert ("STOP" in out) is stop
    assert "add-apt-repository -y " in read("docs/deploy-vps-existing.md")


DEFAULT_CADDY = ":80 {\n\troot * /usr/share/caddy\n\tfile_server\n}\n"
OUR_CADDY = "# lama\ncash.198.51.100.7.sslip.io {\n    encode gzip\n    request_body {\n        max_size 11MB\n    }\n" \
            "    reverse_proxy 127.0.0.1:8003\n}\n"
OTHER = "btc.198.51.100.7.sslip.io {\n    reverse_proxy 127.0.0.1:8001\n}\n"


@pytest.mark.parametrize("current,written", [
    (None, True), (DEFAULT_CADDY, True), (OUR_CADDY, True),
    (OTHER, False), (OUR_CADDY + OTHER, False), (DEFAULT_CADDY + OTHER, False),
    ("contoh.com {\n    reverse_proxy 127.0.0.1:9000\n}\n", False),
])
def test_new_vps_never_overwrites_other_sites(tmp_path, current, written):
    block, = [b for b in bash_blocks(read("docs/deploy-vps.md")) if "Caddyfile.example" in b]
    caddyfile = tmp_path / "Caddyfile"
    if current is not None:
        caddyfile.write_text(current)
    example = tmp_path / "example"   # path repo mengandung spasi, path di VPS tidak
    example.write_text(read("deploy/Caddyfile.example"))
    block = block.replace("/etc/caddy/Caddyfile", str(caddyfile))
    block = block.replace("/opt/cashflow/deploy/Caddyfile.example", str(example))
    default = tmp_path / "default"
    default.write_text(DEFAULT_CADDY)
    stubs = f"""sudo() {{ "$@"; }}
caddy() {{ :; }}
systemctl() {{ :; }}
md5sum() {{ python3 -c 'import hashlib,sys; print(hashlib.md5(open(sys.argv[1],"rb").read()).hexdigest(), " x")' "$1"; }}
dpkg-query() {{ echo " {caddyfile} $(md5sum {default} | cut -d' ' -f1)"; }}
"""
    out = subprocess.run(["bash", "-c", stubs + block], capture_output=True, text=True).stdout
    if written:
        assert "cash.203.0.113.10.sslip.io {" in caddyfile.read_text() and "STOP" not in out
        assert [b.read_text() for b in tmp_path.glob("Caddyfile.bak-*")] == ([current] if current else [])
    else:
        assert caddyfile.read_text() == current and "STOP" in out


@pytest.mark.parametrize("doc,heading,command", [
    ("docs/deploy-vps-existing.md", "Tahap 7: Update dari Git", "git pull --ff-only"),
    ("docs/deploy-vps-existing.md", "Rollback", "systemctl disable --now cashflow"),
    ("docs/deploy-vps.md", "Tahap 8: Update dari Git", "git pull --ff-only"),
])
def test_other_apps_checked_before_commands(doc, heading, command):
    t = section(doc, heading)
    assert "cek kesehatan semua app" in t[:t.index(command)]


def test_existing_vps_follows_chosen_port():
    t = read("docs/deploy-vps-existing.md")
    for block in bash_blocks(t):
        if "/api/health" in block and "for s in" not in block and "<ALAMAT_BOT>" not in block:
            assert "127.0.0.1:8003" not in block and "APP_PORT" in block
    assert 'PORT="${PORT:-8003}"' in t and "APP_PORT=${PORT}" in t


@pytest.mark.parametrize("doc", VPS_DOCS)
def test_rerun_keeps_deploy_key_and_rollback_is_documented(doc):
    t = read(doc)
    assert "test -f /home/cashflow/.ssh/id_ed25519 ||" in t
    back = section(doc, "Kembali ke versi sebelumnya")
    for part in ("git switch --detach", "alembic downgrade", "git switch main"):
        assert part in back
    assert back.index("alembic downgrade") < back.index("git switch --detach")
    assert back.index("alembic current") < back.index("alembic downgrade")
    update = next(b for b in bash_blocks(t) if "git pull --ff-only" in b)
    # versi yang dicatat harus versi yang sedang jalan, jadi dicatat sebelum pindah branch
    assert update.index("cd /opt/cashflow") < update.index("rev-parse") < update.index("git switch main") < update.index("git pull")


def test_existing_vps_backup_is_tested_once():
    assert any("uji.sql.gz" in b for b in bash_blocks(read("docs/deploy-vps-existing.md")))


@pytest.mark.parametrize("doc", ["deploy-vps.md", "deploy-vps-existing.md"])
def test_update_and_rollback_stop_at_the_first_failure(doc):
    """Backup yang gagal tidak boleh diikuti git pull atau downgrade migrasi."""
    text = (ROOT / "docs" / doc).read_text()
    blocks = [b for b in re.findall(r"```bash\n(.*?)```", text, re.S)
              if re.search(r"git pull --ff-only|alembic downgrade <|switch --detach", b)]
    assert len(blocks) == 3 and all(b.startswith("(\nset -e") and b.endswith(")\n") for b in blocks)
