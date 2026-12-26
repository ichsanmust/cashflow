import base64
import json
import traceback
from urllib.parse import parse_qs

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from cashflow.sheets.google import Sheets, SheetsError
from cashflow.sheets.layout import Book, Tab, expected_header

EMAIL = "robot@contoh.iam.gserviceaccount.com"
SHEET = "abc-123_XYZ"
TOKEN = "ya29.TOKEN-RAHASIA"
NOW = 1798178400


def pem(key) -> str:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()


RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = pem(RSA)
SECRET_LINE = PEM.splitlines()[5]


def meta(*tabs):
    """(judul, rows) -> balasan spreadsheets.get. rows None: tab bukan grid."""
    out = []
    for i, (title, rows) in enumerate(tabs):
        props = {"sheetId": 100 + i, "title": title, "index": i}
        if rows is not None:
            props["gridProperties"] = {"rowCount": rows}
        out.append({"properties": props})
    return {"sheets": out}


class Google:
    """Balasan dijawab menurut jenis panggilan; antreannya dipakai dulu."""

    def __init__(self, *tabs, values=()):
        self.requests, self.queue = [], {}
        self.meta, self.values, self.tokens = meta(*tabs), list(values), 0

    def __call__(self, req):
        self.requests.append(req)
        path = req.url.path
        kind = ("token" if req.url.host == "oauth2.googleapis.com" else
                "batchGet" if path.endswith(":batchGet") else
                "batchUpdate" if path.endswith(":batchUpdate") else "meta")
        if self.queue.get(kind):
            answer = self.queue[kind].pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        if kind == "token":
            self.tokens += 1
            return httpx.Response(200, json={"access_token": f"{TOKEN}-{self.tokens}", "expires_in": 3600})
        if kind == "batchGet":
            return httpx.Response(200, json={"spreadsheetId": SHEET, "valueRanges": [
                {"values": v} if v else {} for v in self.values]})
        if kind == "batchUpdate":
            return httpx.Response(200, json={"spreadsheetId": SHEET, "replies": [{}]})
        return httpx.Response(200, json=self.meta)

    def kinds(self):
        return [r.url.path.rsplit("/", 1)[-1] for r in self.requests]


def client(server, key=PEM, now=lambda: NOW):
    return Sheets(EMAIL, key, http=httpx.AsyncClient(transport=httpx.MockTransport(server)), now=now)


def unb64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


