# Backup Google Sheets Implementation Plan

Status: Sedang dikerjakan (Task 1 sampai 7 selesai 2026-12-26; Task 8, percobaan dengan Google sungguhan, belum)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transaksi tersalin satu arah ke Google Sheets, satu file per tahun dengan tab per bulan, otomatis atau lewat tombol, tanpa kehilangan isi lama yang diedit atau dihapus.

**Architecture:** Paket baru `cashflow/sheets/`. `layout.py` murni menghitung: membandingkan isi Sheets dengan database dan menyusun permintaan tulis. `google.py` hanya bicara dengan Google. `config.py` menyimpan kunci, link, dan status. `sync.py` adalah proses latar yang merangkai ketiganya, dipicu kejadian setelah commit. Web hanya membaca status dan meminta sinkron.

**Tech Stack:** FastAPI, SQLAlchemy 2, httpx, cryptography, HTML/JS tanpa framework, pytest. Tidak ada pustaka baru.

**Spec:** [`docs/superpowers/specs/2026-12-26-backup-google-sheets-design.md`](../specs/2026-12-26-backup-google-sheets-design.md)

## Global Constraints

- Arah hanya app → Sheets. Menyimpan transaksi tidak pernah menunggu atau gagal karena Google.
- Nama tab: `Semua transaksi`, `YYYY-MM`, `Diedit`, `Dihapus`.
- Kolom `Semua transaksi`: Waktu, Tipe, Keterangan, Nilai, Potongan, Keterangan potongan, ID, Dicatat. `Diedit` ditambah `Diedit pada`; `Dihapus` ditambah `Dihapus pada`.
- Waktu ditulis sebagai teks `YYYY-MM-DD HH:MM:SS` WIB (`timeutil.fmt_wib`). Nilai sebagai angka. Teks lewat `stringValue`, tidak pernah `formulaValue`.
- Total selalu dari `cashflow.money.total`. Batas bulan dan tahun memakai WIB.
- Jeda: 10 detik sejak perubahan terakhir, paling lama 60 detik. Ulang: 60 detik, digandakan sampai 3600 detik.
- Rem pengaman: lebih dari 10 transaksi hilang dari satu file, atau database kosong padahal file berisi.
- Hanya dua host: `oauth2.googleapis.com` dan `sheets.googleapis.com`, ditulis tetap di kode. Redirect tidak diikuti.
- Isi file kunci tidak pernah muncul di API, log, atau pesan error. Isi transaksi tidak masuk log.
- Tidak ada tabel, kolom, atau migrasi baru: `settings` dan `bot_state` saja.
- Teks untuk pemilik dalam Bahasa Indonesia. Tampilan memakai komponen yang sudah ada di `app.css`.
- Test tidak menyentuh internet: `httpx.MockTransport`, SQLite in-memory, `NOW` dari `tests/conftest.py`.
- Semua dikerjakan di branch `feat/backup-google-sheets`. Merge ke `main` hanya setelah pemilik setuju.

## Review Focus

1. Pemilik mengurutkan `Semua transaksi` di Sheets: urutan saja bukan perubahan, tidak ada baris masuk `Diedit` atau `Dihapus`. → Task 1
2. Transaksi 1 Januari 2027 00:30 WIB (masih 2026 di UTC): masuk file 2027. → Task 1
3. Link menunjuk file Excel yang dibuka di Google Drive, bukan Google Sheets asli: pesan yang menyuruh membuat spreadsheet baru, bukan error umum. → Task 2
4. File .json yang diunggah adalah kunci jenis lain (OAuth client): ditolak dengan penjelasan, kunci lama tetap dipakai. → Task 3
5. Laptop tidur atau offline berjam-jam: sinkron pulih sendiri, dan pemilik tidak dibanjiri pesan Telegram. → Task 4

## Struktur File

