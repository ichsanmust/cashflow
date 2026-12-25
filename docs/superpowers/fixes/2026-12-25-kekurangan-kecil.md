# Lima kekurangan kecil versi pertama

Status: Diperbaiki (2026-12-25, commit `3b26c97`); aktif di lokal setelah aplikasi dinyalakan ulang, VPS belum

Kelimanya sudah diketahui saat versi pertama selesai (daftar di akhir [plan](../plans/2026-12-25-cashflow.md)), ditemukan lewat review kode, bukan dari kejadian saat dipakai. Data yang sudah tersimpan tidak terpengaruh.

## 1. MySQL menggantung ikut menahan web dan bot

- **Gejala:** bila MySQL menerima sambungan tetapi tidak menjawab, semua halaman dan bot ikut diam tanpa batas waktu.
- **Akar masalah:** query sinkron dijalankan langsung di event loop yang dipakai bersama oleh web dan bot, dan koneksi MySQL tidak punya batas waktu.
- **Perbaikan:** `cashflow/db.py` memberi batas 5 detik untuk menyambung, 10 detik untuk membaca dan menulis, dan `run_db` menjalankan query dari kode async di thread terpisah. Endpoint tanpa `await` menjadi `def` biasa (`web/api.py`, `web/ledger_api.py`). Bot, pembaca gambar, dan pencatat token memakai `run_db` (`bot/handler.py`, `bot/poller.py`, `ai/connections.py`, `ai/usage.py`, `web/receipt_api.py`). Database yang mati dijawab 503 dengan pesan jelas (`web/app.py`).

## 2. Jumlah barang di ketikan bot dikira uang

- **Gejala:** `keluar 500rb bayar admin 100 orang` mendapat admin Rp 100, dan `keluar 25000 500 gram gula` ditolak.
- **Akar masalah:** angka tiga digit setelah kata "admin" atau di awal keterangan selalu dianggap nominal.
- **Perbaikan:** `cashflow/bot/text_input.py` tidak menganggap angka sebelum "orang" atau "persen" sebagai admin atau potongan, dan menerima jumlah barang (gram, kg, lembar, dan sejenisnya) di awal keterangan bila nominalnya minimal Rp 10.000. Nominal yang terpotong spasi, seperti `keluar 25 000 kopi` dan `keluar 1250 000 paket`, tetap ditolak.

## 3. Isian form hilang bila login habis

- **Gejala:** login habis saat form Tambah atau Ubah terbuka, halaman pindah ke login, dan isian hilang.
- **Akar masalah:** isian hanya ada di halaman yang ditinggalkan.
- **Perbaikan:** `web/static/transactions.js` menyimpan isian di `sessionStorage` tab itu dan mengembalikannya setelah login. Isian dihapus saat disimpan, dibatalkan, atau logout, dan diabaikan setelah 24 jam. Gambarnya tidak ikut disimpan. Setelah login, pemilik kembali ke halaman yang tadi dibuka (`shell.js`, `login.js`).

## 4. Kartu Telegram menampilkan isi lama

- **Gejala:** bila Telegram menolak pembaruan kartu lima kali, kartu tetap menampilkan nilai lama walaupun database sudah berubah.
- **Akar masalah:** pesan yang gagal dilewati tanpa mencatat bahwa kartunya ketinggalan.
- **Perbaikan:** draf ditandai lewat `drafts.redraw`, lalu pembaca gambar menampilkan ulang kartunya setelah Telegram pulih (`bot/handler.py`). Satu kartu dikirim bergantian, jadi isi lama tidak bisa tiba setelah isi baru. Kartu yang terus ditolak Telegram tidak menahan gambar atau perintah lain.

## 5. Beberapa file impor menumpuk di memori

- **Gejala:** beberapa pratinjau impor yang dikirim bersamaan masing-masing memegang isi filenya sambil menunggu giliran.
- **Akar masalah:** isi file diterima sebelum giliran diambil.
- **Perbaikan:** giliran diambil dulu, baru file diterima (`web/import_api.py`). Kiriman yang macet dilepas setelah 120 detik.

## Dampak

Tidak ada perubahan struktur database, `.env`, atau Setting. Aplikasi perlu dinyalakan ulang.

## Verifikasi

- Semua 731 test lulus. Test baru: `tests/test_db_down.py` (server yang menerima sambungan tetapi tidak menjawab: halaman lain tetap terbuka, lalu 503), serta tambahan di `test_handler.py`, `test_text_input.py`, dan `test_import_api.py`.
- Form dicoba di browser dengan data contoh: login habis saat menyimpan, login lagi, isian kembali, lalu tersimpan. Batal menghapus isian, dan sisa isian dari struk sebelumnya tetap dibersihkan saat file baru dipilih.
- Review terpisah menemukan nominal terpotong yang lolos, potongan asli yang hilang, dan urutan kartu yang bisa tertukar; ketiganya sudah diperbaiki dan punya test.
- Belum dicoba: MySQL asli yang menggantung, dan gangguan Telegram sungguhan.

## Rollback

`git revert` commit perbaikan ini, lalu nyalakan ulang aplikasi. Database tidak perlu diubah.

## Pelajaran

- Dalam satu proses dengan satu event loop, setiap query dari kode async lewat `run_db`, dan setiap koneksi keluar punya batas waktu.
- Status "isi berubah, tampilan belum" perlu dicatat di database supaya bisa dikejar lagi.
