import json
from dataclasses import asdict

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from cashflow.models import BotState, Setting
from cashflow.settings_store import set_state
from cashflow.sheets.config import Config, YearState, link_url, load, load_state, save, save_state

EMAIL = "backup@proyek-uji.iam.gserviceaccount.com"
ID_A = "1AbC_def-" + "a" * 35
ID_B = "1ZyX_wvu-" + "b" * 35


def _pem(key) -> str:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()


PEM = _pem(rsa.generate_private_key(public_exponent=65537, key_size=2048))


def key_file(**changes) -> str:
    data = {"type": "service_account", "client_email": EMAIL, "private_key": PEM,
            "token_uri": "https://jahat.example/token", "project_id": "proyek-uji", **changes}
    return json.dumps({k: v for k, v in data.items() if v is not None})


def url(sheet_id: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"


def stored(s) -> str:
    return " ".join(f"{r.key}={r.value}" for r in s.query(Setting))


def test_defaults(session):
    assert load(session) == Config() and load(session).auto is True
    assert load_state(session, 2026) == YearState()


def test_roundtrip(session):
    cfg = save(session, {"key": key_file(), "auto": False, "links": {"2026": url(ID_A)}})
    assert cfg == load(session)
    assert cfg == Config(email=EMAIL, private_key=PEM, auto=False, links={2026: ID_A})


def test_key_is_encrypted_and_only_two_fields_are_kept(session, secret_key_file):
    save(session, {"key": key_file()})
    text = stored(session)
    assert EMAIL not in text and "PRIVATE KEY" not in text and PEM.splitlines()[1] not in text
    from cashflow import secret_box
    kept = json.loads(secret_box.decrypt(json.loads(session.get(Setting, "sheets_key").value)))
    assert kept == {"client_email": EMAIL, "private_key": PEM}


def test_private_key_is_not_in_repr(session):
    assert "PRIVATE KEY" not in repr(save(session, {"key": key_file()}))


def test_empty_key_removes_it(session):
    save(session, {"key": key_file()})
    cfg = save(session, {"key": ""})
    assert cfg.email == cfg.private_key == "" and not cfg.key_unreadable


def test_lost_secret_key_is_not_an_error(session, secret_key_file):
    save(session, {"key": key_file()})
    secret_key_file.unlink()
    cfg = load(session)
    assert cfg.key_unreadable and cfg.email == cfg.private_key == ""
    assert save(session, {"key": key_file()}).email == EMAIL


def test_broken_secret_key_file_rejects_new_key(session, secret_key_file):
    secret_key_file.write_bytes(b"rusak")
    with pytest.raises(ValueError, match="^key: ") as e:
        save(session, {"key": key_file(), "auto": False})
    assert e.value.__cause__ is None and e.value.__suppress_context__
    assert session.query(Setting).count() == 0


@pytest.mark.parametrize("link", [
    f"https://docs.google.com/spreadsheets/d/{ID_A}/edit#gid=0",
    f"https://docs.google.com/spreadsheets/u/1/d/{ID_A}/edit",
    f"  https://docs.google.com/spreadsheets/d/{ID_A}/edit?usp=sharing  \n",
    f"https://docs.google.com/spreadsheets/d/{ID_A}",
])
def test_accepted_links(session, link):
    assert save(session, {"links": {"2026": link}}).links == {2026: ID_A}


@pytest.mark.parametrize("link", [
    f"https://docs.jahat.example/spreadsheets/d/{ID_A}/edit",
    f"https://docs.google.com.jahat.example/spreadsheets/d/{ID_A}/edit",
    f"http://docs.google.com/spreadsheets/d/{ID_A}/edit",
    f"https://docs.google.com/spreadsheets/d/e/2PACX-{'c' * 40}/pubhtml",
    f"https://docs.google.com/document/d/{ID_A}/edit",
    "https://docs.google.com/spreadsheets/d/pendek/edit",
    f"https://docs.google.com/spreadsheets/d/{'a' * 101}/edit",
    f"lihat https://docs.google.com/spreadsheets/d/{ID_A}/edit",
    ID_A, "catatan keuangan",
])
def test_rejected_links(session, link):
    with pytest.raises(ValueError, match=r"^links\.2026: ") as e:
        save(session, {"links": {"2026": link}})
    assert link not in str(e.value) and session.query(Setting).count() == 0


@pytest.mark.parametrize("year", ["1999", "2100", "26", "٢٠٢٦"])
def test_year_out_of_range(session, year):
    with pytest.raises(ValueError, match="^links"):
        save(session, {"links": {year: url(ID_A)}})


def test_link_given_as_year_is_not_echoed(session):
    with pytest.raises(ValueError, match="^links: ") as e:
        save(session, {"links": {url(ID_A): "2026"}})
    assert ID_A not in str(e.value)


def test_same_sheet_for_two_years(session):
    save(session, {"links": {"2026": url(ID_A)}})
    with pytest.raises(ValueError, match=r"^links\.2027: ") as e:
        save(session, {"links": {"2027": url(ID_A)}})
    assert "2026" in str(e.value) and ID_A not in str(e.value)
    assert load(session).links == {2026: ID_A}


def test_swapping_links_in_one_save(session):
    save(session, {"links": {"2026": url(ID_A), "2027": url(ID_B)}})
    assert save(session, {"links": {"2026": url(ID_B), "2027": url(ID_A)}}).links == {2026: ID_B, 2027: ID_A}


def test_partial_links_and_removal(session):
    save(session, {"links": {"2026": url(ID_A), "2027": url(ID_B)}})
    assert save(session, {"links": {"2027": ""}}).links == {2026: ID_A}
    assert save(session, {"links": {"2028": url(ID_B)}}).links == {2026: ID_A, 2028: ID_B}


def test_state_reset_only_when_link_changes(session):
    save(session, {"links": {"2026": url(ID_A), "2027": url(ID_B)}})
    st = YearState(ok_ts=1, how="auto", count=3, synced="x", sheet_id=ID_A, approved=1, problem="p", since=2, missing=4, told=True)
    save_state(session, 2026, st)
    save_state(session, 2027, st)
    save(session, {"links": {"2026": url(ID_A) + "#gid=0"}, "auto": False})
    assert load_state(session, 2026) == st
    save(session, {"links": {"2026": url("c" * 44)}})
    assert load_state(session, 2026) == YearState() and load_state(session, 2027) == st
    save(session, {"links": {"2027": ""}})
    assert load_state(session, 2027) == YearState()


def test_save_commits_once(session, monkeypatch):
    save_state(session, 2026, YearState(count=3))
    commits, commit = [], session.commit
    monkeypatch.setattr(session, "commit", lambda: (commits.append(1), commit()))
    save(session, {"key": key_file(), "auto": False, "links": {"2026": url(ID_A)}})
    assert len(commits) == 1


def test_state_is_saved_under_year(session):
    save_state(session, 2026, YearState(ok_ts=5, how="manual"))
    assert json.loads(session.get(BotState, "sheets:2026").value) == asdict(YearState(ok_ts=5, how="manual"))


def test_state_tolerates_old_or_unknown_fields(session):
    set_state(session, "sheets:2026", {"count": 7, "lama": 1})
    assert load_state(session, 2026) == YearState(count=7)
    set_state(session, "sheets:2026", None)
    assert load_state(session, 2026) == YearState()


@pytest.mark.parametrize("bad", [
    "bukan json {",
    "[1, 2]",
    "[" * 10_000,
    key_file() + " " * 20_000,
    key_file(type="authorized_user"),
    key_file(type=None),
    key_file(client_email="orang@gmail.com"),
    key_file(client_email=None),
    key_file(client_email=5),
    key_file(private_key=None),
    key_file(private_key="-----BEGIN PRIVATE KEY-----\nrahasia\n-----END PRIVATE KEY-----\n"),
    key_file(private_key=_pem(ec.generate_private_key(ec.SECP256R1()))),
], ids=["bukan-json", "bukan-objek", "bersarang", "kepanjangan", "tipe-lain", "tanpa-tipe", "email-lain",
        "tanpa-email", "email-angka", "tanpa-kunci", "kunci-rusak", "bukan-rsa"])
def test_rejected_key_keeps_the_old_one(session, bad):
    save(session, {"key": key_file()})
    before = stored(session)
    with pytest.raises(ValueError, match="^key: ") as e:
        save(session, {"key": bad})
    assert e.value.__suppress_context__ or e.value.__context__ is None
    for secret in ("PRIVATE KEY", "rahasia", "bukan json", "gmail.com", EMAIL):
        assert secret not in str(e.value)
    assert stored(session) == before


@pytest.mark.parametrize("kind", ["installed", "web"])
def test_oauth_client_file_is_explained(session, kind):
    with pytest.raises(ValueError, match="akun layanan"):
        save(session, {"key": json.dumps({kind: {"client_id": "x", "client_secret": "rahasia"}})})


@pytest.mark.parametrize("changes, field", [
    ({"auto": "ya"}, "auto"),
    ({"key": 5}, "key"),
    ({"links": [url(ID_A)]}, "links"),
    ({"links": {"2027": 5}}, r"links\.2027"),
    ({"links": {"2027": "salah"}}, r"links\.2027"),
    ({"lain": 1}, "lain"),
])
def test_nothing_saved_when_one_value_is_invalid(session, changes, field):
    good = {"key": key_file(), "auto": False, "links": {"2026": url(ID_A)}}
    changes = {**good, **changes}
    with pytest.raises(ValueError, match=f"^{field}: "):
        save(session, changes)
    assert session.query(Setting).count() == 0


def test_link_url():
    assert link_url(ID_A) == url(ID_A)