# ---- token ---------------------------------------------------------------------
async def test_jwt_and_token_request():
    server = Google()
    await client(server).read(SHEET)
    req = server.requests[0]
    assert (req.method, str(req.url)) == ("POST", "https://oauth2.googleapis.com/token")
    form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
    assert form["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer"
    head, claims, signature = form["assertion"].split(".")
    assert json.loads(unb64(head)) == {"alg": "RS256", "typ": "JWT"}
    assert json.loads(unb64(claims)) == {
        "iss": EMAIL, "aud": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/spreadsheets", "iat": NOW, "exp": NOW + 3600}
    RSA.public_key().verify(unb64(signature), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    assert server.requests[1].headers["authorization"] == f"Bearer {TOKEN}-1"


async def test_token_reused_until_60_seconds_before_expiry():
    server, clock = Google(), [NOW]
    sheets = client(server, now=lambda: clock[0])
    await sheets.read(SHEET)
    clock[0] = NOW + 3539
    await sheets.read(SHEET)
    assert server.tokens == 1
    clock[0] = NOW + 3540
    await sheets.read(SHEET)
    assert server.tokens == 2


async def test_401_from_sheets_gets_a_new_token_once():
    server = Google()
    server.queue["meta"] = [httpx.Response(401, json={"error": {"code": 401}})]
    await client(server).read(SHEET)
    assert server.tokens == 2 and server.requests[-1].headers["authorization"] == f"Bearer {TOKEN}-2"

    server = Google()
    server.queue["meta"] = [httpx.Response(401), httpx.Response(401)]
    with pytest.raises(SheetsError) as e:
        await client(server).read(SHEET)
    assert not e.value.transient and server.tokens == 2 and len(server.requests) == 4


@pytest.mark.parametrize("key", ["bukan kunci", "", pem(ec.generate_private_key(ec.SECP256R1()))])
async def test_unusable_key(key):
    server = Google()
    with pytest.raises(SheetsError) as e:
        await client(server, key=key).read(SHEET)
    assert "File kunci" in e.value.message and not e.value.transient and not server.requests


# ---- baca ----------------------------------------------------------------------
async def test_read_fetches_app_tabs_only():
    head_all, head_month = list(expected_header("Semua transaksi")), list(expected_header("2026-12"))
    row = ["2026-12-25 13:00:00", "Pemasukan", "Gaji", 75000.0, "", "", 1, "2026-12-25 13:00:00"]
    server = Google(("Semua transaksi", 100), ("2026-12", 120), ("Catatan", 50), ("Diedit", 100), ("Dihapus", 100),
                    ("Grafik", None),
                    values=[[head_all, row, [], ["", ""], ["x"]],
                            [["Masuk", 1], [], [], [], head_month],
                            [],
                            [["punya", "orang"]]])
    book = await client(server).read(SHEET)
    get, batch = server.requests[1], server.requests[2]
    assert (get.method, get.url.host, get.url.path) == ("GET", "sheets.googleapis.com", f"/v4/spreadsheets/{SHEET}")
    assert dict(get.url.params) == {"fields": "sheets.properties(sheetId,title,index,gridProperties.rowCount)"}
    assert batch.url.path == f"/v4/spreadsheets/{SHEET}/values:batchGet"
    assert batch.url.params["valueRenderOption"] == "UNFORMATTED_VALUE"
    assert batch.url.params.get_list("ranges") == [
        "'Semua transaksi'!A1:I", "'2026-12'!A1:H5", "'Diedit'!A1:J5", "'Dihapus'!A1:J5"]
    assert len(server.requests) == 3
    assert book == Book([
        Tab(100, "Semua transaksi", 0, 100, tuple(head_all)),
        Tab(101, "2026-12", 1, 120, tuple(head_month)),
        Tab(102, "Catatan", 2, 50, ()),
        Tab(103, "Diedit", 3, 100, ()),
        Tab(104, "Dihapus", 4, 100, ("punya", "orang")),
        Tab(105, "Grafik", 5, 0, ()),
    ], [tuple(row), ("x",)])


async def test_read_without_app_tabs_skips_batch_get():
    server = Google(("Sheet1", 1000))
    assert await client(server).read(SHEET) == Book([Tab(100, "Sheet1", 0, 1000, ())], [])
    assert server.kinds() == ["token", SHEET]


async def test_filled_tab_with_blank_header_row_is_not_empty():
    server = Google(("Semua transaksi", 10), ("2026-12", 10), ("Diedit", 10),
                    values=[[[], ["isi"]], [["Masuk", 0]], [["", ""]]])
    book = await client(server).read(SHEET)
    assert [t.header for t in book.tabs] == [("?",), ("?",), ()]


async def test_app_named_tab_without_grid_is_not_empty_and_not_requested():
    server = Google(("Diedit", None))
    book = await client(server).read(SHEET)
    assert book.tabs == [Tab(100, "Diedit", 0, 0, ("?",))]
    assert "values:batchGet" not in server.kinds()


async def test_sheet_id_cannot_change_the_path():
    server = Google()
    await client(server).read("a/b?c#d")
    assert server.requests[-1].url.raw_path.startswith(b"/v4/spreadsheets/a%2Fb%3Fc%23d?fields=")


# ---- tulis ---------------------------------------------------------------------
async def test_write_is_one_batch_update():
    server = Google()
    sheets = client(server)
    await sheets.write(SHEET, [])
    assert not server.requests
    await sheets.write(SHEET, [{"a": 1}, {"b": 2}])
    req = server.requests[-1]
    assert (req.method, str(req.url)) == ("POST", f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET}:batchUpdate")
    assert json.loads(req.content) == {"requests": [{"a": 1}, {"b": 2}]}
    assert len(server.requests) == 2


async def test_timeouts_and_no_redirects():
    server = Google()
    sheets = client(server)
    await sheets.read(SHEET)
    await sheets.write(SHEET, [{}])
    assert [r.extensions["timeout"]["read"] for r in server.requests] == [60, 60, 120]

    server = Google()
    server.queue["meta"] = [httpx.Response(302, headers={"location": "https://jahat.example/x"})]
    sheets = Sheets(EMAIL, PEM, now=lambda: NOW,
                    http=httpx.AsyncClient(transport=httpx.MockTransport(server), follow_redirects=True))
    with pytest.raises(SheetsError) as e:
        await sheets.read(SHEET)
    assert e.value.transient and len(server.requests) == 2


async def test_aclose_only_closes_own_client():
    http = httpx.AsyncClient()
    await Sheets(EMAIL, PEM, http=http).aclose()
    assert not http.is_closed
    await http.aclose()
    own = Sheets(EMAIL, PEM)
    await own.aclose()
    assert own._http.is_closed


# ---- error ---------------------------------------------------------------------
def api_error(status, state="", reason="", headers=None):
    body = {"code": status, "status": state, "message": "pesan Google"}
    if reason:
        body["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}]
    return httpx.Response(status, json={"error": body}, headers=headers)


DOWN = "Google sedang tidak bisa dihubungi"
CASES = [
    ("token", httpx.Response(400, json={"error": "invalid_grant"}), False, ["File kunci ditolak Google"]),
    ("token", httpx.Response(401, json={"error": "invalid_client"}), False, ["File kunci ditolak Google"]),
    ("token", httpx.Response(503, text="x"), True, [DOWN]),
    ("token", httpx.Response(200, json={"tanpa": "token"}), True, [DOWN]),
    ("meta", api_error(403, "PERMISSION_DENIED", "SERVICE_DISABLED"), False, ["Google Sheets API belum diaktifkan"]),
    ("meta", api_error(403, "PERMISSION_DENIED"), False, ["Bagikan spreadsheet", EMAIL]),
    ("meta", api_error(404, "NOT_FOUND"), False, ["Spreadsheet tidak ditemukan"]),
    ("meta", api_error(400, "FAILED_PRECONDITION"), False, ["file Excel", "buat spreadsheet baru"]),
    ("batchGet", api_error(400, "INVALID_ARGUMENT"), False, ["Google menolak"]),
    ("batchUpdate", httpx.Response(400, text="bukan json"), False, ["Google menolak"]),
    ("batchUpdate", httpx.Response(400, json=["aneh"]), False, ["Google menolak"]),
    ("meta", httpx.Response(500, text="x"), True, [DOWN]),
    ("batchUpdate", api_error(503, "UNAVAILABLE"), True, [DOWN]),
    ("meta", httpx.ReadTimeout("x"), True, [DOWN]),
    ("batchUpdate", httpx.ConnectError("x"), True, [DOWN]),
    ("token", httpx.ConnectError("x"), True, [DOWN]),
    ("meta", httpx.Response(200, text="<html>"), True, [DOWN]),
    ("meta", httpx.Response(200, json={}), True, [DOWN]),
    ("meta", httpx.Response(200, json={"sheets": [{"properties": {}}]}), True, [DOWN]),
    ("meta", httpx.Response(200, json={"sheets": ["x"]}), True, [DOWN]),
    ("batchGet", httpx.Response(200, json={}), True, [DOWN]),
    ("batchGet", httpx.Response(200, json={"valueRanges": [{"values": "x"}]}), True, [DOWN]),
    ("batchUpdate", httpx.Response(200, json=[]), True, [DOWN]),
]


@pytest.mark.parametrize("kind, answer, transient, parts", CASES)
async def test_errors(kind, answer, transient, parts):
    server = Google(("Diedit", 10), values=[[]])
    server.queue[kind] = [answer]
    sheets = client(server)
    with pytest.raises(SheetsError) as e:
        await sheets.read(SHEET)
        await sheets.write(SHEET, [{}])
    error = e.value
    assert error.transient is transient and error.retry_after == 0 and str(error) == error.message
    assert all(part in error.message for part in parts), error.message
    everything = "".join(traceback.format_exception(error)) + repr(error) + repr(sheets)
    assert TOKEN not in everything and SECRET_LINE not in everything
    assert error.__cause__ is None and (error.__context__ is None or error.__suppress_context__)


@pytest.mark.parametrize("headers, seconds", [({"Retry-After": "30"}, 30), ({"Retry-After": "besok"}, 0), ({}, 0)])
async def test_rate_limit(headers, seconds):
    server = Google()
    server.queue["meta"] = [api_error(429, "RESOURCE_EXHAUSTED", headers=headers)]
    with pytest.raises(SheetsError) as e:
        await client(server).read(SHEET)
    assert e.value.transient and e.value.retry_after == seconds and "membatasi" in e.value.message


def test_repr_hides_the_key():
    assert SECRET_LINE not in repr(client(Google())) and "PRIVATE" not in repr(client(Google()))
