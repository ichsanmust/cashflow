# Prompt untuk Claude CLI di VPS

Salin salah satu blok ke Claude CLI di VPS. Jalankan Claude dengan user biasa yang punya `sudo`, bukan `root`.

## Sebelum deploy pertama (di Mac)

Repo ini private, jadi kirim panduannya langsung dari Mac (hanya file yang sudah di-commit):

```bash
git archive --prefix=cashflow-panduan/ HEAD docs database/README.md | ssh <user_ssh>@<IP_VPS> tar -x
```

Bila ingin membawa data dari Mac: matikan **Bot aktif** di Setting aplikasi Mac lalu **Simpan**, ambil backup terbaru, lalu kirim ke VPS. Lewati bila ingin mulai dengan database kosong.

```bash
.venv/bin/python scripts/db.py backup
```

```bash
scp "$(ls database/init/*_full.sql.gz | tail -1)" <user_ssh>@<IP_VPS>:cashflow_full.sql.gz
```

`data/secret.key` tidak dikirim. Akibatnya token bot, API key AI, dan file kunci Google Sheets (bila dipakai) diisi ulang di Setting setelah app jalan; transaksi dan data lain tetap terbaca.

---

## Prompt 1: deploy pertama

Isi bagian PILIHAN (ganti semua `<...>`).

```text
Deploy aplikasi Cashflow di VPS ini.

PILIHAN
- Panduan: <baru | existing>
  baru = VPS kosong, pakai docs/deploy-vps.md
  existing = VPS sudah menjalankan btc-ai-bot (port 8001) dan/atau btc-trade-investment (port 8002),
  pakai docs/deploy-vps-existing.md
- IP publik VPS: <IP_VPS>
- Alamat repo (private): <URL_REPO>
- Alamat app: https://<IP_VPS>.sslip.io (alamat utama)
- Isi database: <impor | kosong>   (impor = file ~/cashflow_full.sql.gz yang sudah saya kirim)
- Backup harian: <ya | tidak>

LANGKAH
1. Panduannya ada di ~/cashflow-panduan (saya kirim dari Mac). Baca seluruh panduan yang saya pilih dan
   ~/cashflow-panduan/database/README.md. Ikuti panduan itu, termasuk bagian "Instruksi untuk AI Agent".
2. Jalankan Tahap 0 (hanya membaca). Laporkan hasilnya dalam tabel singkat, sebutkan setiap kondisi STOP,
   ajukan pertanyaan yang belum terjawab di PILIHAN, lalu TUNGGU jawaban saya. Bila kondisi VPS tidak cocok
   dengan panduan yang saya pilih, katakan dan berhenti.
3. Setelah saya setuju, kerjakan tahap demi tahap. Setelah tiap tahap, tulis satu baris: berhasil atau gagal,
   dan buktinya. Bila ada yang gagal, berhenti dan jelaskan; jangan mencoba jalan lain di luar panduan.
4. Bila saya memilih impor, jalankan hanya ke database kosong, sebelum migrasi. Setelah itu laporkan jumlah
   baris tiap tabel, tanpa isinya.
5. Akhiri dengan tahap Verifikasi, lalu laporkan: alamat aplikasi, hasil health, commit yang terpasang, hal yang
   belum bisa kamu cek, dan yang harus saya lakukan sendiri.

ATURAN
- Jangan menampilkan isi .env, password, token Telegram, API key, data/secret.key, isi file dump, atau data
  transaksi. Password login saya ketik sendiri; cukup beri saya perintahnya. File kunci dari Mac
  tidak saya bawa: jangan memintanya, saya isi ulang token dan API key di Setting.
- Jangan menjalankan scripts/seed_dev.py atau pytest di VPS.
- RAM VPS 2 GB atau kurang: setelah Tahap 0 disetujui, pasang swap 2 GB (Lampiran A) sebelum tahap lain.
- Port 8003 dan 3306 tidak boleh terbuka ke publik.
- Jangan menghapus database, user, folder, atau file dump tanpa persetujuan saya.
- Untuk "existing": ikuti bagian "Peta aplikasi di VPS" di docs/deploy-vps-existing.md. Jangan menyentuh atau
  membaca apa pun milik dua app lain di peta itu (btc-ai-bot dan btc-trade-investment), dan jangan memperbarui
  paket untuk mereka. MySQL jangan di-restart atau diubah konfigurasinya. Caddyfile hanya ditambah blok
  cashflow, dibackup dulu, divalidasi, lalu reload (bukan restart). Jalankan cek kesehatan semua app (lokal dan
  publik) sebelum dan sesudahnya, dan tunjukkan hasilnya. App yang tidak terpasang dicatat "tidak ada"; app
  terpasang yang tidak sehat berarti berhenti.
```

