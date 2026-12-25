import json

import pytest
from sqlalchemy.exc import OperationalError

from cashflow.db import make_engine, make_session_factory
from cashflow.models import Setting
from cashflow.settings_store import (AppSettings, get_state, load_settings, public_settings,
                                     save_settings, set_state)

TOKEN = "123456789:" + "A" * 35


def test_defaults(session):
    st = load_settings(session)
    assert st == AppSettings() and st.bot_enabled is False


def test_token_encrypted_at_rest(session):
    save_settings(session, {"telegram_bot_token": TOKEN})
    assert TOKEN not in " ".join(r.value for r in session.query(Setting))
    assert load_settings(session).telegram_bot_token == TOKEN


def test_public_settings_hides_secrets(session):
    out = public_settings(save_settings(session, {"telegram_bot_token": TOKEN, "telegram_chat_id": "12345"}))
    assert out == {"bot_enabled": False, "telegram_bot_token_set": True, "telegram_chat_id_set": True,
                   "telegram_bot_token_hint": "…AAAA"}


def test_empty_clears_secret(session):
    save_settings(session, {"telegram_bot_token": TOKEN, "telegram_chat_id": "12345"})
    out = public_settings(save_settings(session, {"telegram_bot_token": "", "telegram_chat_id": ""}))
    assert out["telegram_bot_token_set"] is out["telegram_chat_id_set"] is False and out["telegram_bot_token_hint"] == ""


@pytest.mark.parametrize("bad", ["-100123", "@channel", "0", "12a", "١٢٣"])
def test_chat_id_must_be_personal(session, bad):
    with pytest.raises(ValueError, match="telegram_chat_id"):
        save_settings(session, {"telegram_chat_id": bad})


@pytest.mark.parametrize("changes", [
    {"tidak_ada": "x"}, {"unreadable": []}, {"bot_enabled": "ya"}, {"owner_names": "Budi"}, {"ai_model": "m"},
    {"telegram_chat_id": 5}, {"telegram_bot_token": "bukan-token"},
])
def test_invalid_values_rejected(session, changes):
    with pytest.raises(ValueError):
        save_settings(session, changes)


def test_error_does_not_echo_secret(session):
    with pytest.raises(ValueError) as e:
        save_settings(session, {"telegram_bot_token": TOKEN + "!"})
    assert TOKEN not in str(e.value)


def test_nothing_written_when_one_value_is_invalid(session):
    with pytest.raises(ValueError):
        save_settings(session, {"telegram_bot_token": TOKEN, "telegram_chat_id": "-1"})
    assert session.query(Setting).count() == 0


def test_bot_can_be_enabled_without_token(session):
    assert save_settings(session, {"bot_enabled": True}).bot_enabled is True


def test_unreadable_token_does_not_crash(session, secret_key_file):
    save_settings(session, {"telegram_bot_token": TOKEN})
    secret_key_file.unlink()
    st = load_settings(session)
    out = public_settings(st)
    assert st.telegram_bot_token == "" and out["telegram_bot_token_unreadable"] is True and out["telegram_bot_token_set"] is False
    assert save_settings(session, {"telegram_bot_token": TOKEN}).telegram_bot_token == TOKEN


def test_broken_key_file_rejects_new_secret(session, secret_key_file):
    secret_key_file.write_bytes(b"rusak")
    with pytest.raises(ValueError, match="telegram_bot_token"):
        save_settings(session, {"telegram_bot_token": TOKEN})
    assert session.query(Setting).count() == 0


def test_state_roundtrip(session):
    assert get_state(session, "offset", 0) == 0
    set_state(session, "offset", 5)
    set_state(session, "offset", 6)
    assert get_state(session, "offset") == 6


def test_database_error_never_shows_the_values():
    """Tabel belum ada: pesan errornya masuk log, jadi chat id tidak boleh ikut."""
    with make_session_factory(make_engine("sqlite://"))() as s:
        s.add(Setting(key="telegram_chat_id", value='"987654321"'))
        with pytest.raises(OperationalError) as e:
            s.commit()
    assert "987654321" not in str(e.value)
