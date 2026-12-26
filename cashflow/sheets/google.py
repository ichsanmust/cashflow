"""Google Sheets API seperlunya, dengan akun layanan. Pesan error ditujukan ke pemilik dan tidak pernah memuat
kunci, token, atau isi balasan Google."""
from __future__ import annotations

import base64
import json
import time
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from cashflow.sheets.layout import ALL, Book, Tab, expected_header, header_row

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPE = "https://www.googleapis.com/auth/spreadsheets"
READ_TIMEOUT_S, WRITE_TIMEOUT_S = 60, 120
TOKEN_LIFE_S, TOKEN_MARGIN_S = 3600, 60

_KEY_REJECTED = ("File kunci ditolak Google. Unggah file kunci akun layanan yang baru, dan pastikan jam komputer "
                 "benar.")


class SheetsError(Exception):
    """`transient`: layak diulang sendiri, paling cepat setelah `retry_after` detik."""

    def __init__(self, message: str, transient: bool = False, retry_after: int = 0):
        super().__init__(message)
        self.message, self.transient, self.retry_after = message, transient, retry_after


def _down() -> SheetsError:
    return SheetsError("Google sedang tidak bisa dihubungi.", transient=True)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _field(body: dict, key: str, kind: type):
    """Isi balasan yang bentuknya tidak dikenal dianggap gangguan sementara."""
    value = body.get(key) if isinstance(body, dict) else None
    if not isinstance(value, kind):
        raise _down()
    return value


def _json(resp: httpx.Response):
    try:
        return resp.json()
    except ValueError:
        return None


def _limited(resp: httpx.Response) -> SheetsError | None:
    """Balasan yang artinya sama untuk token maupun Sheets."""
    if resp.status_code == 429:
        after = resp.headers.get("retry-after", "")
        return SheetsError("Google sedang membatasi permintaan.", transient=True,
                           retry_after=int(after) if after.isdecimal() else 0)
    if resp.status_code < 400 or resp.status_code >= 500 or resp.status_code == 408:
        return _down()   # termasuk redirect, yang tidak diikuti
    return None


