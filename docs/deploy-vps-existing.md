# Panduan Deploy ke VPS yang Sudah Menjalankan App Lain: Cashflow

Untuk VPS yang **sudah** menjalankan btc-ai-bot (port 8001) dan btc-trade-investment (port 8002) dengan Caddy + MySQL + systemd. Cashflow dipasang **berdampingan**, tanpa mengganggu app lama. Bila hanya salah satu app BTC yang terpasang, panduan ini tetap berlaku.

| | App lama (sudah ada, jangan disentuh) | Cashflow (baru) |
|---|---|---|
| Alamat | sesuai blok yang sudah ada di Caddyfile | `https://cash.<IP_VPS>.sslip.io` |
| Port lokal | `127.0.0.1:8001` dan `127.0.0.1:8002` | `127.0.0.1:8003` |
| Folder | `/opt/btc-ai-bot`, `/opt/btc-trade-investment` | `/opt/cashflow` |
| User Linux | `btcbot`, `btcti` | `cashflow` |
| Service | `btc-ai-bot`, `btc-trade-investment` | `cashflow` |
| Database | `btc_ai_bot`, `btc_trade_investment` | `cashflow` / `cashflow_user` (server MySQL yang sama) |
| Reverse proxy | blok Caddy yang sudah ada | **blok baru ditambahkan** di Caddyfile yang sama |

`<IP_VPS>` adalah IP publik VPS, mis. `203.0.113.10`, sehingga alamat barunya `cash.203.0.113.10.sslip.io`. Subdomain sslip.io otomatis mengarah ke IP yang sama tanpa setting DNS; Caddy mengambil sertifikat HTTPS terpisah untuknya. Aplikasi tidak bisa dipasang di sub-path (`.../cash`) karena halaman memakai path absolut (`/static`, `/api`).

Cashflow hanya butuh koneksi HTTPS **keluar** (`api.telegram.org` dan penyedia AI). Tidak ada webhook dan tidak ada port baru yang dibuka. Gambar struk tidak disimpan di VPS.

Untuk VPS kosong, pakai [`deploy-vps.md`](deploy-vps.md).

---

## Peta aplikasi di VPS: saling melindungi

Tiga aplikasi berbagi satu VPS. Bagian ini sama di ketiga repo.

| App | Port | Folder | User Linux | Service | Database |
|---|---|---|---|---|---|
| BTC AI Bot | 8001 | `/opt/btc-ai-bot` | `btcbot` | `btc-ai-bot` | `btc_ai_bot` |
| BTC Crypto Trade and Investment | 8002 | `/opt/btc-trade-investment` | `btcti` | `btc-trade-investment` | `btc_trade_investment` |
| Cashflow | 8003 | `/opt/cashflow` | `cashflow` | `cashflow` | `cashflow` |

Aturan saat memasang, meng-update, atau melepas salah satunya:

1. Kerjakan hanya milik app itu. Folder, user, service, database, `.env`, kunci enkripsi, blok Caddy, baris cron, dan backup dua app lain tidak diubah dan tidak dibaca.
2. Restart hanya service app itu. MySQL dan Caddy dipakai bersama: jangan di-restart; Caddy cukup `reload` setelah `validate` berhasil.
3. Jangan mengembalikan backup Caddyfile lama bila sesudahnya ada blok app lain yang ditambahkan, karena blok itu ikut hilang. Hapus atau perbaiki blok app ini saja.
4. Jalankan **cek kesehatan semua app** di bawah sebelum dan sesudah pekerjaan, lalu bandingkan.

```bash
for s in btc-ai-bot btc-trade-investment cashflow; do
  if ! systemctl cat "$s" >/dev/null 2>&1; then echo "$s: tidak terpasang"; continue; fi
  pid="$(systemctl show -p MainPID --value "$s")"
  port="$(sudo ss -ltnp | grep "pid=$pid," | grep -oE '127\.0\.0\.1:[0-9]+' | head -1 | cut -d: -f2)"
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "http://127.0.0.1:${port:-0}/api/health")"
  echo "$s: $(systemctl is-active "$s"), port ${port:--}, health $code"
done
```

