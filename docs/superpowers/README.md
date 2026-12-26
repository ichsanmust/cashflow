# Spec, plan, dan catatan bug fix

Folder ini menyimpan catatan kerja yang perlu bisa dilacak. Ringkasan semua perubahan ada di [`docs/CHANGELOG.md`](../CHANGELOG.md); folder ini menyimpan detailnya.

| Folder | Isi | Kapan dibuat |
|---|---|---|
| `specs/` | desain: apa yang dibuat dan kenapa | fitur besar, setelah desain disetujui di brainstorming |
| `plans/` | rencana pengerjaan: task demi task, dengan label tingkat dan model | setelah spec disetujui |
| `fixes/` | catatan bug: gejala, akar masalah, perbaikan, dampak, rollback | setiap bug yang memengaruhi perilaku aplikasi yang sedang jalan |

Mockup dari brainstorming (halaman HTML yang dipakai saat memilih tampilan) ada di `.superpowers/brainstorm/*/content/` di root repo.

## Alur kerja

**Fitur besar:** brainstorming → `specs/` → `plans/` → eksekusi → satu baris di changelog.

**Bug fix:** laporan atau temuan → cari akar masalah → `fixes/` → perbaikan dengan test → satu baris di changelog yang menautkan ke file `fixes/`.

Perubahan kecil yang bukan bug (misalnya mengubah teks atau dokumen) cukup satu baris di changelog, tanpa file di sini.

Semua dikerjakan di branch baru dan baru di-merge ke `main` setelah disetujui (lihat `CLAUDE.md`).

## Status

Setiap file punya baris `Status:` di bagian atas, dan tabel di bawah harus sama dengan baris itu.

Spec dan plan:

| Status | Arti |
|---|---|
| Draft | sedang ditulis atau belum disetujui |
| Disetujui | sudah disetujui, belum mulai dikerjakan |
| Sedang dikerjakan | eksekusi plan berjalan (sebut task terakhir yang selesai) |
| Selesai | semua task dikerjakan; sebut tanggal dan rentang commit |
| Dibatalkan | tidak jadi dikerjakan; sebut alasannya |

Bug fix:

| Status | Arti |
|---|---|
| Ditemukan | bug tercatat, akar masalah belum pasti |
| Diperbaiki | perbaikan sudah di `main`, belum aktif di aplikasi yang jalan |
| Aktif di lokal | aplikasi lokal sudah memakai perbaikan; sebut sejak kapan |
| Aktif di VPS | aplikasi VPS sudah memakai perbaikan; sebut sejak kapan |
| Dibatalkan | bukan bug, atau perbaikannya di-revert; sebut alasannya |

## Daftar spec dan plan

| Tanggal | Topik | Spec | Plan | Status | Commit |
|---|---|---|---|---|---|
| 2026-12-25 | Cashflow: catat pemasukan dan pengeluaran lewat bot Telegram, resume bulanan dan tahunan di web | [specs/2026-12-25-cashflow-design.md](specs/2026-12-25-cashflow-design.md) | [plans/2026-12-25-cashflow.md](plans/2026-12-25-cashflow.md) | Selesai (2026-12-25); aktif di lokal, VPS sejak 2026-12-26 | `47b4319..8ee215a` |
| 2026-12-26 | Backup transaksi ke Google Sheets, satu arah dari app, satu file per tahun dengan tab per bulan | [specs/2026-12-26-backup-google-sheets-design.md](specs/2026-12-26-backup-google-sheets-design.md) | [plans/2026-12-26-backup-google-sheets.md](plans/2026-12-26-backup-google-sheets.md) | Selesai (2026-12-26); aktif di lokal, VPS sejak 2026-12-26 | `16a285a..b5f5372` |
| 2026-12-26 | Kategori transaksi: tabel master di Setting, wajib untuk transaksi baru, dengan filter, total di Resume, impor, dan Google Sheets | [specs/2026-12-26-kategori-design.md](specs/2026-12-26-kategori-design.md) | [plans/2026-12-26-kategori.md](plans/2026-12-26-kategori.md) | Selesai (2026-12-26); aktif di lokal, VPS sejak 2026-12-26 | `2b17ef9..e05a4cd` |
| 2026-12-26 | Widget iPhone lewat Scriptable: ringkasan bulan ini, 3 transaksi terakhir, dan nominal yang bisa disembunyikan | [specs/2026-12-26-widget-iphone-design.md](specs/2026-12-26-widget-iphone-design.md) | [plans/2026-12-26-widget-iphone.md](plans/2026-12-26-widget-iphone.md) | Sedang dikerjakan (Task 4 selesai; tinggal dicoba di iPhone) | `feat/widget-iphone` |

## Daftar bug fix

| Tanggal | Bug | Catatan | Status | Commit |
|---|---|---|---|---|
| 2026-12-26 | Skrip widget iPhone gagal saat pertama dijalankan | [fixes/2026-12-26-widget-simpanan-kosong.md](fixes/2026-12-26-widget-simpanan-kosong.md) | Diperbaiki; di `main` sejak 2026-12-26, belum aktif di VPS | `fa89292` |
| 2026-12-25 | Update dan rollback di VPS tetap lanjut walaupun backup gagal | [fixes/2026-12-25-update-lanjut-saat-backup-gagal.md](fixes/2026-12-25-update-lanjut-saat-backup-gagal.md) | Aktif di lokal sejak 2026-12-25; VPS sejak 2026-12-26 | `2e0a912` |
| 2026-12-25 | Restore backup lama membuat aplikasi gagal start | [fixes/2026-12-25-restore-backup-lama.md](fixes/2026-12-25-restore-backup-lama.md) | Aktif di lokal sejak 2026-12-25; VPS sejak 2026-12-26 | `45e4278` |
| 2026-12-25 | Lima kekurangan kecil versi pertama: database menggantung, ketikan bot, isian form, kartu lama, memori impor | [fixes/2026-12-25-kekurangan-kecil.md](fixes/2026-12-25-kekurangan-kecil.md) | Aktif di lokal sejak 2026-12-25; VPS sejak 2026-12-26 | `3b26c97` |
