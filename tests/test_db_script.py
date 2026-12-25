import gzip
import importlib.util
import subprocess
from datetime import datetime
from pathlib import Path

import pytest
import sqlalchemy as sa

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("db_script", ROOT / "scripts" / "db.py")
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)

NOW = datetime(2026, 12, 22, 9, 5, tzinfo=db.WIB)


@pytest.fixture
def engine(tmp_path):
    e = sa.create_engine(f"sqlite:///{tmp_path / 'u.db'}")
    with e.begin() as c:
        c.execute(sa.text("CREATE TABLE t (v INTEGER)"))
    yield e
    e.dispose()


def run_sql(conn, sql):
    conn.execute(sa.text(sql))


def values(engine):
    with engine.connect() as c:
        return list(c.scalars(sa.text("SELECT v FROM t")))


def test_new_file_name_has_minute_and_revision_sql(tmp_path):
    f = db.new_file("tambah_tabel", "0001", tmp_path, NOW)
    assert f.name == "2026-12-22_0905_tambah_tabel.sql"
    text = f.read_text()
    assert "-- revision: 0001" in text and "CREATE TABLE users" in text
    assert "INSERT INTO alembic_version (version_num) VALUES ('0001')" in text
    with pytest.raises(FileExistsError):
        db.new_file("tambah_tabel", None, tmp_path, NOW)
    with pytest.raises(SystemExit):
        db.new_file("../Jahat", None, tmp_path, NOW)


def test_apply_runs_each_data_file_once_in_order(tmp_path, engine):
    (tmp_path / "2026-12-22_1000_b.sql").write_text("INSERT INTO t VALUES (2)")
    (tmp_path / "2026-12-22_0900_a.sql").write_text("INSERT INTO t VALUES (1)")
    assert db.apply(engine, "", tmp_path, run_sql, out=lambda *_: None) == 2
    assert db.apply(engine, "", tmp_path, run_sql, out=lambda *_: None) == 0
    assert values(engine) == [1, 2]


def test_failed_file_is_not_recorded_and_stops(tmp_path, engine):
    (tmp_path / "2026-12-22_0900_a.sql").write_text("INSERT INTO tidak_ada VALUES (1)")
    (tmp_path / "2026-12-22_1000_b.sql").write_text("INSERT INTO t VALUES (2)")
    with pytest.raises(sa.exc.OperationalError):
        db.apply(engine, "", tmp_path, run_sql, out=lambda *_: None)
    assert db.applied(engine) == set() and values(engine) == []


@pytest.mark.parametrize("sql", ["ALTER TABLE t ADD x INT", "UPDATE t SET v=1; drop table t", "COMMIT;"])
def test_structure_change_in_data_file_is_refused_before_anything_runs(tmp_path, engine, sql):
    (tmp_path / "2026-12-22_0900_a.sql").write_text("INSERT INTO t VALUES (1)")
    (tmp_path / "2026-12-22_1000_b.sql").write_text(sql)
    with pytest.raises(SystemExit):
        db.apply(engine, "", tmp_path, run_sql, out=lambda *_: None)
    assert values(engine) == []


def test_repo_update_files_are_well_named():
    db.update_files()


def test_full_dump_is_ignored_by_git_and_schema_is_not():
    def ignored(p):
        return subprocess.run(["git", "check-ignore", "-q", "--no-index", p], cwd=ROOT).returncode == 0
    assert ignored("database/init/2026-12-22_0905_full.sql.gz")
    assert ignored("database/init/2026-12-22_0905_full.sql")
    assert not ignored("database/init/2026-12-22_0905_schema.sql")
    assert not ignored("database/update/2026-12-22_0905_x.sql")


@pytest.mark.parametrize("path", ["data/secret.key", "data.csv", "data.xlsx", "data.xls", "slip.pdf", "struk.jpg", "struk.jpeg",
                                  "struk.png", "struk.heic", "struk.webp", ".env"])
def test_private_files_are_ignored_by_git(path):
    assert subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT).returncode == 0