- `tidak terpasang` itu wajar, bukan masalah.
- **STOP sebelum mulai** bila app lain terpasang tetapi tidak `active` atau health-nya bukan `200`. Laporkan ke pemilik; memperbaikinya bukan bagian tugas ini.
- **STOP sesudahnya** bila app lain yang tadinya sehat berubah. Laporkan ke pemilik dan jangan melanjutkan.

---

## Instruksi untuk AI Agent (Claude CLI di VPS) — baca dulu

**Aturan keras (jangan dilanggar):**

1. **Jangan mengubah apa pun milik dua app lain** di peta: folder, user, service, database, user database, file `.env`, kunci enkripsi, baris cron, backup, dan blok Caddy mereka. Jangan membaca atau mencetak `.env` atau kredensial mereka. Jangan menghentikan atau me-restart service mereka, dan jangan memperbarui paket untuk mereka.
2. **Jangan menimpa `/etc/caddy/Caddyfile`.** Backup dulu, lalu hanya **menambahkan atau mengubah blok cashflow**. Selalu `caddy validate` sebelum `reload`. Pakai `reload`, **jangan** `restart`.
3. **Jangan** `apt upgrade`, **jangan** me-restart atau mengubah konfigurasi MySQL dan Caddy, **jangan** mengubah UFW (port 80/443 sudah terbuka). Pasang hanya paket yang belum ada.
4. **Rahasia:** password DB dibuat acak dan langsung ditulis ke `.env`; jangan dicetak ke terminal atau ke chat. Password login dashboard diketik pemilik sendiri (Tahap 4). Token Telegram, chat ID, dan API key AI diisi pemilik di halaman Setting. File `data/secret.key` hanya dipindahkan oleh pemilik; jangan dibaca atau dicetak.
5. Jalankan **Tahap 0** dulu dan laporkan hasilnya ke pemilik. Berhenti dan tanyakan bila ada kondisi "STOP" di Tahap 0.
6. **Jalankan setiap blok kode sebagai satu perintah** (satu panggilan shell): variabel seperti `DB_PW`, `PW`, dan `IP_VPS` tidak terbawa ke blok berikutnya. Jangan memakai perintah yang tidak pernah selesai (`journalctl -f`, `tail -f`) atau interaktif (`crontab -e`, `nano`).

**Tanyakan ke pemilik sebelum eksekusi:**

1. Konfirmasi alamat `cash.<IP_VPS>.sslip.io` (atau subdomain lain).
2. Alamat repo (`<URL_REPO>`, repo **private**). Pemilik yang menyiapkan aksesnya (deploy key, Tahap 2).
3. Boleh membuat password DB acak (tidak ditampilkan, hanya di `.env`)?
4. Isi database: impor dari Mac, atau mulai kosong?
5. Username login dashboard (misalnya `admin`).
6. Bila RAM tersedia kecil (Tahap 0): boleh menambah swap 2 GB?
7. Pasang backup harian database (Tahap 8)?

---

## Tahap 0: Pemeriksaan (read-only)

Tidak mengubah apa pun. Catat hasilnya dan laporkan ke pemilik.

```bash
lsb_release -ds; python3 --version
free -h; df -h /
systemctl is-active caddy mysql
sudo ss -ltnp | grep -E ':(8001|8002|8003|3306|80|443)\b'
sudo cat /etc/caddy/Caddyfile
sudo ufw status
curl -s -o /dev/null -w "api.telegram.org: %{http_code}\n" --max-time 8 https://api.telegram.org || echo "api.telegram.org: GAGAL"
id cashflow 2>/dev/null; ls -d /opt/cashflow 2>/dev/null
sudo mysql -e "SHOW DATABASES LIKE 'cashflow'; SELECT user,host FROM mysql.user WHERE user='cashflow_user';"
```

