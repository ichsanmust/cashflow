# Restore backup lama membuat aplikasi gagal start

Status: Ditemukan (perbaikan di branch `docs/uji-restore-vps`, menunggu persetujuan merge)

- **Gejala:** backup dari versi lama diimpor dengan perintah di panduan (`gunzip -c ... | mysql`) ke database yang sudah lebih baru, lalu migrasi berhenti dengan `Table 'ai_usage' already exists`. Terjadi pada 4 dari 5 backup lama saat diuji. Belum pernah terjadi di pemakaian nyata.
- **Akar masalah:** dump hanya menghapus tabel yang ada di dalamnya. Tabel yang lebih baru tertinggal, sedangkan nomor migrasinya kembali ke versi lama, jadi migrasi mencoba membuat tabel itu lagi.
- **Perbaikan:** perintah baru `scripts/db.py restore <file>` (`scripts/db.py`). Tanpa `--yes` hanya menampilkan rencana. Dengan `--yes`, isi sekarang disimpan dulu, semua tabel app diganti, lalu dimigrasikan. Berhenti sebelum mengubah apa pun bila aplikasi masih jalan, file rusak atau bukan backup Cashflow, backup lebih baru dari kode, atau ada tabel app lain. Panduan lokal, VPS, dan `database/README.md` memakai perintah ini.
- **Dampak:** hanya cara restore. Aplikasi, struktur database, dan format backup tidak berubah. Restore ke database kosong sejak awal sudah benar.
- **Verifikasi:** diuji di server MySQL 8.0 sementara. Backup terbaru sama persis untuk semua tabel (kecuali sesi login, memang tidak ikut), token bot terbaca dengan kunci lama, dan kelima backup lama berhasil dipulihkan di atas database versi terbaru. Test di `tests/test_db_script.py`.
- **Rollback:** `git revert` commit perbaikan ini.
- **Pelajaran:** backup baru bisa dipercaya setelah restore-nya dicoba, termasuk dari versi lama ke versi baru.