---

## Prompt 2: update rutin

Pakai setiap kali ada perubahan yang sudah di-merge ke `main`.

```text
Update aplikasi Cashflow di /opt/cashflow ke versi terbaru branch main.

1. PERIKSA DULU, jangan mengubah apa pun:
   - cek kesehatan semua app (blok di bagian "Peta aplikasi di VPS", docs/deploy-vps-existing.md; bila VPS juga
     menjalankan btc-ai-bot (8001) atau btc-trade-investment (8002), cek juga health publiknya seperti Tahap 0).
     App yang tidak terpasang dicatat "tidak ada". Bila app lain terpasang tetapi tidak sehat, berhenti dan
     laporkan.
   - curl -s http://127.0.0.1:8003/api/health (pakai port dari APP_PORT bila berbeda)
   - sebagai user cashflow: git status --short (harus kosong), git fetch, lalu git log --oneline HEAD..origin/main
   - git diff --stat HEAD..origin/main -- requirements.txt migrations database/update deploy docs/CHANGELOG.md
   - baca bagian baru di docs/CHANGELOG.md dan file baru di migrations/versions dan database/update
     (pakai git show origin/main:<file>)
   Bila tidak ada commit baru, katakan dan selesai. Selain itu laporkan singkat: apa yang berubah, apakah database
   ikut berubah, apakah ada perubahan di folder deploy/, dan risikonya. Lalu TUNGGU persetujuan saya.

2. SETELAH SAYA SETUJU, jalankan satu per satu dan berhenti bila ada yang gagal:
   cd /opt/cashflow
   sudo -u cashflow git rev-parse HEAD                  (catat sebagai versi lama)
   sudo -u cashflow .venv/bin/python scripts/db.py backup --full-only --out data/backups
   sudo -u cashflow git pull --ff-only
   sudo -u cashflow .venv/bin/pip install -r requirements.txt
   sudo -u cashflow .venv/bin/python scripts/db.py status
   sudo -u cashflow .venv/bin/python scripts/db.py apply
   sudo systemctl restart cashflow
   Bila deploy/cashflow.service berubah: tunjukkan bedanya dengan yang terpasang di /etc/systemd/system, minta
   persetujuan saya, lalu salin dan daemon-reload sebelum restart.
   Bila deploy/Caddyfile.example berubah: tunjukkan saja bedanya, jangan menimpa /etc/caddy/Caddyfile.

3. VERIFIKASI: tunggu 10 detik, cek health ("status":"ok" dan "db":true), halaman /login lewat alamat publik (200),
   dan journalctl -u cashflow -n 50 --no-pager tanpa error. Ulangi cek kesehatan semua app; hasil dua app lain
   harus sama seperti sebelum update.

4. BILA GAGAL: jangan rollback sendiri. Laporkan log yang relevan, versi lama, dan lokasi backup, lalu usulkan
   langkahnya dan tunggu saya. Bila ada migrasi yang sudah jalan, kode lama akan menolak start sampai
   migrasinya di-downgrade; sebutkan itu di usulanmu. Jangan mengembalikan backup Caddyfile lama.

5. LAPORAN AKHIR: versi lama dan baru, update database yang dijalankan, lokasi backup, dan hasil verifikasi.

ATURAN: jangan menyentuh atau membaca apa pun milik app lain di VPS ini. Jangan menampilkan isi .env, token,
data/secret.key, isi backup, atau data transaksi. Jangan mengubah kode, membuat commit, atau push dari VPS.
Jangan mengimpor file init/ lagi. Jangan menjalankan apt upgrade atau me-restart MySQL dan Caddy. Jangan
menghapus backup tanpa persetujuan saya.
```

Setelah update berhasil, kolom Deploy di `docs/CHANGELOG.md` diperbarui dari Mac.