| File | Tanggung jawab |
|---|---|
| `cashflow/sheets/__init__.py` | Kosong |
| `cashflow/sheets/layout.py` | Baris, perbandingan, rem, dan isi permintaan `batchUpdate`. Tanpa jaringan dan database |
| `cashflow/sheets/google.py` | Token akun layanan, baca dan tulis Sheets, terjemahan error |
| `cashflow/sheets/config.py` | Kunci, link per tahun, pilihan otomatis, status per tahun |
| `cashflow/sheets/sync.py` | Proses latar: kapan, urutan, ulang, dan pesan Telegram |
| `cashflow/web/sheets_api.py` | REST untuk halaman Setting |
| `cashflow/web/static/sheets.js` | Bagian Backup ke Google Sheets di Setting |
| `cashflow/events.py`, `web/app.py`, `__main__.py`, `static/settings.{html,js}` | Sambungan |
| `docs/backup-google-sheets.md` | Panduan penyiapan dan pemulihan |

Urutan: Task 1 dulu. Task 2 dan 3 lalu boleh bersamaan, karena filenya terpisah. Setelah itu 4 → 5 → 6 → 7 → 8.

---

### Task 1: Perbandingan dan isi spreadsheet

`Tingkat: sulit · Model: opus` (angka, dan aturan supaya isi backup tidak hilang)

**Files:**
- Create: `cashflow/sheets/__init__.py`, `cashflow/sheets/layout.py`
- Test: `tests/test_sheets_layout.py`

**Interfaces:**
- Consumes: `models.Transaction`, `money.total`, `timeutil.fmt_wib`, `timeutil.wib_datetime`, `importer.open_file`, `importer.plan`.
- Produces:

```python
ALL, EDITED, DELETED = "Semua transaksi", "Diedit", "Dihapus"
LIMIT = 10
Cells = tuple                                  # 8 nilai sesuai kolom Semua transaksi

@dataclass(frozen=True)
class Row:
    year: int; month: int; cells: Cells; total: int; updated: str   # updated: teks waktu WIB
@dataclass(frozen=True)
class Tab:
    sheet_id: int; title: str; index: int; rows: int; header: tuple[str, ...]   # header: baris judul, () bila kosong
@dataclass
class Book:                                    # isi satu file saat dibaca
    tabs: list[Tab]; old: list[Cells]          # old: baris Semua transaksi, tanpa judul dan baris kosong
@dataclass
class Diff:
    edited: list[tuple[Cells, str]]            # isi lama, waktu diedit
    deleted: list[Cells]
    moved_out: bool                            # ada yang pindah ke tahun lain
class LayoutProblem(ValueError): ...           # pesannya untuk pemilik

def to_rows(transactions) -> list[Row]         # terlama dulu: occurred_ts, id
def fingerprint(rows: list[Row]) -> str        # sha256; sama bila isinya sama
def header_row(title: str) -> int              # 1 untuk ALL, EDITED, DELETED; 5 untuk tab bulan
def expected_header(title: str) -> tuple[str, ...] | None   # None: bukan tab app
def check(year: int, book: Book) -> None       # LayoutProblem bila tab bentrok atau berisi tahun lain
def compare(year: int, old: list[Cells], db: list[Row]) -> Diff   # db: SEMUA tahun
def needs_approval(diff: Diff, old: list[Cells], db: list[Row]) -> bool
def requests(year: int, book: Book, db: list[Row], diff: Diff, now: str, months: set[int] | None) -> list[dict]
```

`months=None` menulis semua bulan. Hasil `requests` adalah isi `requests` untuk satu panggilan `spreadsheets.batchUpdate`.

- [ ] **Step 1: Test perbandingan.** Buat fungsi bantu `tx(id, desc, amount, **ubah) -> Transaction` dan `cells(t)`.

