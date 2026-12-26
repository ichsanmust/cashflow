# Cashflow

Aplikasi web kecil untuk mencatat pemasukan dan pengeluaran pribadi. Struk, bukti transfer, atau slip gaji di-share ke bot Telegram, AI membacanya, pemilik mengecek kartunya lalu menekan **Simpan**. Resume bulanan dan tahunan dilihat di web.

Tidak ada transaksi dari bot yang tersimpan sebelum **Simpan** ditekan. Gambar tidak pernah disimpan di disk atau database.

## Isi aplikasi

- Login satu pengguna (username dan password, cookie `cashflow_session`).
- Halaman **Resume** (`/`): Masuk, Keluar, dan Sisa per bulan dalam satu tahun, dengan chart, serta token AI yang dipakai untuk membaca gambar.
- Halaman **Transaksi** (`/transactions`): daftar satu bulan, tambah manual, ubah, dan hapus.
- Halaman **Setting** (`/settings`): token bot Telegram, chat ID, saklar **Bot aktif**, beberapa koneksi AI (tipe API, alamat, model, thinking, API key) dengan satu yang dipakai, impor data lama dari Excel atau CSV, token widget iPhone, dan ganti password.
- [Widget iPhone](docs/widget-iphone.md) lewat Scriptable: ringkasan bulan ini di layar utama, dengan nominal yang bisa disembunyikan.
- Kategori transaksi: Living, Playing, dan Saving, dikelola di Setting. Wajib dipilih untuk transaksi baru di web dan bot; data lama boleh tanpa kategori. Bisa disaring di Transaksi dan dirangkum per bulan di Resume.
- Data di halaman diperbarui langsung lewat WebSocket (`/ws`); struk bisa diseret atau ditempel, dengan progress. File yang diunggah tidak disimpan.
- Bot Telegram (long polling di dalam proses web): foto, gambar JPG/PNG/WebP, atau PDF sampai 3 halaman menjadi kartu; bisa juga diketik, misalnya `keluar 25rb makan siang`.
- Database sendiri: tabel `settings`, `bot_state`, `users`, `user_sessions`, `categories`, `transactions`, `drafts`, `ai_connections`, `ai_usage`.

Isi struk terkirim ke Telegram dan ke penyedia AI yang dipilih.

## Mulai cepat (lokal)

Butuh Python 3.11+ dan MySQL 8. Aplikasi hanya berjalan dengan MySQL.

```bash
# 1. Virtualenv dan dependensi
scripts/local.sh venv

# 2. File .env (hanya DATABASE_URL, APP_HOST, APP_PORT, COOKIE_SECURE)
scripts/local.sh env

# 3. Database MySQL dan migrasi (meminta password root MySQL)
scripts/local.sh db

```

4. Buat akun login. Pilih **satu** saja. Akun sendiri:

```bash
.venv/bin/python -m cashflow.cli set-password --username admin
```

Atau akun tes `dev`, hanya untuk coba-coba di Mac (password-nya tertulis di `scripts/seed_dev.py`, jadi jangan sampai terbawa ke VPS):

```bash
.venv/bin/python scripts/seed_dev.py
```

5. Jalankan:

```bash
.venv/bin/python -m cashflow
```

Buka **http://127.0.0.1:8003** dan login.

Telegram dan AI tidak diisi di `.env`: isi di halaman **Setting**, lalu tekan **Tes kirim Telegram** dan **Tes baca gambar**. Pakai bot **baru** dari @BotFather, bukan token bot app lain.

`DATABASE_URL` di `.env` wajib diisi dengan URL MySQL (`mysql+pymysql://...`, contoh di `.env.example`). Tanpa itu, atau dengan URL database lain, aplikasi berhenti saat start dengan pesan yang menjelaskan isinya.

Token bot dan API key disimpan terenkripsi dengan kunci `data/secret.key`. Backup file itu terpisah dari database; tanpa file itu keduanya harus diisi ulang.

## Deploy

- Lokal di macOS (manual atau layanan launchd): [`docs/deploy-local.md`](docs/deploy-local.md)
- VPS baru (kosong, MySQL, Caddy, HTTPS via sslip.io, systemd): [`docs/deploy-vps.md`](docs/deploy-vps.md)
- VPS yang sudah menjalankan app lain (btc-ai-bot, btc-trade-investment): [`docs/deploy-vps-existing.md`](docs/deploy-vps-existing.md)
- Pasang ulang atau pindah VPS untuk ketiga app: [`docs/pindah-vps.md`](docs/pindah-vps.md)
- Prompt siap pakai untuk Claude CLI di VPS (deploy pertama dan update rutin): [`docs/prompt-agent-vps.md`](docs/prompt-agent-vps.md)
- Backup awal dan update database bertanggal: [`database/README.md`](database/README.md)

Contoh file: [`deploy/cashflow.service`](deploy/cashflow.service) dan [`deploy/Caddyfile.example`](deploy/Caddyfile.example).

Port 8003 adalah port default aplikasi ini, sama di Mac dan VPS. Jangan memakai port 8001 (btc-ai-bot) atau 8002 (btc-trade-investment).

## Test

```bash
.venv/bin/pytest
```

Test tidak menyentuh internet, Telegram, AI, atau MySQL.

## Dokumentasi pengembangan

- Aturan kerja (branch, changelog, model per task): [`CLAUDE.md`](CLAUDE.md)
- Riwayat perubahan: [`docs/CHANGELOG.md`](docs/CHANGELOG.md)
- Rencana yang belum dikerjakan: [`docs/RENCANA.md`](docs/RENCANA.md)
- Backup transaksi ke Google Sheets (penyiapan akun Google Cloud): [`docs/backup-google-sheets.md`](docs/backup-google-sheets.md)
- Spec, plan, dan catatan bug fix: [`docs/superpowers/README.md`](docs/superpowers/README.md)