Jalankan juga **cek kesehatan semua app** dari [Peta aplikasi di VPS](#peta-aplikasi-di-vps-saling-melindungi) untuk health lokal.

Lalu cek health **publik** kedua app BTC. Ambil alamatnya dari Caddyfile di atas, ganti `<ALAMAT_BOT>` dan `<ALAMAT_TI>`. App yang tidak terpasang dilewati dan dicatat **tidak ada** (bukan alasan berhenti):

```bash
curl -s -o /dev/null -w "btc-ai-bot publik: %{http_code}\n" --max-time 8 https://<ALAMAT_BOT>/api/health
curl -s -o /dev/null -w "btc-trade-investment publik: %{http_code}\n" --max-time 8 https://<ALAMAT_TI>/api/health
```

Simpan semua hasil health (lokal dan publik) untuk dibandingkan di Tahap 6, setelah update, dan saat rollback.

**STOP dan tanyakan pemilik bila:**

- App BTC terpasang tetapi tidak sehat (tidak `active`, atau health lokal atau publik bukan `200`). Memperbaikinya bukan bagian tugas ini.
- `caddy` atau `mysql` tidak `active`.
- `python3 --version` < 3.11 (mis. Ubuntu 22.04 bawaan 3.10): usulkan Python 3.12 dari PPA deadsnakes (`sudo add-apt-repository ppa:deadsnakes/ppa && sudo NEEDRESTART_MODE=l apt install -y python3.12 python3.12-venv`), tunggu persetujuan, lalu pakai `python3.12 -m venv .venv` di Tahap 2. Python sistem jangan diganti (app lain memakainya).
- Port **8003** sudah dipakai proses lain → pilih port kosong lain (jangan 8001 atau 8002), lalu pakai port itu di `APP_PORT` (Tahap 2) dan di blok Caddy (Tahap 5).
- `/etc/caddy/Caddyfile` sudah punya blok `cash.<IP_VPS>.sslip.io`, atau user `cashflow` / folder `/opt/cashflow` / database `cashflow` sudah ada (instalasi sebelumnya): tanyakan apakah dilanjutkan atau dibersihkan dulu.
- `api.telegram.org` gagal: bot tidak akan jalan. Laporkan ke pemilik.
- `df -h /` kolom *Avail* < 2 GB: laporkan ke pemilik; disk dipakai bersama database app lain.
- `free -h` kolom *available* < 600 MB (service ini dibatasi 512 MB): usulkan swap (lihat Lampiran A) dan tunggu persetujuan.
- `sudo mysql` gagal (root MySQL tidak memakai auth socket): minta pemilik menjalankan perintah database Tahap 2 sendiri dengan password root MySQL.

---

## Tahap 1: User dan Paket

`--no-upgrade` memasang yang belum ada saja, dan `NEEDRESTART_MODE=l` mencegah Ubuntu me-restart service app lain setelah pemasangan paket.

```bash
sudo adduser --disabled-password --gecos "" cashflow
sudo NEEDRESTART_MODE=l apt install -y --no-upgrade git python3-venv python3-pip
```

---

## Tahap 2: Clone, Virtualenv, Database, `.env`

Repo ini private. Buat deploy key milik user `cashflow`, lalu pemilik menambahkan **public key**-nya di GitHub (repo → Settings → Deploy keys, tanpa *write access*):

```bash
sudo -u cashflow install -d -m 700 /home/cashflow/.ssh
sudo -u cashflow ssh-keygen -t ed25519 -N "" -f /home/cashflow/.ssh/id_ed25519
sudo cat /home/cashflow/.ssh/id_ed25519.pub
```

Setelah pemilik selesai, clone. `<URL_REPO>` berbentuk `git@github.com:<AKUN_GITHUB>/cashflow.git`:

```bash
sudo mkdir -p /opt/cashflow && sudo chown cashflow:cashflow /opt/cashflow
sudo -u cashflow env GIT_SSH_COMMAND="ssh -o StrictHostKeyChecking=accept-new" git clone <URL_REPO> /opt/cashflow
cd /opt/cashflow
sudo -u cashflow python3 -m venv .venv
sudo -u cashflow .venv/bin/pip install --upgrade pip
sudo -u cashflow .venv/bin/pip install -r requirements.txt
sudo -u cashflow install -d -m 700 /opt/cashflow/data
```

Folder `data/` **wajib ada sebelum service dijalankan**: service hanya boleh menulis di sana, dan di situ kunci enkripsi dibuat.

Database, user, dan `.env` dalam satu blok. Password dibuat acak, tidak pernah dicetak. Hak aksesnya hanya database `cashflow`:

```bash
cd /opt/cashflow
DB_PW="$(openssl rand -hex 16)"
sudo mysql <<SQL
CREATE DATABASE IF NOT EXISTS cashflow CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'cashflow_user'@'127.0.0.1' IDENTIFIED BY '${DB_PW}';
ALTER USER 'cashflow_user'@'127.0.0.1' IDENTIFIED BY '${DB_PW}';
GRANT ALL PRIVILEGES ON cashflow.* TO 'cashflow_user'@'127.0.0.1';
FLUSH PRIVILEGES;
SQL
sudo install -m 600 -o cashflow -g cashflow .env.example .env
sudo -u cashflow sed -i -f - .env <<SED
s#^DATABASE_URL=.*#DATABASE_URL=mysql+pymysql://cashflow_user:${DB_PW}@127.0.0.1:3306/cashflow?charset=utf8mb4#
s#^APP_HOST=.*#APP_HOST=127.0.0.1#
s#^APP_PORT=.*#APP_PORT=8003#
s#^COOKIE_SECURE=.*#COOKIE_SECURE=true#
SED
unset DB_PW
```

Ganti `APP_PORT=8003` bila Tahap 0 memilih port lain.

### Isi database: impor dari Mac, atau mulai kosong

Tanyakan pemilik. **Impor hanya untuk pemasangan pertama ke database kosong**: file dump memuat `DROP TABLE`, jadi mengimpornya ke database yang sudah dipakai menghapus data di VPS.

Di Mac, pemilik **mematikan "Bot aktif" di halaman Setting dulu**, baru membuat backup (`.venv/bin/python scripts/db.py backup`) dan mengirimnya. Dengan begitu bot di VPS tidak langsung berebut pesan dengan Mac:

```bash
scp "database/init/<waktu>_full.sql.gz" <user_ssh>@<IP_VPS>:cashflow_full.sql.gz
```

Agent mengimpor di VPS. Blok ini berhenti sendiri bila database tidak kosong:

```bash
FILE="$HOME/cashflow_full.sql.gz"
chmod 600 "$FILE"
N="$(sudo mysql -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='cashflow'")"
if [ "$N" != "0" ]; then echo "STOP: database berisi $N tabel, impor dibatalkan"
elif ! gunzip -t "$FILE"; then echo "STOP: file rusak"
elif (set -o pipefail; gunzip -c "$FILE" | sudo mysql cashflow); then echo "impor OK"
else echo "STOP: impor gagal"; fi
```

Lalu, baik impor maupun mulai kosong, jalankan migrasi dan update database:

```bash
cd /opt/cashflow
sudo -u cashflow .venv/bin/python -m alembic upgrade head
sudo -u cashflow .venv/bin/python scripts/db.py apply
```

Setelah impor:

- Akun login sama dengan di Mac (Tahap 4 dilewati). Cek daftar user di Tahap 4: bila ada user tes `dev`, **STOP**; password user itu harus diganti pemilik sebelum aplikasi dibuka ke publik.
- Token bot dan API key ikut terbawa dalam bentuk terenkripsi, dan baru bisa dibaca bila `data/secret.key` dari Mac juga dipindahkan. Bila tidak dipindahkan, pemilik mengisi keduanya lagi di Setting.
- Setelah pemilik memastikan datanya benar, hapus `~/cashflow_full.sql.gz` di VPS.

Memindahkan kunci enkripsi (opsional, **pemilik sendiri**). Di Mac:

```bash
scp data/secret.key <user_ssh>@<IP_VPS>:cashflow-secret.key
```

Di VPS:

```bash
sudo install -m 600 -o cashflow -g cashflow ~/cashflow-secret.key /opt/cashflow/data/secret.key && rm ~/cashflow-secret.key
```

Cek tanpa membuka rahasia (nama variabel dan daftar tabel saja):

```bash
sudo grep -oE '^[A-Z_]+=' /opt/cashflow/.env | tr '\n' ' '; echo
cd /opt/cashflow && sudo -u cashflow .venv/bin/python -c "from sqlalchemy import create_engine, inspect; from cashflow.config import get_env; print(sorted(inspect(create_engine(get_env().database_url)).get_table_names()))"
```

Telegram dan AI tidak diisi di `.env`. Setelah aplikasi jalan, pemilik mengisinya di halaman **Setting**.

---

## Tahap 3: Service systemd

```bash
sudo cp /opt/cashflow/deploy/cashflow.service /etc/systemd/system/cashflow.service
sudo systemctl daemon-reload
sudo systemctl enable --now cashflow
sleep 8
sudo systemctl status cashflow --no-pager | head -n 12
curl -s http://127.0.0.1:8003/api/health; echo
```

Port diambil dari `APP_PORT` di `.env`, jadi file service tidak perlu diubah. Memori service dibatasi 512 MB (`MemoryMax`) supaya tidak mengganggu app lain. Peringatan `belum ada user login` di log normal sampai Tahap 4.

---

## Tahap 4: Akun Login (dijalankan pemilik)

Password (minimal 10 karakter) diketik secara interaktif dan tidak boleh lewat agent. Pemilik menjalankan sendiri di sesi SSH:

```bash
cd /opt/cashflow && sudo -u cashflow .venv/bin/python -m cashflow.cli set-password --username admin
```

Agent cukup mengecek user sudah ada:

```bash
cd /opt/cashflow && sudo -u cashflow .venv/bin/python -c "from sqlalchemy import create_engine, text; from cashflow.config import get_env; e=create_engine(get_env().database_url); print([r[0] for r in e.connect().execute(text('select username from users'))])"
```

---

## Tahap 5: Tambah Blok Caddy (tanpa mengganggu app lain)

Ganti `203.0.113.10` di baris pertama dengan IP publik VPS. Blok ini berhenti sendiri bila blok cashflow sudah ada; dalam hal itu ubah blok cashflow itu saja.

```bash
IP_VPS=203.0.113.10
sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-$(date +%F-%H%M)
if sudo grep -q "cash.${IP_VPS}.sslip.io" /etc/caddy/Caddyfile; then echo "STOP: blok cashflow sudah ada"; else
sudo tee -a /etc/caddy/Caddyfile >/dev/null <<CADDY

# Cashflow - ditambahkan berdampingan dengan app lain
cash.${IP_VPS}.sslip.io {
    encode gzip
    request_body {
        max_size 5MB
    }
    reverse_proxy 127.0.0.1:8003
}
CADDY
fi
sudo caddy validate --config /etc/caddy/Caddyfile
```

`max_size 5MB` diperlukan untuk impor CSV data lama (file paling besar 4 MB).

Hanya bila `validate` berhasil (`Valid configuration`):

```bash
sudo systemctl reload caddy
```

Bila `validate` gagal: **jangan reload**. Perbaiki atau hapus blok cashflow yang baru ditambahkan (backup tadi dipakai sebagai pembanding), validate lagi, dan laporkan errornya.

Sertifikat subdomain baru bisa butuh beberapa puluh detik: `sudo journalctl -u caddy -n 50 --no-pager`.

---

## Tahap 6: Verifikasi (semua aplikasi)

Ganti `<IP_VPS>`:

```bash
curl -s http://127.0.0.1:8003/api/health; echo
curl -s -o /dev/null -w "cashflow publik: %{http_code}\n" https://cash.<IP_VPS>.sslip.io/login
sudo journalctl -u cashflow -n 50 --no-pager
free -h
```

Harus: health `"status":"ok"` dengan `db` = true, dan alamat publik `200`. Ulangi **cek kesehatan semua app** dan dua perintah health publik app BTC dari Tahap 0; **hasil app lain harus sama seperti di Tahap 0**. Kalau berubah, STOP dan laporkan.

Pemilik lalu membuka `https://cash.<IP_VPS>.sslip.io`, login, dan di **Setting**:

1. Token bot (bot **baru** dari @BotFather, bukan token app BTC), nyalakan **Bot aktif**, lalu **Simpan**. Bot di Mac harus sudah mati: satu token tidak bisa dibaca dua aplikasi.
2. Kirim `/start` ke bot, salin chat ID ke Setting, **Simpan**, tekan **Tes kirim Telegram**.
3. Koneksi AI, **Simpan**, lalu **Tes baca gambar**.
4. Nama pemilik rekening. Data lama dari spreadsheet bisa diimpor sebagai CSV (paling besar 4 MB) di halaman yang sama.
5. Share satu struk ke bot dan cek kartunya.

Sesudah token dan API key tersimpan, pemilik mem-backup kunci enkripsi (Tahap 8).

---

## Tahap 7: Update dari Git

```bash
cd /opt/cashflow
sudo -u cashflow git status --short        # harus kosong
sudo -u cashflow git rev-parse --short HEAD   # catat: versi untuk rollback
sudo -u cashflow .venv/bin/python scripts/db.py backup --full-only --out data/backups
sudo -u cashflow git pull --ff-only
sudo -u cashflow .venv/bin/pip install -r requirements.txt
sudo -u cashflow .venv/bin/python scripts/db.py status
sudo -u cashflow .venv/bin/python scripts/db.py apply
sudo systemctl restart cashflow
sleep 8; curl -s http://127.0.0.1:8003/api/health; echo
```

Jalankan satu per satu dan berhenti bila ada yang gagal. `db.py apply` menjalankan file baru di `database/update/` (lihat [`database/README.md`](../database/README.md)); migrasi yang belum jalan juga otomatis dijalankan saat aplikasi start. Prompt siap pakai untuk agent: [`prompt-agent-vps.md`](prompt-agent-vps.md).

Hanya service `cashflow` yang direstart. Sebelum dan sesudah update, jalankan **cek kesehatan semua app** dari [Peta aplikasi di VPS](#peta-aplikasi-di-vps-saling-melindungi) dan health publik app BTC (Tahap 0); hasil dua app lain harus sama.

---

## Tahap 8: Backup Harian Database (opsional)

Terpisah dari backup app lain (folder, file kredensial, dan baris cron sendiri). File kredensial memakai password dari `.env` tanpa mencetaknya:

```bash
sudo install -d -m 700 /opt/backups/cashflow
sudo bash -c 'umask 077; PW="$(grep "^DATABASE_URL=" /opt/cashflow/.env | sed -E "s#.*://[^:]+:([^@]+)@.*#\1#")"; printf "[client]\nhost=127.0.0.1\nuser=cashflow_user\npassword=%s\n" "$PW" > /root/.cashflow-backup.cnf'
```

Tambahkan **satu baris baru** di crontab root secara non-interaktif; baris backup app lain tetap utuh:

```bash
LINE='0 4 * * * bash -o pipefail -c '"'"'umask 077; mysqldump --defaults-extra-file=/root/.cashflow-backup.cnf --single-transaction --no-tablespaces cashflow | gzip > /opt/backups/cashflow/cashflow_$(date +\%F).sql.gz && find /opt/backups/cashflow -name "*.sql.gz" -mtime +14 -delete'"'"''
( sudo crontab -l 2>/dev/null | grep -v '\.cashflow-backup\.cnf' ; echo "$LINE" ) | sudo crontab -
sudo crontab -l
```

Jam 04:00 (sesudah backup app BTC), simpan 14 hari. Bandingkan `crontab -l`: baris milik app lain harus sama persis seperti sebelumnya.

**Kunci enkripsi dibackup terpisah dari dump database** (pemilik sendiri). `data/secret.key` baru ada setelah token atau API key pertama kali disimpan. Salin ke luar VPS, ke tempat yang berbeda dari backup database. Di VPS:

```bash
sudo install -m 600 -o "$USER" /opt/cashflow/data/secret.key ~/cashflow-secret.key
```

Di Mac:

```bash
mkdir -p ~/cashflow-kunci && chmod 700 ~/cashflow-kunci && scp <user_ssh>@<IP_VPS>:cashflow-secret.key ~/cashflow-kunci/vps-secret.key
```

Lalu hapus salinan sementaranya di VPS: `rm ~/cashflow-secret.key`. Tanpa kunci ini, token bot dan API key harus diisi ulang di Setting.

---

## Rollback (melepas Cashflow tanpa menyentuh app lain)

```bash
sudo systemctl disable --now cashflow
sudo rm /etc/systemd/system/cashflow.service && sudo systemctl daemon-reload
# hapus blok "cash.<IP_VPS>.sslip.io { ... }" dari Caddyfile saja (jangan kembalikan backup lama: blok app lain bisa ikut hilang), lalu:
sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl reload caddy
```

Bila backup harian dipasang, hapus baris cron cashflow saja: `( sudo crontab -l | grep -v '\.cashflow-backup\.cnf' ) | sudo crontab -`.

Menghapus database `cashflow`, user `cashflow_user`, folder `/opt/cashflow`, `/opt/backups/cashflow`, atau user Linux `cashflow` bersifat permanen: **hanya atas perintah eksplisit pemilik**.

Sebelum dan sesudah rollback, jalankan **cek kesehatan semua app** dari [Peta aplikasi di VPS](#peta-aplikasi-di-vps-saling-melindungi) dan health publik app BTC (Tahap 0).

---

## Lampiran A: Swap 2 GB (hanya dengan persetujuan pemilik)

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

Lewati bila `swapon --show` sudah menampilkan swap.

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `caddy validate` gagal setelah menambah blok | salah ketik di blok baru | perbaiki atau hapus blok cashflow, validate lagi; jangan reload sebelum valid |
| App lain ikut tidak bisa diakses | Caddyfile berubah di luar blok cashflow | bandingkan dengan backup, hapus atau perbaiki blok cashflow saja, validate, `sudo systemctl reload caddy`; laporkan ke pemilik |
| `502 Bad Gateway` di alamat aplikasi | aplikasi tidak jalan / port beda dengan blok Caddy | `systemctl status cashflow`; samakan `APP_PORT` di `.env` dengan `reverse_proxy` |
| `address already in use` di log | port 8003 dipakai proses lain | pilih port lain (bukan 8001 atau 8002) di `.env` dan blok Caddy, restart cashflow, reload Caddy |
| Sertifikat subdomain tidak terbit | IP di nama sslip.io salah | pastikan `cash.<IP_VPS>.sslip.io` memakai IP publik VPS yang benar |
| Login / Setting dibalas 403 | dibuka lewat alamat lain (IP langsung) | selalu buka lewat `https://cash.<IP_VPS>.sslip.io` |
| Login berhasil lalu keluar lagi | akses lewat HTTP dengan `COOKIE_SECURE=true` | akses lewat HTTPS |
| `Access denied for user 'cashflow_user'` | password `.env` tidak sama dengan MySQL | ulangi blok database Tahap 2 (password baru, `.env` ditulis ulang), restart cashflow |
| Setting: kunci enkripsi tidak bisa dibuat | folder `data/` belum ada atau bukan milik `cashflow` | `sudo install -d -m 700 -o cashflow -g cashflow /opt/cashflow/data`, restart cashflow |
| Setting minta token / API key diisi ulang | database diimpor tanpa `data/secret.key` pasangannya | pindahkan file kunci (Tahap 2), atau isi ulang |
| Status bot: token sedang dipakai app lain | token yang sama masih aktif di Mac atau app lain | matikan **Bot aktif** di Mac; pakai bot sendiri, bukan token app BTC |
| Upload impor ditolak (413) | `max_size` di blok cashflow kurang dari 5MB, atau file lebih dari 4 MB | perbaiki blok cashflow, atau pecah file CSV |
| Service mati dengan `oom-kill` | batas memori 512 MB terlampaui | `journalctl -u cashflow -n 100 --no-pager`; laporkan ke pemilik |
| Server melambat / OOM | RAM habis untuk semua aplikasi + MySQL | `free -h`; tambah swap (Lampiran A) atau naikkan RAM VPS |