class Sheets:
    def __init__(self, email: str, private_key: str, http: httpx.AsyncClient | None = None, now=time.time):
        self._email, self._private_key, self._now = email, private_key, now
        self._token, self._expires = "", 0.0
        self._own = http is None
        self._http = http or httpx.AsyncClient()

    def __repr__(self) -> str:
        return f"Sheets({self._email!r})"

    async def aclose(self) -> None:
        if self._own:
            await self._http.aclose()

    async def read(self, sheet_id: str) -> Book:
        url = f"{API}/{quote(sheet_id, safe='')}"
        meta = await self._call("GET", url, READ_TIMEOUT_S, params={
            "fields": "sheets.properties(sheetId,title,index,gridProperties.rowCount)"})
        tabs, ranges = [], {}
        for sheet in _field(meta, "sheets", list):
            props = _field(sheet, "properties", dict)
            title = _field(props, "title", str)
            grid = props.get("gridProperties")
            # Google boleh tidak mengirim nilai 0
            tab = Tab(props.get("sheetId", 0), title, props.get("index", 0),
                      0 if grid is None else _field(grid, "rowCount", int), ())
            head = expected_header(title)
            if head and grid is not None:
                # Semua transaksi dibaca seluruhnya; tab lain cukup sampai baris 5
                end = "" if title == ALL else "5"
                ranges[title] = f"'{title}'!A1:{chr(ord('A') + len(head) - 1)}{end}"
            elif head:   # tab grafik bernama sama: bukan milik app, jadi jangan terlihat kosong
                tab = Tab(tab.sheet_id, title, tab.index, 0, ("?",))
            tabs.append(tab)
        values = await self._values(url, list(ranges.values())) if ranges else []
        found, old = dict(zip(ranges, values)), []
        for i, tab in enumerate(tabs):
            rows = found.get(tab.title)
            if rows is None:
                continue
            tabs[i] = Tab(tab.sheet_id, tab.title, tab.index, tab.rows, _header(rows, header_row(tab.title) - 1))
            if tab.title == ALL:
                old = [tuple(r) for r in rows[1:] if any(v not in ("", None) for v in r)]
        return Book(tabs, old)

    async def _values(self, url: str, ranges: list[str]) -> list[list]:
        """Baris tiap range, urut sama dengan yang diminta."""
        body = await self._call("GET", f"{url}/values:batchGet", READ_TIMEOUT_S,
                                params={"ranges": ranges, "valueRenderOption": "UNFORMATTED_VALUE"})
        found = _field(body, "valueRanges", list)
        if len(found) != len(ranges):
            raise _down()
        out = []
        for item in found:
            if not isinstance(item, dict):
                raise _down()
            rows = item.get("values", [])
            if not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
                raise _down()
            out.append(rows)
        return out

    async def write(self, sheet_id: str, requests: list[dict]) -> None:
        """Satu batchUpdate: berhasil semua atau gagal semua."""
        if not requests:
            return
        body = await self._call("POST", f"{API}/{quote(sheet_id, safe='')}:batchUpdate", WRITE_TIMEOUT_S,
                                json={"requests": requests})
        _field(body, "spreadsheetId", str)

    # ---- jaringan --------------------------------------------------------------
    async def _send(self, method: str, url: str, timeout: float, **kwargs) -> httpx.Response:
        try:
            return await self._http.request(method, url, timeout=timeout, follow_redirects=False, **kwargs)
        except httpx.HTTPError:
            raise _down() from None

    async def _call(self, method: str, url: str, timeout: float, **kwargs):
        for retry in (True, False):
            headers = {"Authorization": f"Bearer {await self._access_token()}"}
            resp = await self._send(method, url, timeout, headers=headers, **kwargs)
            if resp.status_code != 401:
                break
            self._token = ""   # token dicabut lebih awal: minta yang baru sekali
            if not retry:
                raise SheetsError(_KEY_REJECTED)
        if resp.status_code == 200:
            return _json(resp)
        raise self._problem(resp)

    def _problem(self, resp: httpx.Response) -> SheetsError:
        if (common := _limited(resp)) is not None:
            return common
        body = _json(resp)
        error = body.get("error") if isinstance(body, dict) else None
        error = error if isinstance(error, dict) else {}
        if resp.status_code == 403:
            details = error.get("details")
            if any(isinstance(d, dict) and d.get("reason") == "SERVICE_DISABLED"
                   for d in (details if isinstance(details, list) else [])):
                return SheetsError("Google Sheets API belum diaktifkan di project Google Cloud. Aktifkan, tunggu "
                                   "beberapa menit, lalu coba lagi.")
            return SheetsError(f"Tidak boleh membuka spreadsheet. Bagikan spreadsheet ke {self._email} sebagai "
                               "Editor.")
        if resp.status_code == 404:
            return SheetsError("Spreadsheet tidak ditemukan. Periksa link-nya.")
        if resp.status_code == 400 and error.get("status") == "FAILED_PRECONDITION":
            return SheetsError("Link ini menunjuk file Excel, bukan Google Sheets. Silakan buat spreadsheet baru di "
                               "Google Sheets, lalu pakai link-nya.")
        return SheetsError(f"Google menolak permintaan (HTTP {resp.status_code}).")

    async def _access_token(self) -> str:
        now = self._now()
        if self._token and now < self._expires - TOKEN_MARGIN_S:
            return self._token
        resp = await self._send("POST", TOKEN_URL, READ_TIMEOUT_S, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": self._assertion(int(now))})
        if resp.status_code != 200:
            if (common := _limited(resp)) is not None:
                raise common
            if resp.status_code in (400, 401):
                raise SheetsError(_KEY_REJECTED)
            raise SheetsError(f"Google menolak permintaan token (HTTP {resp.status_code}).")
        body = _json(resp)
        token, life = _field(body, "access_token", str), _field(body, "expires_in", int)
        self._token, self._expires = token, now + life
        return token

    def _assertion(self, now: int) -> str:
        claims = {"iss": self._email, "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + TOKEN_LIFE_S}
        signed = ".".join(_b64(json.dumps(part).encode()) for part in ({"alg": "RS256", "typ": "JWT"}, claims))
        try:
            key = serialization.load_pem_private_key(self._private_key.encode(), password=None)
        except Exception:   # pesan asli bisa memuat potongan kunci
            key = None
        if not isinstance(key, rsa.RSAPrivateKey):
            raise SheetsError("File kunci tidak bisa dipakai. Unggah file kunci akun layanan (.json) yang asli.")
        return f"{signed}.{_b64(key.sign(signed.encode(), padding.PKCS1v15(), hashes.SHA256()))}"


def _header(rows: list[list], at: int) -> tuple[str, ...]:
    """() hanya bila tabnya kosong sama sekali; ("?",) bila berisi tetapi baris judulnya kosong."""
    head = [("" if v is None else str(v)) for v in rows[at]] if at < len(rows) else []
    while head and not head[-1]:
        head.pop()
    if head:
        return tuple(head)
    return ("?",) if any(v not in ("", None) for r in rows for v in r) else ()
