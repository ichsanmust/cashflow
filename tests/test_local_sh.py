"""scripts/local.sh db dengan mysql tiruan: tidak boleh menyentuh database atau user milik app lain."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("found,code", [("", 0), ("database", 1), ("user", 1), ("gagal", 1)])
def test_db_stops_when_the_name_belongs_to_another_app(tmp_path, found, code):
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "local.sh", tmp_path / "scripts")
    (tmp_path / ".env").write_text("DATABASE_URL=mysql+pymysql://u:p@127.0.0.1:3306/d\n")
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    for name, body in (("mysql", f'''sql="$(cat)"
echo "$MYSQL_PWD|$*" >> "{tmp_path}/args"
case "$sql" in *information_schema*) [ "{found}" = gagal ] && exit 1; echo "{found}" ;; *) echo "$sql" >> "{tmp_path}/changes" ;; esac'''),
                       (".venv/bin/python", "exit 0")):
        f = tmp_path / name
        f.write_text(f"#!/bin/bash\n{body}\n")
        f.chmod(0o755)
    r = subprocess.run(["bash", str(tmp_path / "scripts" / "local.sh"), "db"], input="rahasia\n", text=True,
                       capture_output=True, env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "MYSQL": str(tmp_path / "mysql")})
    assert r.returncode == code, r.stdout + r.stderr
    assert (tmp_path / "changes").exists() == (code == 0) and ("STOP" in r.stdout) == (code == 1)
    assert "rahasia" not in r.stdout + r.stderr
    assert all("rahasia" not in line.split("|")[1] for line in (tmp_path / "args").read_text().splitlines())