def test_committed_schema_has_only_the_alembic_version_row():
    for f in (ROOT / "database" / "init").glob("*_schema.sql"):
        rows = [ln for ln in f.read_text().splitlines() if ln.startswith("INSERT INTO")]
        assert len(rows) == 1 and rows[0].startswith("INSERT INTO `alembic_version`")


def test_seed_dev_refuses_a_server(monkeypatch):
    s = importlib.util.spec_from_file_location("seed_dev", ROOT / "scripts" / "seed_dev.py")
    seed = importlib.util.module_from_spec(s)
    s.loader.exec_module(seed)
    monkeypatch.setattr(seed, "get_env", lambda: type("E", (), {"cookie_secure": True, "database_url": "x"}))
    with pytest.raises(SystemExit, match="COOKIE_SECURE"):
        seed.main()


def test_full_backup_keeps_id_counters_and_schema_file_does_not(tmp_path, monkeypatch):
    """Tanpa penghitung id, draf baru setelah restore memakai id lama yang masih tercatat di transactions.draft_id."""
    def dump(url, *args):
        return b"CREATE TABLE `drafts` (...) ENGINE=InnoDB AUTO_INCREMENT=11 DEFAULT;\n" if "--no-data" in args else b"INSERT;\n"
    monkeypatch.setattr(db, "_dump", dump)
    schema, full = db.backup("mysql+pymysql://u:p@h/d", tmp_path / "b")
    assert b"AUTO_INCREMENT" not in schema.read_bytes()
    assert b"AUTO_INCREMENT=11" in gzip.decompress(full.read_bytes())


def dump(tmp_path, revision="0001", tables=("transactions", "drafts", "users", "alembic_version")):
    f = tmp_path / "x_full.sql.gz"
    sql = "".join(f"CREATE TABLE `{t}` (\n);\n" for t in tables) + f"INSERT INTO `alembic_version` VALUES ('{revision}');\n"
    f.write_bytes(gzip.compress(sql.encode()))
    return f


def test_restore_accepts_only_full_dumps_of_this_app(tmp_path):
    assert db.read_dump(dump(tmp_path))[1:] == ({"transactions", "drafts", "users", "alembic_version"}, "0001")
    with pytest.raises(SystemExit, match="bukan backup penuh"):
        db.read_dump(dump(tmp_path, tables=("trades", "users", "alembic_version")))
    cut = dump(tmp_path)
    cut.write_bytes(cut.read_bytes()[:-12])
    with pytest.raises(SystemExit, match="tidak bisa dibaca"):
        db.read_dump(cut)


def test_restore_checks_before_dropping():
    db.check_restore({"ai_usage", "db_updates"}, {"users"}, "0001")
    with pytest.raises(SystemExit, match="app lain"):
        db.check_restore({"users", "trades"}, {"users"}, "0001")
    with pytest.raises(SystemExit, match="lebih baru"):
        db.check_restore(set(), {"users"}, "9999")


def test_restore_without_yes_changes_nothing(tmp_path):
    url = f"sqlite:///{tmp_path / 'r.db'}"
    e = sa.create_engine(url)
    with e.begin() as c:
        c.execute(sa.text("CREATE TABLE users (v INTEGER)"))
    said = []
    assert db.restore(url, dump(tmp_path), out=said.append) is False
    assert sa.inspect(e).get_table_names() == ["users"] and "--yes" in said[-1]


def test_restore_needs_the_app_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_app_running", lambda *a: True)
    monkeypatch.setattr(db, "restore", lambda *a: pytest.fail("tidak boleh jalan"))
    with pytest.raises(SystemExit, match="masih jalan"):
        db.main(["restore", str(dump(tmp_path)), "--yes"])


def test_two_backups_in_one_minute(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_dump", lambda *a: b"x")
    monkeypatch.setattr(db, "stamp", lambda: "2026-12-25_1607")
    first, second = (db.backup("mysql+pymysql://u:p@h/x", tmp_path, True)[0] for _ in range(2))
    assert first.name == "2026-12-25_1607_full.sql.gz" and second.exists() and second != first