```python
def test_order_alone_is_not_a_change():
    db = to_rows([tx(1, "Kopi", 5000), tx(2, "Makan", 20000), tx(3, "Gaji", 8_000_000, tx_type="in")])
    d = compare(2026, [r.cells for r in reversed(db)], db)
    assert (d.edited, d.deleted, d.moved_out) == ([], [], False)

def test_edited_row_keeps_its_old_content():
    old, new = tx(1, "Kopi", 5000), tx(1, "Kopi", 7000, updated_ts=NOW + 60)
    d = compare(2026, [cells(old)], to_rows([new]))
    assert d.edited == [(cells(old), fmt_wib(NOW + 60))] and d.deleted == []

def test_deleted_twin_is_still_reported():          # dua transaksi yang persis sama, satu dihapus
    a, b = tx(1, "Parkir", 2000), tx(2, "Parkir", 2000)
    assert compare(2026, [cells(a), cells(b)], to_rows([a])).deleted == [cells(b)]

def test_restored_by_import_is_not_deleted():       # ID dan Dicatat baru, isi sama
    d = compare(2026, [cells(tx(1, "Kopi", 5000))], to_rows([tx(9, "Kopi", 5000, created_ts=NOW + 99)]))
    assert d.deleted == [] and d.edited == []

def test_moving_to_another_year_is_an_edit():
    old, new = tx(1, "Kopi", 5000), tx(1, "Kopi", 5000, occurred_ts=wib_ts(datetime(2027, 1, 1, 0, 30)))
    d = compare(2026, [cells(old)], to_rows([new]))
    assert len(d.edited) == 1 and d.deleted == [] and d.moved_out

def test_new_year_follows_wib():
    r = to_rows([tx(1, "Kembang api", 50000, occurred_ts=wib_ts(datetime(2027, 1, 1, 0, 30)))])[0]
    assert (r.year, r.month) == (2027, 1)

@pytest.mark.parametrize("gone, left, stop", [(10, 5, False), (11, 5, True), (1, 0, True), (0, 0, False)])
def test_brake(gone, left, stop): ...               # needs_approval == stop
```

Tambahkan juga: angka dari Google berbentuk `75000.0` sama dengan `75000`; sel kosong di ujung baris yang tidak dikirim Google sama dengan kosong; baris dengan ID yang bukan angka masuk `deleted`, tidak membuat error; menyimpan ulang tanpa perubahan isi (hanya `updated_ts` berbeda) bukan edit.

- [ ] **Step 2: Test isi dan pemulihan.** Buat `apply(book_state, requests)` kecil di file test yang menjalankan `addSheet`, `updateSheetProperties`, `updateCells`, dan `appendCells` pada kamus di memori; `addProtectedRange` dicatat saja. Task 4 memakainya lagi, jadi taruh di `tests/sheets_fake.py`.
  - File kosong: urutan tab `Semua transaksi`, `2026-12`, `2026-11`, `Diedit`, `Dihapus`; semua tab app punya `addProtectedRange` dengan `warningOnly: True`.
  - Tab bulan: baris 1 sampai 3 Masuk, Keluar, Sisa; baris 5 judul Waktu, Tipe, Keterangan, Nilai, Potongan, Keterangan potongan, Total. Contoh dari spec menghasilkan 8000000, 77500, 7922500.
  - Data menyusut dari 5 menjadi 2 baris: tidak ada sisa baris lama. Bulan yang kosong: tab tetap ada, angka 0, tabel kosong.
  - `months={12}`: tab bulan lain tidak ditulis, kecuali tabnya belum ada padahal bulan itu punya transaksi. `Diedit` dan `Dihapus` hanya bertambah lewat `appendCells`.
  - Tab lain milik pemilik dan kolom di kanan kolom app tidak pernah muncul di permintaan.
  - Keterangan `=1+1`, `+62`, dan `'kutip` tertulis sebagai `stringValue`.
  - `check` menolak: tab `Semua transaksi` dengan judul lain; baris bertahun 2025 di file 2026 (pesan memuat "tertukar").
  - Bolak-balik: hasil `apply` ditulis ke .xlsx dengan openpyxl, dibaca `importer.open_file` (tab 0 terpilih), diimpor ke database kosong; `fingerprint` tanpa ID dan Dicatat sama dengan asal, termasuk transaksi kembar dan keterangan `=1+1`.
- [ ] **Step 3:** Jalankan `.venv/bin/pytest tests/test_sheets_layout.py -q`. Harus gagal karena modulnya belum ada.
- [ ] **Step 4: Tulis `layout.py`.** Aturan yang tidak terlihat dari test:
  - Pencocokan dua tahap: pertama (ID, Dicatat); sisanya dengan `Counter` atas (tipe, waktu, keterangan, nilai) dari baris database yang belum terpakai di tahap pertama.
  - Teks dibersihkan dengan `importer._plain` sebelum ditulis dan dibandingkan. Jadikan fungsi itu publik (`importer.plain`) dan sesuaikan pemakainya.
  - `updateCells` memakai `range` dari kolom 0 sampai kolom terakhir app tanpa `endRowIndex`, dengan `fields: "userEnteredValue"`, sehingga baris sisa ikut kosong. Sebelumnya `updateSheetProperties` menaikkan `rowCount` bila kurang.
  - `sheetId` tab baru ditentukan sendiri (angka terkecil yang belum dipakai), supaya tab bisa dibuat dan diisi dalam satu permintaan.
  - `Semua transaksi` selalu dipindah ke index 0.
