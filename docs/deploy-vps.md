# Panduan Deploy VPS Baru: Cashflow (Ubuntu 22.04 / 24.04)

Panduan bertahap dari **VPS baru (kosong)** sampai aplikasi berjalan 24/7 (MySQL, HTTPS, systemd). Pilihan sudah ditetapkan: reverse proxy **Caddy**, tanpa domain, HTTPS gratis lewat **`<IP_VPS>.sslip.io`** (mis. IP `203.0.113.10` → `https://203.0.113.10.sslip.io`).

Cashflow memakai alamat utama. App lain yang dipasang sesudahnya memakai subdomain di IP yang sama: `btc-ai-bot.<IP_VPS>.sslip.io` dan `btc-trade-investment.<IP_VPS>.sslip.io`.

VPS yang sudah menjalankan app lain (mis. btc-ai-bot)? Pakai [`deploy-vps-existing.md`](deploy-vps-existing.md).

**Panduan ini menimpa `/etc/caddy/Caddyfile`, jadi hanya untuk VPS kosong.** Bila BTC AI Bot, BTC Crypto Trade and Investment, atau Cashflow sudah terpasang, berhenti dan pakai panduan existing. Bila app lain dipasang belakangan, ikuti [Peta aplikasi di VPS](deploy-vps-existing.md#peta-aplikasi-di-vps-saling-melindungi) untuk setiap update dan rollback.

---

## Instruksi untuk AI Agent (Claude CLI di VPS) — baca dulu

**Aturan:**

1. Jalankan **Tahap 0** dulu dan laporkan hasilnya ke pemilik. Berhenti dan tanyakan bila ada kondisi **STOP**.
2. **Rahasia:** password database dibuat acak dan langsung ditulis ke `.env` (Tahap 2); jangan dicetak ke terminal atau chat. Password login dashboard diketik **pemilik sendiri** (Tahap 3); agent tidak boleh meminta, menebak, atau mencetaknya. Token Telegram, chat ID, dan API key AI diisi pemilik di halaman **Setting**, bukan di `.env`. `data/secret.key` hanya ditangani pemilik.
3. **Jangan memakai perintah yang tidak pernah selesai** (`journalctl -f`, `tail -f`) atau interaktif (`crontab -e`, `nano`): semua perintah di panduan ini sudah dalam bentuk non-interaktif.
4. Jangan memasang Nginx atau Certbot. Proxy sudah ditetapkan: Caddy + sslip.io.
5. **Jalankan setiap blok kode sebagai satu perintah** (satu panggilan shell). Variabel shell seperti `DB_PW`, `PW`, `IP_VPS` tidak terbawa ke blok berikutnya; blok yang memerlukannya sudah mendefinisikannya sendiri.

**Tanyakan ke pemilik sebelum eksekusi:**

1. IP publik VPS (untuk alamat `<IP_VPS>.sslip.io`). Agent boleh mengusulkan hasil `curl -4 -s https://api.ipify.org`, tapi pemilik yang mengonfirmasi.
2. Alamat repo (`<URL_REPO>`, repo **private**), branch `main`; pemilik menyiapkan aksesnya (deploy key, Tahap 2).
3. Boleh membuat password database acak (tidak ditampilkan, hanya ada di `.env`)?
4. Isi database: impor dari Mac, atau mulai kosong?
5. Username login dashboard (misalnya `admin`).
6. Boleh mengaktifkan firewall `ufw` (port SSH yang sedang dipakai diizinkan dulu)? Pasang backup MySQL harian (Tahap 7)?

---

## Aturan Arsitektur (wajib)

1. **Satu worker.** Bot Telegram (long polling) berjalan di dalam proses web; `python -m cashflow` sudah memakai `workers=1`. Jangan menjalankan lebih dari satu proses.
2. **Bind lokal saja.** Aplikasi listen di `127.0.0.1:8003` di belakang Caddy. Jangan buka port 8003 atau 3306 ke publik. Uvicorn memakai `proxy_headers` dengan `forwarded_allow_ips=127.0.0.1`.
3. **Rahasia:** `.env` (chmod 600) hanya berisi `DATABASE_URL`, `APP_HOST`, `APP_PORT`, `COOKIE_SECURE`. Token Telegram dan API key disimpan terenkripsi di database, kuncinya `data/secret.key`. Tidak ditulis ke log atau respons API.
4. **`COOKIE_SECURE=true`** karena diakses lewat HTTPS.
5. Hanya koneksi HTTPS **keluar** (`api.telegram.org` dan penyedia AI); tidak ada webhook. Gambar struk tidak disimpan.
6. Spesifikasi minimal: 1 vCPU, 1 GB RAM, 20 GB SSD, **Python 3.11+**.

---

## Tahap 0: Pemeriksaan (read-only)

```bash
lsb_release -ds; python3 --version
free -h; df -h /
sudo ss -ltnp | grep -E ':(22|80|443|3306|8003)\b' || true
sudo ss -ltnp | grep -E 'sshd|"systemd"'
systemctl is-active mysql caddy nginx apache2 2>/dev/null || true
sudo ufw status || true
id cashflow 2>/dev/null; ls -d /opt/cashflow 2>/dev/null || true
curl -s -o /dev/null -w "api.telegram.org: %{http_code}\n" --max-time 8 https://api.telegram.org || echo "api.telegram.org: GAGAL"
```

**STOP dan tanyakan pemilik bila:**

- Port 80/443 sudah dipakai, atau `mysql`/`caddy`/`nginx`/`apache2` sudah `active`: VPS ini **tidak kosong**; pakai [`deploy-vps-existing.md`](deploy-vps-existing.md).
- `python3 --version` < 3.11 (Ubuntu 22.04 bawaan 3.10): usulkan Python 3.12 dari PPA deadsnakes, tunggu persetujuan, lalu pakai `python3.12` di Tahap 2:
  ```bash
  sudo add-apt-repository -y ppa:deadsnakes/ppa
  sudo apt install -y python3.12 python3.12-venv
  ```
- SSH memakai port selain 22 (lihat baris `sshd` atau `systemd`; Ubuntu 24.04 membuka port SSH lewat systemd): di Tahap 1 izinkan **port itu** di `ufw`, bukan hanya `OpenSSH`.
- User `cashflow` atau folder `/opt/cashflow` sudah ada (instalasi sebelumnya).
- `api.telegram.org` gagal: bot tidak akan jalan; tanyakan pemilik.
- `free -h` kolom *available* < 600 MB: usulkan swap 2 GB (lihat Lampiran A). VPS dengan RAM 2 GB yang akan memuat ketiga app: pasang swap (Lampiran A) sebelum tahap lain, juga bila RAM masih terlihat cukup.

---

## Tahap 1: Persiapan VPS dan Firewall

```bash
sudo apt update && sudo DEBIAN_FRONTEND=noninteractive apt upgrade -y
sudo apt install -y git curl ufw ca-certificates python3 python3-venv python3-pip build-essential
sudo adduser --disabled-password --gecos "" cashflow
```

Firewall: hanya SSH, 80, 443 (JANGAN buka 3306 dan 8003). Bila SSH bukan port 22, ganti `OpenSSH` dengan `<PORT_SSH>/tcp`:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
sudo ufw status
```

---

## Tahap 2: MySQL, Clone, Virtualenv, `.env`

```bash
sudo DEBIAN_FRONTEND=noninteractive apt install -y mysql-server
sudo systemctl enable --now mysql
sudo grep -E '^\s*bind-address' /etc/mysql/mysql.conf.d/mysqld.cnf || echo "bind-address default: 127.0.0.1"
```

Repo ini private. Buat deploy key milik user `cashflow`, lalu pemilik menambahkan **public key**-nya di GitHub (repo → Settings → Deploy keys, tanpa *write access*):

```bash
sudo -u cashflow install -d -m 700 /home/cashflow/.ssh
sudo test -f /home/cashflow/.ssh/id_ed25519 || sudo -u cashflow ssh-keygen -t ed25519 -N "" -f /home/cashflow/.ssh/id_ed25519
sudo cat /home/cashflow/.ssh/id_ed25519.pub
```

Clone dan virtualenv (pakai `python3.12` bila Tahap 0 memasangnya). `<URL_REPO>` berbentuk `git@github.com:<AKUN_GITHUB>/cashflow.git`:

```bash
sudo mkdir -p /opt/cashflow && sudo chown cashflow:cashflow /opt/cashflow
sudo -u cashflow env GIT_SSH_COMMAND="ssh -o StrictHostKeyChecking=accept-new" git clone <URL_REPO> /opt/cashflow
cd /opt/cashflow
sudo -u cashflow python3 -m venv .venv
sudo -u cashflow .venv/bin/pip install --upgrade pip
sudo -u cashflow .venv/bin/pip install -r requirements.txt
sudo -u cashflow install -d -m 700 /opt/cashflow/data
```

Folder `data/` **wajib ada sebelum service dijalankan**: service hanya boleh menulis di sana.

Database, user, dan `.env` dalam satu blok. Password dibuat acak dan tidak pernah dicetak:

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

### Isi database: impor dari Mac, atau mulai kosong

Tanyakan pemilik. **Impor hanya untuk pemasangan pertama ke database kosong**: file dump memuat `DROP TABLE`, jadi mengimpornya ke database yang sudah dipakai menghapus data di VPS.

Di Mac, pemilik **mematikan "Bot aktif" di halaman Setting lalu menekan Simpan dulu**, baru membuat backup (`.venv/bin/python scripts/db.py backup`) dan mengirimnya:

```bash
scp "database/init/<waktu>_full.sql.gz" <user_ssh>@<IP_VPS>:cashflow_full.sql.gz
```

Di VPS nama databasenya selalu `cashflow`. File backup tidak memuat nama database, jadi bisa langsung diimpor walaupun di Mac namanya berbeda.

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

Setelah impor: akun login sama dengan di Mac (tahap Akun Login dilewati). Cek daftar user di Tahap 3: bila ada user tes `dev`, **STOP** dan ganti password-nya dengan perintah di Tahap 3 sebelum aplikasi dibuka ke publik. Token bot, API key AI, dan file kunci Google Sheets (bila dipakai) tidak terbaca karena `data/secret.key` dari Mac tidak dibawa. Itu wajar: pemilik mengisi ulang ketiganya di Setting (Tahap 6), dan app membuat kunci baru sendiri saat pertama disimpan. Transaksi dan data lain tetap terbaca. Setelah pemilik memastikan datanya benar, hapus `~/cashflow_full.sql.gz` di VPS.

Memindahkan kunci enkripsi: **dilewati** kecuali pemilik meminta. Hanya berguna supaya token dan API key tidak perlu diisi ulang, dan harus sebelum ada yang disimpan di Setting VPS. Pemilik menjalankannya sendiri di Mac:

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

Skema dibuat oleh migrasi Alembic atau file impor di atas.

---

## Tahap 3: Akun Login (dijalankan pemilik)

Password (minimal 10 karakter) diketik interaktif dan tidak boleh lewat agent. Pemilik menjalankan sendiri di sesi SSH:

```bash
cd /opt/cashflow && sudo -u cashflow .venv/bin/python -m cashflow.cli set-password --username admin
```

Agent cukup mengecek user sudah ada:

```bash
cd /opt/cashflow && sudo -u cashflow .venv/bin/python -c "from sqlalchemy import create_engine, text; from cashflow.config import get_env; e=create_engine(get_env().database_url); print([r[0] for r in e.connect().execute(text('select username from users'))])"
```

**Bila daftar itu memuat `dev`** (akun tes yang password-nya tertulis di repo, terbawa lewat impor), **STOP**: jangan buka aplikasi ke publik dulu. Pemilik mengganti password-nya sendiri dengan password baru:

```bash
cd /opt/cashflow && sudo -u cashflow .venv/bin/python -m cashflow.cli set-password --username dev
```

Perintah dengan `--username admin` tidak menghapus user `dev`: itu hanya membuat atau mengganti akun `admin`, dan `dev` tetap bisa login dengan password lama.

---

## Tahap 4: Service systemd

```bash
sudo cp /opt/cashflow/deploy/cashflow.service /etc/systemd/system/cashflow.service
sudo systemctl daemon-reload
sudo systemctl enable --now cashflow
sleep 8
sudo systemctl status cashflow --no-pager | head -n 12
curl -s http://127.0.0.1:8003/api/health; echo
```

Respons berisi `status` (`ok` bila database sehat) dan `db`. HTTP 503 berarti database gagal dicek.

Port diambil dari `APP_PORT` di `.env` (default 8003), jadi file service tidak perlu diubah.

---

## Tahap 5: Caddy + HTTPS Gratis via sslip.io

`<IP_VPS>.sslip.io` otomatis mengarah ke IP VPS tanpa setting DNS, dan Caddy mengambil sertifikat Let's Encrypt sendiri. Port 80 dan 443 harus terbuka (Tahap 1).

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
sudo apt update && sudo apt install -y caddy
```

Pasang Caddyfile dengan IP publik VPS yang sudah dikonfirmasi pemilik (ganti `203.0.113.10` di baris pertama). Blok ini hanya menulis bila Caddyfile belum ada, masih bawaan paket, atau isinya hanya blok cashflow; selain itu **STOP**, karena menimpanya menghapus situs app lain:

```bash
IP_VPS=203.0.113.10
BARU=/opt/cashflow/deploy/Caddyfile.example
isi() { grep -vE '^[[:space:]]*(#|$)' "$1" | sed -E 's/^[0-9]+(\.[0-9]+){3}\.sslip\.io \{$/SITUS {/'; }
BAWAAN="$(dpkg-query -W -f='${Conffiles}\n' caddy | awk '$1 == "/etc/caddy/Caddyfile" {print $2}')"
if [ ! -s "$BARU" ]; then
  echo "STOP: $BARU tidak ada; Caddyfile tidak diubah"
elif [ -s /etc/caddy/Caddyfile ] && [ "$(md5sum /etc/caddy/Caddyfile | cut -d' ' -f1)" != "$BAWAAN" ] \
   && [ "$(isi /etc/caddy/Caddyfile)" != "$(isi "$BARU")" ]; then
  echo "STOP: Caddyfile berisi konfigurasi lain; tidak diubah. Pakai deploy-vps-existing.md"
else
  { [ ! -f /etc/caddy/Caddyfile ] || sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-$(date +%F-%H%M); } &&
  sed "s/203.0.113.10/$IP_VPS/" "$BARU" | sudo tee /etc/caddy/Caddyfile >/dev/null &&
  sudo cat /etc/caddy/Caddyfile &&
  sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl enable --now caddy && sudo systemctl reload caddy
fi
```

Isi blok di `/etc/caddy/Caddyfile`:

```caddy
203.0.113.10.sslip.io {
    encode gzip
    request_body {
        max_size 11MB
    }
    reverse_proxy 127.0.0.1:8003
}
```

Sertifikat pertama bisa butuh beberapa puluh detik; cek dengan `sudo journalctl -u caddy -n 50 --no-pager`.

> Jangan akses lewat `http://<IP_VPS>` langsung: password login lewat tanpa enkripsi, dan dengan `COOKIE_SECURE=true` cookie login tidak terkirim lewat HTTP.

> Bila kelak punya domain: arahkan A-record ke IP VPS, ganti baris `<IP_VPS>.sslip.io` di Caddyfile dengan nama domain, `caddy validate`, lalu `sudo systemctl reload caddy`.

---

**Google Sheets (bila dipakai):** sebelum app dinyalakan di VPS, matikan **Sinkron otomatis** di app lokal (Setting → Backup ke Google Sheets), dan jangan lagi menekan **Sinkronkan sekarang** di lokal. Hanya satu app yang boleh mengisi spreadsheet yang sama. Panduannya: [`backup-google-sheets.md`](backup-google-sheets.md).

## Tahap 6: Verifikasi

```bash
IP_VPS=203.0.113.10   # IP yang sama dengan Tahap 5
curl -s http://127.0.0.1:8003/api/health; echo
curl -s -o /dev/null -w "publik /login: %{http_code}\n" "https://${IP_VPS}.sslip.io/login"
sudo journalctl -u cashflow -n 50 --no-pager
sudo ufw status
```

Harus: health `"status":"ok"` dengan `db` = true; `/login` publik `200`. Pemilik lalu membuka `https://<IP_VPS>.sslip.io`, login, dan di **Setting**:

1. Token bot (bot **baru** dari @BotFather), nyalakan **Bot aktif**, lalu **Simpan**. Bot di Mac harus sudah mati.
2. Kirim `/start` ke bot, salin chat ID, **Simpan**, tekan **Tes kirim Telegram**.
3. **Kelola koneksi AI** > **Tambah koneksi**, **Simpan**, lalu **Tes baca gambar** di kartu Koneksi AI.
4. Bila perlu, impor data lama dari Excel atau CSV (paling besar 4 MB).

Setelah mengubah `.env`: `sudo systemctl restart cashflow`.

---

## Tahap 7: Backup MySQL Harian (opsional)

File kredensial root-only memakai password dari `.env` tanpa mencetaknya, lalu satu baris cron ditambahkan secara non-interaktif:

```bash
sudo install -d -m 700 /opt/backups/cashflow
sudo bash -c 'umask 077; PW="$(grep "^DATABASE_URL=" /opt/cashflow/.env | sed -E "s#.*://[^:]+:([^@]+)@.*#\1#")"; printf "[client]\nhost=127.0.0.1\nuser=cashflow_user\npassword=%s\n" "$PW" > /root/.cashflow-backup.cnf'
LINE='0 4 * * * bash -o pipefail -c '"'"'umask 077; mysqldump --defaults-extra-file=/root/.cashflow-backup.cnf --single-transaction --no-tablespaces cashflow | gzip > /opt/backups/cashflow/cashflow_$(date +\%F).sql.gz && find /opt/backups/cashflow -name "*.sql.gz" -mtime +14 -delete'"'"''
( sudo crontab -l 2>/dev/null | grep -v '\.cashflow-backup\.cnf' ; echo "$LINE" ) | sudo crontab -
sudo crontab -l
```

Backup jam 04:00, simpan 14 hari. `pipefail` membuat dump yang gagal berhenti sebelum rotasi, jadi backup lama tidak ikut terhapus. Uji sekali: `sudo bash -o pipefail -c 'umask 077; mysqldump --defaults-extra-file=/root/.cashflow-backup.cnf --single-transaction --no-tablespaces cashflow | gzip > /opt/backups/cashflow/uji.sql.gz' && sudo ls -lh /opt/backups/cashflow/uji.sql.gz`. Sebaiknya salin berkala ke luar VPS.

**`data/secret.key` dibackup terpisah dari dump database** (pemilik sendiri), setelah token atau API key pertama kali disimpan. Ikuti perintahnya di [`deploy-vps-existing.md`](deploy-vps-existing.md), Tahap 8.

---

## Tahap 8: Update dari Git

**Bila VPS ini sekarang juga menjalankan app lain:** sebelum menjalankan, lakukan **cek kesehatan semua app** dari [Peta aplikasi di VPS](deploy-vps-existing.md#peta-aplikasi-di-vps-saling-melindungi) dan catat hasilnya; bila app lain terpasang tetapi tidak sehat, berhenti dan laporkan. Sesudahnya ulangi; hasilnya harus sama.

Bila sebelumnya kembali ke versi lama **dengan downgrade migrasi**, baca dulu catatan di akhir [Kembali ke versi sebelumnya](#kembali-ke-versi-sebelumnya).

```bash
(
set -e   # berhenti di perintah pertama yang gagal
cd /opt/cashflow
sudo -u cashflow git status --short        # harus kosong
sudo -u cashflow git rev-parse --short HEAD   # catat: versi untuk rollback
sudo -u cashflow git switch main              # tidak mengubah apa pun bila sudah di main
sudo -u cashflow .venv/bin/python scripts/db.py backup --full-only --out data/backups
sudo -u cashflow git pull --ff-only
sudo -u cashflow .venv/bin/pip install -r requirements.txt
sudo -u cashflow .venv/bin/python scripts/db.py status
sudo -u cashflow .venv/bin/python scripts/db.py apply
sudo systemctl restart cashflow
sleep 8; curl -s http://127.0.0.1:8003/api/health; echo
)
```

Blok ini berhenti sendiri di perintah pertama yang gagal. Bila hasil health tidak muncul di akhir, update belum selesai: laporkan pesan terakhirnya dan jangan melanjutkan. `db.py apply` menjalankan file baru di `database/update/` (lihat [`database/README.md`](../database/README.md)); migrasi yang belum jalan juga otomatis dijalankan saat aplikasi start. Prompt siap pakai untuk agent: [`prompt-agent-vps.md`](prompt-agent-vps.md).

---

## Kembali ke versi sebelumnya

Dipakai bila versi baru bermasalah. Hanya atas persetujuan pemilik; hanya cashflow yang disentuh. `<versi_lama>` adalah hasil `git rev-parse --short HEAD` yang dicatat sebelum update. Cek kesehatan app lain sebelum dan sesudahnya, seperti saat update.

1. Periksa apakah database ikut berubah di versi baru:

```bash
cd /opt/cashflow
sudo -u cashflow git status --short        # harus kosong
sudo -u cashflow git diff --stat <versi_lama> HEAD -- migrations database/update
sudo -u cashflow git ls-tree --name-only <versi_lama> migrations/versions/
```

2. **Hanya bila `migrations/` berubah:** kode lama menolak start di database yang lebih baru, jadi migrasinya diturunkan **dulu, selagi kode baru masih terpasang**. `<revisi_lama>` adalah angka depan file migrasi terakhir di versi lama (misalnya `0003`). Downgrade bisa **menghapus kolom atau tabel beserta isinya**: minta persetujuan pemilik.

```bash
(
set -e   # berhenti di perintah pertama yang gagal
cd /opt/cashflow
sudo -u cashflow .venv/bin/python scripts/db.py backup --full-only --out data/backups
sudo systemctl stop cashflow
sudo -u cashflow .venv/bin/python -m alembic current   # catat: <revisi_baru>
sudo -u cashflow .venv/bin/python -m alembic downgrade <revisi_lama>
)
```

Perubahan data dari `database/update/` tidak ikut dibatalkan; bila perlu, pulihkan dari backup sebelum update dengan `sudo -u cashflow .venv/bin/python scripts/db.py restore data/backups/<file>_full.sql.gz --yes` (service `cashflow` dihentikan dulu, atas persetujuan pemilik).

3. Pindah ke versi lama:

```bash
(
set -e   # berhenti di perintah pertama yang gagal
cd /opt/cashflow
sudo -u cashflow git switch --detach <versi_lama>
sudo -u cashflow .venv/bin/pip install -r requirements.txt
sudo systemctl restart cashflow
sleep 8
curl -s http://127.0.0.1:8003/api/health; echo
)
```

Update berikutnya memakai langkah update biasa; `git switch main` di sana mengembalikan kode ke branch utama. **Bila tadi migrasinya diturunkan**, jalankan `sudo -u cashflow .venv/bin/python -m alembic upgrade <revisi_baru>` sesudah `pip install` dan sebelum `db.py apply`: file struktur di `database/update/` sudah tercatat pernah jalan, jadi `db.py apply` tidak mengulanginya.

---

## Lampiran A: Swap 2 GB (hanya dengan persetujuan pemilik)

```bash
swapon --show
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

Lewati bila `swapon --show` sudah menampilkan swap.

---

## Troubleshooting Cepat

| Gejala | Penyebab umum | Solusi |
| :--- | :--- | :--- |
| Browser: sertifikat tidak valid / situs tidak bisa dibuka | Caddy belum dapat sertifikat (port 80/443 tertutup, IP salah di Caddyfile) | `sudo ufw status` (80 dan 443 harus ALLOW); cek IP di `/etc/caddy/Caddyfile`; `sudo journalctl -u caddy -n 50 --no-pager`. |
| `502 Bad Gateway` | Aplikasi tidak jalan di `127.0.0.1:8003` | `sudo systemctl status cashflow --no-pager`; `curl -s http://127.0.0.1:8003/api/health`. |
| Login / simpan Setting dibalas 403 | Membuka lewat alamat lain (mis. IP langsung) sehingga `Origin` tidak cocok | Selalu buka lewat `https://<IP_VPS>.sslip.io`. |
| Login berhasil tapi langsung keluar lagi | `COOKIE_SECURE=true` tetapi akses lewat HTTP | Akses lewat HTTPS. |
| `Can't connect to MySQL server` | MySQL mati atau host user salah | `sudo systemctl status mysql --no-pager`; `DATABASE_URL` pakai `127.0.0.1`, cocok dengan `'cashflow_user'@'127.0.0.1'`. |
| `Access denied for user 'cashflow_user'` | Password `.env` tidak sama dengan MySQL | Ulangi blok database Tahap 2 (password baru, `.env` ditulis ulang), lalu restart cashflow. |
| Terkunci dari SSH setelah `ufw enable` | Port SSH bukan 22 dan tidak diizinkan | Masuk lewat konsol web penyedia VPS, `sudo ufw allow <PORT_SSH>/tcp`. |
| Bot tidak membalas | **Bot aktif** mati, chat ID salah, atau token dipakai app lain | Cek status bot di Setting; matikan bot di Mac. |
| Setting: kunci enkripsi tidak bisa dibuat | Folder `data/` belum ada atau bukan milik `cashflow` | `sudo install -d -m 700 -o cashflow -g cashflow /opt/cashflow/data`, lalu restart cashflow. |
| Bot membalas dua kali / loop ganda | Lebih dari satu proses aplikasi | Pastikan hanya satu service `cashflow` berjalan. |
