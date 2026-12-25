# Aturan kerja di repo ini

## Branch dulu, merge setelah disetujui
- Setiap perbaikan atau penambahan dikerjakan di branch baru (`fix/...`, `feat/...`, `docs/...`), dibuat sebelum edit pertama. Jangan commit langsung ke `main`.
- Commit dan push di branch itu, tunjukkan hasilnya, lalu tunggu persetujuan pemilik repo.
- Merge ke `main` dan push `main` hanya setelah pemilik repo bilang oke. Permintaan "commit dan push" berarti di branch, bukan merge ke `main`.

## Changelog dan catatan bug fix
- Setiap perubahan dicatat satu baris di [`docs/CHANGELOG.md`](docs/CHANGELOG.md), terbaru di atas, dalam Bahasa Indonesia, di kelompok Perbaikan bug, Fitur, atau Dokumen, mengikuti format di bagian atas file itu.
- Setiap bug yang memengaruhi perilaku aplikasi juga dapat file `docs/superpowers/fixes/YYYY-MM-DD-<topik>.md` (contoh: `2026-12-15-rr-rounding.md`): status, gejala dengan bukti, akar masalah, perbaikan dengan file, dampak, verifikasi, rollback, pelajaran. Baris changelog menautkan ke file itu, dan bug ditambahkan ke tabel di `docs/superpowers/README.md`.
- Semua ditulis di branch yang sama dengan perubahannya. Setelah perubahan aktif di lokal atau VPS, perbarui status di file `fixes/`, di tabel README, dan kolom Deploy di changelog.

## Status spec, plan, dan bug fix
- Setiap file di `docs/superpowers/specs/`, `plans/`, dan `fixes/` punya baris `Status:` di bagian atas. Pilihan status dan artinya ada di [`docs/superpowers/README.md`](docs/superpowers/README.md).
- Setiap kali status berubah (spec disetujui, eksekusi plan mulai, selesai, atau batal), perbarui baris `Status:` di file itu dan baris yang sama di tabel `docs/superpowers/README.md`. Spec, plan, atau bug fix baru langsung ditambahkan ke tabelnya.
- Saat Selesai, tulis tanggal dan rentang commit-nya.

## Model per task (hemat token)
- Saat menulis plan, setiap task diberi label `Tingkat: gampang|sedang|sulit · Model: haiku|sonnet|opus`. Pemilik repo boleh mengoreksi label sebelum eksekusi.
- Gampang → `haiku`: dokumen, rename, tambah field setting, test sederhana, perubahan tampilan kecil.
- Sedang → `sonnet`: fitur dengan langkah jelas di plan (endpoint API, halaman web, notifikasi).
- Sulit → `opus`: `money.py`, `ledger.py`, `drafts.py`, `ai/receipt.py`, `bot/handler.py`, `bot/poller.py`, `importer.py` (perhitungan total dan resume, prompt dan validasi hasil baca AI, alur draf dan tap ganda, polling Telegram, impor data lama), serta debugging yang penyebabnya belum jelas. Bagian angka dan perhitungan selalu `opus`.
- Review hasil task: `sonnet`; untuk task sulit, `opus`. Task gampang tidak perlu subagent reviewer: sesi utama cukup memeriksa diff dan menjalankan pytest.
- Subagent dijalankan dengan model sesuai label. Task yang tidak saling bergantung dan tidak menyentuh file yang sama boleh jalan bersamaan; yang saling bergantung berurutan.
- Task yang sangat kecil (beberapa baris) dikerjakan langsung tanpa subagent, karena subagent membaca ulang konteks dari nol.
- Task yang labelnya sama dengan model sesi utama (misalnya task `opus` saat sesi utama memakai Opus) dikerjakan langsung di sesi utama, bukan dikirim ke subagent model yang sama: modelnya sama, tetapi subagent membaca ulang konteks tanpa cache. Review terpisah untuk task sulit tetap dijalankan.
- Beberapa task gampang berurutan yang kecil (misalnya changelog, status plan, README) digabung ke satu subagent `haiku`, supaya biaya membaca ulang konteks dibayar sekali.
- Brief subagent harus padat dan lengkap supaya subagent tidak menjelajah repo sendiri: teks task dari plan (bukan seluruh plan), file dan baris yang relevan, keputusan yang sudah diambil, perintah test, dan apa yang harus dilaporkan balik.
- Task berikutnya dengan model yang sama dan file yang berkaitan dikirim ke subagent yang sudah ada lewat SendMessage, bukan subagent baru, supaya konteksnya terpakai ulang. Subagent baru hanya untuk model yang berbeda, area kode yang lain, atau saat konteks subagent lama sudah terlalu panjang.

## Perubahan database
- Setiap kali minta persetujuan merge atau push ke `main`, tanyakan ke pemilik repo: aplikasi sudah di VPS atau masih di lokal?
- **Masih di lokal:** tidak perlu file di `database/update/`; cukup backup database lokal (`.venv/bin/python scripts/db.py backup --full-only --out data/backups`). Pemasangan pertama di VPS memakai backup penuh. Perubahan struktur tetap lewat migrasi Alembic.
- **Sudah di VPS:** setiap perubahan tabel, kolom, atau data wajib punya file bertanggal sampai menit di `database/update/`, dibuat dengan `.venv/bin/python scripts/db.py new <nama>` (struktur: buat migrasi Alembic dulu, lalu tambah `--revision <revisi>`). Aturan lengkap: [`database/README.md`](database/README.md).
- Jangan pernah commit: rahasia (`.env`, token, API key), kunci enkripsi (`data/secret.key`), backup database (termasuk `database/init/*_full.sql.gz`), CSV transaksi, serta gambar struk dan slip gaji.

## Test
- Jalankan `.venv/bin/pytest` sebelum minta persetujuan merge.