- [ ] **Step 5:** Jalankan lagi test itu, lalu seluruh `.venv/bin/pytest -q`. Semua lulus.
- [ ] **Step 6:** Commit `feat: perbandingan dan isi backup Google Sheets`.

---

### Task 2: Klien Google Sheets

`Tingkat: sedang · Model: sonnet`

**Files:**
- Create: `cashflow/sheets/google.py`
- Test: `tests/test_sheets_google.py`

**Interfaces:**
- Consumes: dari Task 1 `Book`, `Tab`, `ALL`, `header_row(title)`, `expected_header(title)`.
- Produces:

```python
class SheetsError(Exception):
    message: str; transient: bool; retry_after: int = 0
class Sheets:
    def __init__(self, email: str, private_key: str, http: httpx.AsyncClient | None = None, now=time.time)
    async def read(self, sheet_id: str) -> Book
    async def write(self, sheet_id: str, requests: list[dict]) -> None
    async def aclose(self) -> None
```

- [ ] **Step 1:** Cek di dokumentasi resmi Google: alur JWT akun layanan, `spreadsheets.get` dengan `fields`, `values.batchGet`, `batchUpdate`, dan bentuk error. Bila berbeda dari rencana ini, ikuti dokumentasi dan laporkan.
- [ ] **Step 2: Test** dengan `httpx.MockTransport` dan kunci RSA yang dibuat di test:
  - JWT: tanda tangan RS256 sah, `aud` `https://oauth2.googleapis.com/token`, scope `https://www.googleapis.com/auth/spreadsheets`, masa berlaku 3600 detik. Token dipakai ulang sampai 60 detik sebelum habis. Balasan 401 dari Sheets meminta token baru sekali.
  - `read`: satu panggilan metadata, lalu satu `values.batchGet` dengan `valueRenderOption=UNFORMATTED_VALUE`, hanya untuk tab app yang ada. File tanpa tab app tidak memanggil `batchGet`. Baris kosong dilewati.
  - `write`: satu POST `:batchUpdate`; daftar kosong tidak memanggil apa pun.
  - `repr(Sheets(...))` dan `str(SheetsError)` tidak memuat kunci atau token.

| Balasan | transient | Pesan memuat |
|---|---|---|
| token 400/401 `invalid_grant` | tidak | "File kunci ditolak Google" |
| 403 dengan `SERVICE_DISABLED` | tidak | "Google Sheets API belum diaktifkan" |
| 403 lain | tidak | "Bagikan spreadsheet" dan email akun layanan |
| 404 | tidak | "Spreadsheet tidak ditemukan" |
| 400 `FAILED_PRECONDITION` | tidak | "file Excel" dan "buat spreadsheet baru" |
| 400 lain | tidak | "Google menolak" |
| 429 | ya, `retry_after` dari header | "membatasi" |
| 5xx, timeout, koneksi putus | ya | "Google sedang tidak bisa dihubungi" |

- [ ] **Step 3:** Jalankan test, pastikan gagal. Tulis `google.py`. Batas waktu: 60 detik untuk baca, 120 detik untuk tulis; `follow_redirects=False`. Penandatanganan memakai `cryptography` (`load_pem_private_key`, PKCS1v15, SHA256).
- [ ] **Step 4:** `.venv/bin/pytest tests/test_sheets_google.py -q` lulus.
- [ ] **Step 5:** Commit `feat: klien Google Sheets dengan akun layanan`.

---

### Task 3: Kunci, link, dan status

`Tingkat: sedang · Model: sonnet`

**Files:**
- Create: `cashflow/sheets/config.py`
- Test: `tests/test_sheets_config.py`

