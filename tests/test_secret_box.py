import stat

import pytest

from cashflow import secret_box


def test_roundtrip_creates_private_key_file(secret_key_file):
    enc = secret_box.encrypt("sk-rahasia-123")
    assert "sk-rahasia-123" not in enc and secret_box.decrypt(enc) == "sk-rahasia-123"
    assert stat.S_IMODE(secret_key_file.stat().st_mode) == 0o600


def test_existing_key_is_reused(secret_key_file):
    first = secret_box.encrypt("a")
    key = secret_key_file.read_bytes()
    secret_box.encrypt("b")
    assert secret_key_file.read_bytes() == key and secret_box.decrypt(first) == "a"


@pytest.mark.parametrize("damage", [lambda f: f.unlink(), lambda f: f.write_bytes(b"rusak")])
def test_missing_or_broken_key_is_unreadable(secret_key_file, damage):
    enc = secret_box.encrypt("a")
    damage(secret_key_file)
    with pytest.raises(secret_box.SecretUnreadable):
        secret_box.decrypt(enc)


def test_other_key_is_unreadable(secret_key_file):
    enc = secret_box.encrypt("a")
    secret_key_file.unlink()
    secret_box.encrypt("b")  # kunci baru
    with pytest.raises(secret_box.SecretUnreadable):
        secret_box.decrypt(enc)
