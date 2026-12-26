"""Kunci akun layanan, link spreadsheet per tahun, pilihan otomatis (tabel settings), dan status sinkron per tahun
(tabel bot_state). Dari file kunci hanya client_email dan private_key yang disimpan, terenkripsi; alamat apa pun di
dalamnya diabaikan. Pesan error tidak pernah memuat isi file maupun link."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, fields

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from sqlalchemy.orm import Session

from cashflow import secret_box
from cashflow.models import BotState, Setting
from cashflow.settings_store import get_state, set_state

_MAX_KEY = 20_000
_LINK_RE = re.compile(r"https://docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,100})(?:[/?#]\S*)?",
                      re.ASCII)
_YEAR_RE = re.compile(r"20\d\d", re.ASCII)


@dataclass
class Config:
    email: str = ""
    private_key: str = field(default="", repr=False)   # tidak ikut tercetak di log
    key_unreadable: bool = False
    auto: bool = True
    links: dict[int, str] = field(default_factory=dict)      # tahun -> ID spreadsheet


@dataclass
class YearState:                                             # disimpan di bot_state "sheets:<tahun>"
    ok_ts: int | None = None
    how: str | None = None                                   # "auto" | "manual"
    count: int = 0
    synced: str = ""                                         # fingerprint tahun saat berhasil
    sheet_id: str = ""                                       # file yang diceritakan status ini
    problem: str = ""
    since: int | None = None                                 # sejak kapan bermasalah
    missing: int = 0                                         # >0: rem pengaman, jumlah yang akan hilang
    approved: int = 0                                        # jumlah hilang yang sudah disetujui, sampai berhasil ditulis
    told: bool = False                                       # pemilik sudah dikabari
    names: dict[str, str] = field(default_factory=dict)      # nomor -> nama kategori saat berhasil


def link_url(sheet_id: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"


def _get(s: Session, key: str, default):
    row = s.get(Setting, key)
    return default if row is None else json.loads(row.value)


def load(s: Session) -> Config:
    cfg = Config(auto=_get(s, "sheets_auto", True),
                 links={int(year): sheet_id for year, sheet_id in _get(s, "sheets_links", {}).items()})
    token = _get(s, "sheets_key", "")
    if token:
        try:
            key = json.loads(secret_box.decrypt(token))
            cfg.email, cfg.private_key = key["client_email"], key["private_key"]
        except secret_box.SecretUnreadable:
            cfg.key_unreadable = True
    return cfg


def _parse_key(text) -> dict | None:
    """Isi file .json akun layanan -> yang disimpan. Teks kosong menghapus kunci (None)."""
    if not isinstance(text, str):
        raise ValueError("key: harus teks")
    if not text.strip():
        return None
    if len(text) > _MAX_KEY:
        raise ValueError("key: file terlalu besar untuk kunci akun layanan")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("key: bukan file JSON") from None
    if not isinstance(data, dict):
        raise ValueError("key: bukan file kunci akun layanan")
    if "installed" in data or "web" in data:
        raise ValueError("key: ini file OAuth client; yang diperlukan kunci akun layanan (service account)")
    if data.get("type") != "service_account":
        raise ValueError("key: bukan file kunci akun layanan (service account)")
    email, pem = data.get("client_email"), data.get("private_key")
    if not isinstance(email, str) or not email.endswith(".gserviceaccount.com"):
        raise ValueError("key: client_email bukan alamat akun layanan")
    try:
        rsa_key = isinstance(load_pem_private_key(pem.encode(), password=None), RSAPrivateKey)
    except (AttributeError, TypeError, ValueError, UnsupportedAlgorithm):
        rsa_key = False
    if not rsa_key:
        raise ValueError("key: private_key tidak bisa dibuka")
    return {"client_email": email, "private_key": pem}


def _merge_links(current: dict[int, str], changes) -> dict[int, str]:
    """Hanya tahun yang dikirim yang berubah. ID kembar diperiksa pada hasil akhir, jadi menukar link sah."""
    if not isinstance(changes, dict):
        raise ValueError("links: harus berupa pasangan tahun dan link")
    links = dict(current)
    for year, link in changes.items():
        if not (isinstance(year, str) and _YEAR_RE.fullmatch(year)):
            # isinya tidak diulang: bisa jadi link yang salah tempat
            name = f"links.{year}" if str(year).isdecimal() else "links"
            raise ValueError(f"{name}: tahun harus 2000 sampai 2099")
        if not isinstance(link, str):
            raise ValueError(f"links.{year}: harus teks")
        link = link.strip()
        if not link:
            links.pop(int(year), None)
            continue
        match = _LINK_RE.fullmatch(link)
        if not match:
            raise ValueError(f"links.{year}: bukan link Google Sheets "
                             "(contoh https://docs.google.com/spreadsheets/d/.../edit)")
        links[int(year)] = match[1]
    for year in map(int, changes):
        for other, sheet_id in links.items():
            if other != year and sheet_id == links.get(year):
                first, second = sorted((year, other))
                raise ValueError(f"links.{year}: tahun {first} dan {second} memakai spreadsheet yang sama; "
                                 "tiap tahun perlu file sendiri")
    return links


def save(s: Session, changes: dict) -> Config:
    """Semua isian diperiksa dulu; satu yang salah berarti tidak ada yang ditulis."""
    values, changed_years = {}, []
    for name, value in changes.items():
        if name == "key":
            key = _parse_key(value)
            try:
                values["sheets_key"] = secret_box.encrypt(json.dumps(key)) if key else ""
            except secret_box.SecretUnreadable as e:
                raise ValueError(f"key: tidak bisa dienkripsi: {e}") from None
        elif name == "auto":
            if not isinstance(value, bool):
                raise ValueError("auto: harus boolean")
            values["sheets_auto"] = value
        elif name == "links":
            old = load(s).links
            new = _merge_links(old, value)
            values["sheets_links"] = new
            changed_years = [year for year in old.keys() | new.keys() if old.get(year) != new.get(year)]
        else:
            raise ValueError(f"{name}: pengaturan tidak dikenal")

    for key, value in values.items():
        s.merge(Setting(key=key, value=json.dumps(value)))
    for year in changed_years:   # spreadsheet lain: status lama tidak berlaku lagi
        s.merge(BotState(key=f"sheets:{year}", value=json.dumps(asdict(YearState()))))
    s.commit()                   # satu commit untuk setting dan status
    return load(s)


def load_state(s: Session, year: int) -> YearState:
    """Isian yang kurang memakai nilai bawaan; isian yang tidak dikenal diabaikan."""
    data = get_state(s, f"sheets:{year}") or {}
    return YearState(**{f.name: data[f.name] for f in fields(YearState) if f.name in data})


def save_state(s: Session, year: int, st: YearState) -> None:
    set_state(s, f"sheets:{year}", asdict(st))