**Interfaces:**
- Consumes: `secret_box`, `models.Setting`, `settings_store.get_state`, `set_state`.
- Produces:

```python
@dataclass
class Config:
    email: str = ""; private_key: str = ""; key_unreadable: bool = False
    auto: bool = True
    links: dict[int, str] = field(default_factory=dict)      # tahun -> ID spreadsheet
@dataclass
class YearState:                                             # disimpan di bot_state "sheets:<tahun>"
    ok_ts: int | None = None; how: str | None = None         # "auto" | "manual"
    count: int = 0; synced: str = ""                         # fingerprint tahun saat berhasil
    months: dict[str, str] = field(default_factory=dict)     # "12" -> fingerprint bulan
    problem: str = ""; since: int | None = None              # sejak kapan bermasalah
    missing: int = 0                                         # >0: rem pengaman, jumlah yang akan hilang
    told: bool = False                                       # pemilik sudah dikabari

def load(s) -> Config
def save(s, changes: dict) -> Config     # kunci: "key" (teks isi .json), "auto", "links" ({"2026": link atau ""})
def load_state(s, year: int) -> YearState
def save_state(s, year: int, st: YearState) -> None
def link_url(sheet_id: str) -> str       # https://docs.google.com/spreadsheets/d/<id>/edit
```

`settings`: `sheets_key` (terenkripsi, hanya `client_email` dan `private_key`), `sheets_auto`, `sheets_links`.

- [ ] **Step 1: Test:**
  - Simpan lalu baca. Isi `sheets_key` di database tidak memuat email maupun kunci. `secret.key` hilang: `key_unreadable` benar, bukan error.
  - Link yang diterima: `https://docs.google.com/spreadsheets/d/<id>/edit#gid=0`, `.../spreadsheets/u/1/d/<id>/edit`, dengan spasi di ujung. Ditolak: host lain, `http://`, link publikasi `/d/e/...`, teks biasa. ID: `[A-Za-z0-9_-]{20,100}`.
  - ID yang sama untuk dua tahun ditolak dengan menyebut kedua tahun. Menukar link dua tahun dalam satu simpan diterima. Tahun di luar 2000 sampai 2099 ditolak.
  - Link kosong menghapus. Link tahun itu berubah: `YearState`-nya kembali kosong. Link sama: tidak berubah.
  - Kunci: bukan JSON, lebih dari 20.000 karakter, `type` bukan `service_account`, atau `private_key` tidak bisa dibuka ditolak. Untuk JSON berisi `installed` atau `web`, pesannya memuat "akun layanan". Setelah ditolak, kunci lama tetap ada. Pesan error tidak memuat isi file.
  - Satu isian salah: tidak ada yang tersimpan. Pesan memakai format `<isian>: <alasan>`, dengan isian `key`, `auto`, atau `links.<tahun>`.
- [ ] **Step 2:** Jalankan test, pastikan gagal. Tulis `config.py` mengikuti pola `settings_store.save_settings`.
- [ ] **Step 3:** `.venv/bin/pytest tests/test_sheets_config.py -q` lulus.
- [ ] **Step 4:** Commit `feat: simpan kunci dan link Google Sheets per tahun`.

---

### Task 4: Proses sinkron

`Tingkat: sulit · Model: opus` (waktu, percobaan ulang, dan perubahan yang datang bersamaan)

**Files:**
- Create: `cashflow/sheets/sync.py`
- Modify: `cashflow/events.py` (`watch`), `cashflow/web/app.py` (`create_app`, lifespan), `cashflow/__main__.py` (`build_app`)
- Test: `tests/test_sheets_sync.py`, tambahan di `tests/test_ws.py`

**Interfaces:**
- Consumes: Task 1, 2, 3; `db.run_db`; `bot.telegram.Telegram.send(chat_id, text)`; `settings_store.load_settings`.
- Produces:

```python
class SheetSync:
    on_change = None                                  # dipanggil tanpa argumen saat status berubah
    def __init__(self, session_factory, make_client=Sheets, make_telegram=Telegram, clock=time.time, sleep=asyncio.sleep)
    running: bool
    async def start(self) -> None
    async def stop(self) -> None
    def changed(self) -> None                         # aman dari thread mana pun, tanpa menunggu
    def request(self, approve: dict[int, int]) -> None   # tombol: sinkron penuh; approve: tahun -> jumlah yang disetujui
    async def sync(self, how: str, approve: dict[int, int] = {}) -> None   # satu putaran, dipanggil langsung di test
def overview(s, now: int) -> list[dict]               # dipakai API, lihat Task 5
```

