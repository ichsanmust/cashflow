# Update dan rollback di VPS tetap lanjut walaupun backup gagal

Status: Ditemukan (perbaikan di branch `docs/uji-restore-vps`, menunggu persetujuan merge)

- **Gejala:** saat panduan VPS dicoba di Ubuntu 24.04, backup kedua dalam menit yang sama gagal dengan `FileExistsError`, tetapi blok perintahnya tetap berjalan sampai menurunkan migrasi. Hanya terjadi di uji; aplikasi belum dipasang di VPS.
- **Akar masalah:** nama file backup hanya sampai menit, dan blok update serta rollback tidak berhenti saat satu perintah gagal, padahal panduan meminta setiap blok dijalankan sekaligus.
- **Perbaikan:** `scripts/db.py` menambahkan detik bila nama filenya sudah dipakai. Blok update, turun migrasi, dan pindah versi di `docs/deploy-vps.md` dan `docs/deploy-vps-existing.md` memakai `set -e`. Cek port SSH di panduan VPS baru juga mengenali port yang dibuka lewat systemd (Ubuntu 24.04).
- **Dampak:** hanya panduan dan perintah backup. Aplikasi dan struktur database tidak berubah.
- **Verifikasi:** container Ubuntu 24.04 (arm64) dengan systemd dan data contoh.
  - Panduan VPS baru: pemasangan, service, HTTPS dengan sertifikat lokal, impor data, backup harian, update, restore, dan rollback berhasil. Aplikasi memakai sekitar 120 MB, dan membaca gambar 48 megapiksel atau PDF 3 halaman tetap di bawah batas 512 MB.
  - Panduan VPS yang sudah berisi app lain: Cashflow terpasang di samping dua layanan tiruan; proses, file, database, cron, blok Caddy, dan firewall app lain sama sebelum dan sesudahnya.
  - Backup yang sengaja digagalkan menghentikan update dan rollback; migrasi tetap di `0008` dan aplikasi tetap jalan.
  - Belum dicoba: VPS sungguhan, sertifikat Let's Encrypt, akses dari internet, clone lewat deploy key GitHub, Ubuntu 22.04, dan app BTC yang asli.
- **Rollback:** `git revert` commit perbaikan ini.
- **Pelajaran:** blok yang dijalankan agent harus berhenti sendiri saat gagal; kalimat "berhenti bila gagal" tidak cukup.
