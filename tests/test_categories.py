import pytest

from cashflow import categories, ledger
from cashflow.ledger import TxInput
from cashflow.models import Draft
from conftest import NOW

LIVING, PLAYING, SAVING = 1, 2, 3


def use(session, category_id):
    return ledger.create(session, TxInput("out", NOW, "kopi", 5_000, category_id=category_id), now=NOW)


def test_listing_counts_transactions(session):
    use(session, PLAYING)
    use(session, PLAYING)
    use(session, None)
    assert [(c["id"], c["name"], c["active"], c["count"]) for c in categories.listing(session)] == [
        (1, "Living", True, 0), (2, "Playing", True, 2), (3, "Saving", True, 0)]


def test_add_trims_the_name(session):
    c = categories.add(session, "  Dana   darurat ")
    assert (c.name, c.active) == ("Dana darurat", True) and categories.usable(session, c.id)


def test_same_name_is_rejected_whatever_the_case(session):
    with pytest.raises(ValueError, match="sudah ada"):
        categories.add(session, "  living ")
    with pytest.raises(ValueError, match="sudah ada"):
        categories.change(session, PLAYING, name="SAVING")


@pytest.mark.parametrize("name", ["", "   ", "x" * 41, "\ud83d", "a\x01b"])
def test_bad_name(session, name):
    with pytest.raises(ValueError, match="Nama kategori"):
        categories.add(session, name)


def test_rename_to_its_own_name_in_other_case(session):
    assert categories.change(session, LIVING, name="living").name == "living"


def test_rename_follows_to_transactions(session):
    t = use(session, LIVING)
    categories.change(session, LIVING, name="Hidup")
    assert categories.names(session)[t.category_id] == "Hidup"


def test_turn_off_and_on(session):
    categories.change(session, SAVING, active=False)
    assert [c.id for c in categories.active(session)] == [LIVING, PLAYING]
    assert not categories.usable(session, SAVING) and SAVING in categories.names(session)
    categories.change(session, SAVING, active=True)
    assert categories.usable(session, SAVING)


def test_last_active_category_stays_active(session):
    categories.delete(session, SAVING)
    categories.change(session, PLAYING, active=False)
    with pytest.raises(categories.InUse, match="[Mm]inimal satu"):
        categories.change(session, LIVING, active=False)
    with pytest.raises(categories.InUse, match="[Mm]inimal satu"):
        categories.delete(session, LIVING)
    categories.delete(session, PLAYING)   # yang nonaktif tetap boleh dihapus


def test_used_category_cannot_be_deleted(session):
    use(session, LIVING)
    with pytest.raises(categories.InUse, match="Nonaktifkan"):
        categories.delete(session, LIVING)


def test_deleting_clears_open_cards(session):
    d = Draft(status="open", chat_id=1, source_message_id=1, category_id=PLAYING, created_ts=NOW)
    session.add(d)
    session.flush()
    categories.delete(session, PLAYING)
    session.refresh(d)
    assert d.category_id is None and PLAYING not in categories.names(session)


def test_unknown_category(session):
    assert not categories.usable(session, 99) and not categories.usable(session, None)
    for act in (lambda: categories.change(session, 99, name="x"), lambda: categories.delete(session, 99)):
        with pytest.raises(ledger.NotFound):
            act()


def test_name_the_database_considers_the_same(session, monkeypatch):
    """MySQL menganggap e dan é sama, jadi baru ketahuan saat disimpan."""
    monkeypatch.setattr(categories, "_name", lambda s, text, own_id=None: text)
    for act in (lambda: categories.add(session, "Living"), lambda: categories.change(session, PLAYING, name="Living")):
        with pytest.raises(ValueError, match="sudah ada"):
            act()
        assert len(categories.names(session)) == 3   # sesinya masih bisa dipakai