- `events.watch(session_factory, hub, after=None)`: `after()` dipanggil setelah commit yang mengubah transaksi.
- `create_app(session_factory, env, poller=None, sheets=None)`; disimpan di `app.state.sheets`; `sheets.on_change` mengirim `hub.publish("sheets")`.

Satu putaran `sync`:
1. Ambil semua transaksi, `Config`, dan `YearState` dalam satu `run_db`.
2. Pilih tahun yang punya link. `auto`: hanya yang fingerprint-nya berbeda dari `synced`. `manual`: semuanya.
3. Baca dan bandingkan tiap file. File dengan `moved_out` ditulis paling akhir.
4. `needs_approval` dan `len(deleted) > approve.get(tahun, 0)`: isi `missing` dan `problem`, tanpa menulis.
5. Tulis; bila berhasil, simpan `ok_ts`, `how`, `count`, `synced`, `months`, dan kosongkan `problem`, `since`, `missing`, `told`. `synced` dihitung dari data yang diambil di langkah 1, jadi perubahan di tengah jalan tetap terlihat sebagai belum tersinkron.
6. Error satu tahun dicatat di tahun itu; tahun lain tetap jalan.

- [ ] **Step 1: Test satu putaran**, memakai `tests/sheets_fake.py` sebagai klien:
  - Tambah, ubah, hapus, pindah bulan, dan impor 300 baris menghasilkan isi yang benar.
  - Transaksi diubah: isi lama masuk `Diedit` tepat satu kali, juga setelah sinkron berikutnya.
  - Tulisan berhasil tetapi balasannya hilang (klien tiruan menulis lalu melempar `SheetsError(transient=True)`): percobaan ulang tidak menggandakan `Diedit` dan `Dihapus`.
  - Pindah tahun: file tujuan ditulis lebih dulu. Tujuan tanpa link: file lama tetap diperbarui.
  - Satu file gagal, file lain berhasil. Tahun yang tidak berubah tidak menghubungi Google di mode otomatis.
  - Rem: 11 hilang tidak menulis apa pun; `approve={2026: 11}` menulis; `approve={2026: 11}` saat sudah 12 tetap berhenti.
  - Transaksi baru di tengah putaran: `synced` berbeda dari fingerprint terbaru.
- [ ] **Step 2: Test putaran latar** dengan `clock` dan `sleep` tiruan:
  - Tiga perubahan beruntun menghasilkan satu sinkron. Perubahan terus-menerus tetap disinkronkan paling lama setelah 60 detik.
  - Mode manual: perubahan dan start tidak pernah memanggil klien; `request` memanggil sekali dan kegagalannya tidak diulang.
  - Mode otomatis: start menyinkronkan yang tertunda. Error sementara diulang setelah 60, 120, 240 detik dan seterusnya sampai 3600, atau `retry_after` bila lebih lama. Error tetap tidak diulang sampai ada perubahan, simpan setting, atau tombol.
  - Offline 30 jam lalu pulih: satu pesan Telegram setelah 24 jam, lalu sinkron berhasil dan `told` kosong lagi. Rem pengaman langsung mengirim satu pesan. App dinyalakan ulang: pesan tidak dikirim lagi.
  - Transaksi pertama di tahun berjalan yang belum punya link: satu pesan. Tahun lampau tanpa link: tidak ada pesan, cukup tampil di Setting. Kunci belum diisi, atau belum ada satu pun link: tidak ada pesan.
  - Mode manual: tidak pernah mengirim pesan Telegram.
  - Bot mati atau chat ID kosong: tidak mengirim, `told` tetap salah. Telegram gagal: sinkron tidak terganggu.
  - Database putus di tengah putaran tidak menghentikan prosesnya. `stop()` selesai walaupun sedang menunggu Google.
  - Di `test_ws.py`: `after` dipanggil sesudah commit dan tidak dipanggil sesudah rollback.
