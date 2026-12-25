import json

import pytest
from sqlalchemy.exc import OperationalError

from cashflow.db import make_engine, make_session_factory
from cashflow.models import Setting
from cashflow.settings_store import (AppSettings, get_state, load_settings, owner_list, public_settings,
                                     save_settings, set_state)

TOKEN = "123456789:" + "A" * 35
KEY = "sk-rahasia-123"


def test_defaults(session):
    st = load_settings(session)
    assert st == AppSettings() and st.ai_kind == "openai" and st.bot_enabled is False


def test_secrets_encrypted_at_rest(session):
    save_settings(session, {"telegram_bot_token": TOKEN, "ai_api_key": KEY})
    raw = " ".join(r.value for r in session.query(Setting))
    assert TOKEN not in raw and KEY not in raw
    st = load_settings(session)
    assert st.telegram_bot_token == TOKEN and st.ai_api_key == KEY


def test_public_settings_hides_secrets(session):
    st = save_settings(session, {"telegram_bot_token": TOKEN, "telegram_chat_id": "12345", "ai_api_key": KEY})
    out = public_settings(st)
    text = json.dumps(out)
    assert TOKEN not in text and "12345" not in text and KEY not in text
    assert out["telegram_bot_token_set"] is True and out["telegram_chat_id_set"] is True and out["ai_api_key_set"] is True
    assert out["telegram_bot_token_hint"] == "…AAAA" and out["ai_api_key_hint"] == "…-123"
    assert "telegram_chat_id_hint" not in out
    assert not {"telegram_bot_token", "telegram_chat_id", "ai_api_key", "unreadable"} & set(out)
    assert not any(k.endswith("_unreadable") for k in out)


def test_empty_clears_secret(session):
    save_settings(session, {"telegram_bot_token": TOKEN, "ai_api_key": KEY})
    st = save_settings(session, {"telegram_bot_token": "", "ai_api_key": ""})
    out = public_settings(st)
    assert st.telegram_bot_token == "" and st.ai_api_key == ""
    assert out["ai_api_key_set"] is False and out["ai_api_key_hint"] == ""


@pytest.mark.parametrize("bad", ["-100123", "@channel", "0", "12a", "١٢٣"])
def test_chat_id_must_be_personal(session, bad):
    with pytest.raises(ValueError, match="telegram_chat_id"):
        save_settings(session, {"telegram_chat_id": bad})


@pytest.mark.parametrize("changes", [
    {"tidak_ada": "x"}, {"unreadable": []}, {"bot_enabled": "ya"}, {"owner_names": "a" * 256},
    {"owner_names": 5}, {"ai_kind": "gemini"}, {"ai_kind": ""}, {"ai_model": "m" * 101},
    {"ai_base_url": "http://a.example.com/v1"}, {"ai_base_url": "https://u:p@a.example.com"},
    {"ai_base_url": "https://a.example.com/v1?key=x"}, {"ai_base_url": "https://localhost/v1"},
    {"ai_api_key": "pendek"}, {"telegram_bot_token": "bukan-token"},
])
def test_invalid_values_rejected(session, changes):
    with pytest.raises(ValueError):
        save_settings(session, changes)


def test_error_does_not_echo_secret(session):
    for key, value in (("telegram_bot_token", TOKEN + "!"), ("ai_api_key", KEY + " spasi")):
        with pytest.raises(ValueError) as e:
            save_settings(session, {key: value})
        assert value not in str(e.value)


def test_nothing_written_when_one_value_is_invalid(session):
    with pytest.raises(ValueError):
        save_settings(session, {"owner_names": "Budi", "ai_api_key": KEY, "telegram_chat_id": "-1"})
    assert session.query(Setting).count() == 0


def test_bot_can_be_enabled_without_token(session):
    assert save_settings(session, {"bot_enabled": True}).bot_enabled is True


def test_owner_list(session):
    st = save_settings(session, {"owner_names": " Budi Santoso, ,BUDI S ,"})
    assert owner_list(st) == ["Budi Santoso", "BUDI S"]
    assert owner_list(AppSettings()) == []


@pytest.mark.parametrize("kind,raw,stored", [
    ("openai", "https://a.example.com/v1", "https://a.example.com/v1/chat/completions"),
    ("openai", "https://a.example.com/v1/chat/completions/", "https://a.example.com/v1/chat/completions"),
    ("anthropic", "https://a.example.com/v1/messages", "https://a.example.com"),
    ("anthropic", "https://a.example.com/api/", "https://a.example.com/api"),
])
def test_base_url_stored_in_client_form(session, kind, raw, stored):
    assert save_settings(session, {"ai_kind": kind, "ai_base_url": raw}).ai_base_url == stored


def test_changing_kind_renormalises_stored_url(session):
    save_settings(session, {"ai_base_url": "https://a.example.com/v1", "ai_api_key": KEY})
    st = save_settings(session, {"ai_kind": "anthropic"})
    assert st.ai_base_url == "https://a.example.com" and st.ai_api_key == KEY
    st = save_settings(session, {"ai_kind": "openai"})
    assert st.ai_base_url == "https://a.example.com/chat/completions"


def test_key_not_sent_to_new_host(session):
    save_settings(session, {"ai_base_url": "https://a.example.com/v1", "ai_api_key": KEY})
    with pytest.raises(ValueError, match="ai_api_key"):
        save_settings(session, {"ai_base_url": "https://b.example.com/v1"})
    assert load_settings(session).ai_base_url.startswith("https://a.example.com/")
    # alamat lain di server yang sama boleh, begitu juga pindah server dengan key baru atau tanpa key
    save_settings(session, {"ai_base_url": "https://a.example.com/v2"})
    assert save_settings(session, {"ai_base_url": "https://b.example.com", "ai_api_key": "sk-baru-456"}).ai_api_key == "sk-baru-456"
    assert save_settings(session, {"ai_base_url": "https://c.example.com", "ai_api_key": ""}).ai_api_key == ""


def test_clearing_url_first_does_not_bypass_host_check(session):
    save_settings(session, {"ai_base_url": "https://a.example.com/v1", "ai_api_key": KEY})
    save_settings(session, {"ai_base_url": ""})
    with pytest.raises(ValueError, match="ai_api_key"):
        save_settings(session, {"ai_base_url": "https://b.example.com/v1"})


def test_unreadable_key_does_not_crash(session, secret_key_file):
    save_settings(session, {"telegram_bot_token": TOKEN, "ai_base_url": "https://a.example.com", "ai_api_key": KEY})
    secret_key_file.unlink()
    st = load_settings(session)
    assert st.ai_api_key == "" and st.telegram_bot_token == ""
    out = public_settings(st)
    assert out["ai_api_key_unreadable"] is True and out["telegram_bot_token_unreadable"] is True
    assert out["ai_api_key_set"] is False
    # ciphertext lama masih tersimpan: tetap tidak boleh ikut pindah server
    with pytest.raises(ValueError, match="ai_api_key"):
        save_settings(session, {"ai_base_url": "https://b.example.com"})
    assert save_settings(session, {"ai_api_key": KEY}).ai_api_key == KEY


def test_broken_key_file_rejects_new_secret(session, secret_key_file):
    secret_key_file.write_bytes(b"rusak")
    with pytest.raises(ValueError, match="ai_api_key"):
        save_settings(session, {"ai_api_key": KEY})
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
