# Folder database

| Folder | Isi | Masuk git? |
|---|---|---|
| `init/` `<waktu>_schema.sql` | struktur tabel saja, tanpa data | ya |
| `init/` `<waktu>_full.sql.gz` | struktur dan isi database lokal, untuk pemasangan pertama di VPS | **tidak pernah** |
| `update/` `<waktu>_<nama>.sql` | perubahan setelah init: tabel, kolom, atau data | ya |

`<waktu>` adalah `YYYY-MM-DD_HHMM` (WIB), misalnya `2026-12-25_0918`. Urutan nama file sama dengan urutan waktunya, jadi yang paling bawah selalu yang terbaru.

**Repo ini harus private**, dan file `_full` tetap tidak boleh masuk git: isinya semua transaksi keuangan, hash password login, chat ID, serta token Telegram dan API key AI (terenkripsi). Kirim ke VPS lewat `scp`. Sesi login tidak ikut di-dump.

## Kunci enkripsi

Token bot dan API key di database dienkripsi dengan `data/secret.key`. File itu tidak ada di dalam dump dan tidak masuk git. Backup terpisah dari dump database. Tanpa file yang sama, keduanya harus diisi ulang di halaman Setting; data lain tetap terbaca.

## Backup awal dari Mac

```bash
.venv/bin/python scripts/db.py backup
```

Jalankan lagi tepat sebelum deploy pertama supaya isinya terbaru. Setelah VPS dipakai, data VPS yang utama: jangan mengimpor `_full` lagi ke sana, karena file itu menghapus tabel yang ada.

## Mengembalikan backup

```bash
.venv/bin/python scripts/db.py restore data/backups/<file>_full.sql.gz         # hanya menampilkan rencana
.venv/bin/python scripts/db.py restore data/backups/<file>_full.sql.gz --yes   # aplikasi harus mati
```

Isi database sekarang disimpan dulu di `data/backups/`. Detail: [deploy-local.md](../docs/deploy-local.md), Tahap 11.

## Mencatat perubahan

Wajib setelah aplikasi berjalan di VPS. Selama masih di lokal, file di `update/` tidak perlu dibuat: hasil perubahannya sudah ikut di backup penuh yang dipakai untuk pemasangan pertama. Perubahan struktur tetap butuh migrasi Alembic.

**Struktur (tabel, kolom, indeks):** buat migrasi Alembic di `migrations/versions/` seperti biasa, lalu buat catatannya. SQL-nya diambil dari migrasi itu:

```bash
.venv/bin/python scripts/db.py new tambah_kolom_x --revision 0004
```

**Data (koreksi atau isi baru):** buat file, lalu tulis `INSERT`, `UPDATE`, atau `DELETE` di dalamnya. Jangan menulis rahasia atau transaksi pribadi, karena file ini masuk git.

```bash
.venv/bin/python scripts/db.py new koreksi_data
```

File yang sudah di-push tidak diubah lagi. Bila ada yang salah, buat file baru.

## Menjalankan perubahan (lokal dan VPS)

```bash
.venv/bin/python scripts/db.py status   # yang TERTUNDA
.venv/bin/python scripts/db.py apply    # jalankan dari yang terlama
```

- Setiap file dijalankan sekali dan dicatat di tabel `db_updates`.
- File struktur dijalankan lewat Alembic, jadi aman walau aplikasi sudah menjalankan migrasinya saat start. Jangan mengimpor file itu langsung dengan `mysql`.
- File data berjalan dalam satu transaksi: bila satu baris gagal, seluruh file dibatalkan dan proses berhenti. Perintah struktur (`ALTER`, `CREATE`, `DROP`, ...) di file data ditolak.