- [ ] **Step 3:** Jalankan test, pastikan gagal. Tulis `sync.py` dan sambungannya. Putaran latar bangun paling lama tiap 3600 detik untuk memeriksa pesan 24 jam. `changed()` memakai `loop.call_soon_threadsafe` dan diam bila belum `start`.
- [ ] **Step 4:** `.venv/bin/pytest -q` lulus seluruhnya.
- [ ] **Step 5:** Commit `feat: sinkron transaksi ke Google Sheets di latar belakang`.
- [ ] **Step 6:** Review terpisah dengan model `opus` atas Task 1 dan 4 bersama-sama. Pertanyaan utamanya: adakah urutan kejadian yang membuat isi backup hilang atau berganda?

---

### Task 5: API Setting

`Tingkat: sedang · Model: sonnet`

**Files:**
- Create: `cashflow/web/sheets_api.py`
- Modify: `cashflow/web/app.py` (daftarkan router)
- Test: `tests/test_sheets_api.py`

**Interfaces:**
- Consumes: `config.load`, `config.save`, `config.link_url`, `sync.overview`, `app.state.sheets`; `web.api.authed`, `web.api.mutating`.
- Produces:

```
GET  /api/sheets       -> {"email", "key_set", "key_unreadable", "auto", "running", "years": [...]}
PUT  /api/sheets       <- {"key"?, "auto"?, "links"?}      -> sama dengan GET; 422 "<isian>: <alasan>"
POST /api/sheets/sync  <- {"approve": {"2026": 12}}?       -> 202 {"ok": true}; 409 bila kunci atau semua link belum ada
```

Satu tahun: `{"year", "link", "count", "state", "message", "missing", "last": {"at", "how", "count"} | null}`. `state`: `no_link`, `blocked`, `error`, `pending`, `ok`, diperiksa dalam urutan itu. `at` berformat `YYYY-MM-DDTHH:MM` WIB. `count` adalah jumlah transaksi di app sekarang; `last.count` jumlah saat sinkron terakhir. Daftarnya: tahun berjalan, tahun yang punya transaksi, dan tahun yang punya link, terbaru di atas.

- [ ] **Step 1: Test:** semua alamat butuh login dan yang mengubah butuh Origin sah; isi file kunci tidak ada di balasan mana pun, termasuk 422; kelima `state`; tahun berjalan tampil walaupun kosong; `PUT` yang berhasil memanggil `sheets.changed()`; `POST` meneruskan `approve` sebagai `{2026: 12}`; `approve` yang bukan angka ditolak 422; `sheets=None` menjawab `GET` dan memberi 409 untuk `POST`.
- [ ] **Step 2:** Jalankan test, pastikan gagal. Tulis `sheets_api.py`. `POST` tidak menunggu sinkron selesai.
- [ ] **Step 3:** `.venv/bin/pytest tests/test_sheets_api.py -q` lulus.
- [ ] **Step 4:** Commit `feat: API backup Google Sheets`.

---

### Task 6: Bagian di halaman Setting

`Tingkat: sedang · Model: sonnet`

**Files:**
- Create: `cashflow/web/static/sheets.js`
- Modify: `cashflow/web/static/settings.html` (setelah `#import-box`), `cashflow/web/static/settings.js` (panggil saat muat dan saat kabar `sheets` atau `transactions`), `cashflow/web/static/app.css` bila perlu
- Test: `tests/test_pages.py`

**Interfaces:**
- Consumes: API Task 5; `api`, `busy`, `el`, `errorText`, `live` dari `shell.js`; `dropzone` dari `dropzone.js`.
- Produces: `export function initSheets()` dan `export async function refreshSheets()`; elemen `#sheets-box` (`<details class="section">`), `#sheets-form`.

- [ ] **Step 1: Test** di `test_pages.py`, mengikuti test form yang ada: halaman memuat `sheets-box` dan `sheets-form`; `sheets.js` tidak memakai `innerHTML`.
- [ ] **Step 2: Buat tampilannya** sesuai sketsa spec bagian 6. Teks yang ditetapkan:
  - Judul: `Backup ke Google Sheets`. Sampingnya: `Belum diatur`, `Otomatis · Sinkron terakhir <waktu>`, `Manual · Sinkron terakhir <waktu>`, `Belum pernah` sebagai waktunya, atau `Bermasalah`.
  - Status tahun: `Belum ada link · 380 transaksi belum di-backup`; `Ada perubahan yang belum disinkronkan`; `Belum pernah`; `<waktu> (otomatis|manual) · 412 transaksi`. Bila `error`, alasannya tampil bersama waktu berhasil terakhir.
  - `blocked`: `12 transaksi di Sheets sudah tidak ada di app. Sinkron dihentikan supaya bisa Anda periksa dulu.` dengan tombol `Tetap sinkronkan`, yang mengirim jumlah yang ditampilkan.
  - Tombol: `Simpan`, `Sinkronkan sekarang` (menjadi `Menyinkronkan…` selama `running`), `Salin`, `Buka`.
- [ ] **Step 3:** Isian yang sedang diketik tidak tertimpa saat kabar baru datang. Tautan `Buka` memakai `target="_blank"` dan `rel="noopener"`.
- [ ] **Step 4:** Jalankan app, lalu periksa di browser pada lebar desktop dan 375 px: belum diatur, link salah, bermasalah, rem pengaman, dan sedang berjalan. Konsol tanpa error.
- [ ] **Step 5:** `.venv/bin/pytest -q` lulus. Commit `feat: bagian Backup ke Google Sheets di Setting`.

---

### Task 7: Panduan dan catatan

`Tingkat: gampang · Model: haiku`

**Files:**
- Create: `docs/backup-google-sheets.md`
- Modify: `README.md`, `docs/CHANGELOG.md`, `docs/RENCANA.md`, `docs/deploy-vps.md`, `docs/deploy-vps-existing.md`, `docs/superpowers/specs/2026-12-25-cashflow-design.md`

- [ ] **Step 1:** Tulis panduan: buat proyek Google Cloud dengan akun Google pribadi, aktifkan Google Sheets API, buat akun layanan tanpa peran, buat kunci JSON, unggah di Setting, buat spreadsheet kosong, bagikan sebagai Editor, isi link, lalu tekan Sinkronkan sekarang. Tambahkan: yang dilakukan setiap awal tahun, arti tiap pesan error dari Task 2, cara memulihkan data (spec bagian 8), cara mencabut kunci, dan peringatan untuk menghapus file kunci dari folder Downloads dan tidak memasukkannya ke git. Nama menu dicek ke dokumentasi Google.
- [ ] **Step 2:** Kedua panduan VPS: matikan Sinkron otomatis di lokal sebelum menyalakannya di VPS. `RENCANA.md` nomor 1: transaksi sudah punya salinan di Google Sheets, backup penuh tetap perlu. Spec awal: butir "Sinkron ke Google Spreadsheet" diberi tautan ke spec baru.
- [ ] **Step 3:** Satu baris di changelog, kelompok Fitur, Deploy: belum. `.venv/bin/pytest tests/test_deploy_docs.py -q` lulus.
- [ ] **Step 4:** Commit `docs: panduan backup Google Sheets`.

---

### Task 8: Percobaan nyata bersama pemilik

`Tingkat: sedang · Model: sesi utama`

- [ ] **Step 1:** Backup database lokal: `.venv/bin/python scripts/db.py backup --full-only --out data/backups`.
- [ ] **Step 2:** Pemilik mengikuti panduan, mengunggah file kunci, dan mengisi link sendiri. Bagian panduan yang membingungkan langsung diperbaiki.
- [ ] **Step 3:** Periksa bersama: sinkron pertama, tambah, ubah, dan hapus satu transaksi percobaan, mode manual, lalu mode otomatis. Cocokkan Masuk, Keluar, dan Sisa satu bulan dengan halaman Resume.
- [ ] **Step 4:** Pemilik mengunduh .xlsx dari Google. Pratinjau impornya harus menunjukkan semua transaksi sudah tercatat, 0 yang siap diimpor, dan 0 baris bermasalah. Impor tidak dijalankan.
- [ ] **Step 5:** Jalankan `.venv/bin/pytest`, perbarui status spec, plan, dan tabel README, lalu minta persetujuan merge. Tanyakan juga apakah app sudah di VPS atau masih di lokal.
