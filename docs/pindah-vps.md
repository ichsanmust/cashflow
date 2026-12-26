# Pasang ulang atau pindah VPS (ketiga app)

Dipakai saat VPS rusak, perlu dipasang dari nol, atau pindah penyedia. Urutannya diambil dari pemasangan yang berhasil pada 2026-12-26: Cashflow, BTC AI Bot, lalu BTC Crypto Trade and Investment, di satu VPS. Perintah rinci tiap app tetap di panduan masing-masing; dokumen ini berisi urutan, pilihan, dan hal yang mudah terlewat.

## Peta
| Urutan | App | Port | Alamat | User / folder / service | Database | Panduan |
|---|---|---|---|---|---|---|
| 1 | cashflow (repo private) | 8003 | `https://<IP>.sslip.io` | cashflow, /opt/cashflow, cashflow | cashflow | [`deploy-vps.md`](deploy-vps.md) |
| 2 | btc-ai-bot (public) | 8001 | `https://btc-ai-bot.<IP>.sslip.io` | btcbot, /opt/btc-ai-bot, btc-ai-bot | btc_ai_bot | `docs/deploy-vps-existing.md` |
| 3 | btc-trade-investment (public, folder repo `btc-crypto-trade-investment`) | 8002 | `https://btc-trade-investment.<IP>.sslip.io` | btcti, /opt/btc-trade-investment, btc-trade-investment | btc_trade_investment | `docs/deploy-vps-existing.md` |

IP ganti = alamat ketiga app ikut ganti (Caddyfile). Prompt deploy tiap repo: `docs/prompt-agent-vps.md` ([punya Cashflow](prompt-agent-vps.md)), Prompt 1; update rutin: Prompt 2.

## 0. Ambil data terbaru dulu
Sumber data = **VPS, bukan laptop** (data laptop berhenti di 2026-12-26).
- VPS lama masih hidup: hentikan service app itu dulu (`sudo systemctl stop <service>`), supaya tidak ada data tertinggal dan bot tidak jalan dobel. Lalu dump, contoh cashflow:
  `ssh finance-must 'sudo bash -o pipefail -c "mysqldump --defaults-extra-file=/root/.cashflow-backup.cnf --single-transaction --no-tablespaces cashflow | gzip"' > cashflow_full.sql.gz`
  File cnf lain: `/root/.btc-backup.cnf` (btc_ai_bot), `/root/.btc-ti-backup.cnf` (btc_trade_investment). Cek dengan `gunzip -t`.
- VPS lama tidak bisa dimasuki lewat SSH: coba web console panel. Backup harian ada di `/opt/backups/<app>/` (14 hari), tetapi di VPS yang sama.
- VPS hilang total: pakai salinan backup di luar VPS. Per 2026-12-26 salinan itu BELUM rutin; tanpa itu yang tersisa hanya dump lama di laptop (`database/init/*_full.sql.gz`, 2026-12-26) dan transaksi cashflow di Google Sheets.
- Kunci enkripsi (`data/secret.key`, `data/llm.key`) sengaja tidak dibawa. Isi ulang di Setting: cashflow = token bot, API key AI, key JSON Google; btc-ai-bot = API key AI. Transaksi tetap terbaca.

## 1. VPS dan panel
- Spek yang cukup: Ubuntu 24.04, 2 CPU, 2 GB RAM, 40 GB disk, lokasi Indonesia (MEXC, Binance, Indodax, Telegram bisa diakses). Dengan ketiga app: RAM tersedia sekitar 0,7 GB, disk 6 GB.
- Firewall panel: inbound TCP 22, 80, 443 dan ICMP; outbound Any.
- Tes dari web console: `ping -c 3 8.8.8.8`. Kalau 100% loss padahal gateway bisa di-ping, masalahnya di jaringan penyedia, bukan VPS. Di IDCloudHost ini selesai setelah IP publik diganti dengan yang baru; unassign/assign IP yang sama, reboot, dan ganti port SSH tidak membantu.

## 2. Akses dan persiapan
1. SSH key laptop: `~/.ssh/finance_must` (pakai passphrase; salinan di `experiment/ssh_finance_must/`). Pasang: `ssh-copy-id -i ~/.ssh/finance_must.pub <user>@<IP>`.
2. `~/.ssh/config`, blok `Host finance-must`: ubah `HostName` ke IP baru; isi lain tetap (IdentityFile, AddKeysToAgent, UseKeychain, ServerAliveInterval 30). Login password SSH sengaja dibiarkan menyala sebagai cadangan.
3. Tes koneksi dari VPS (200, Telegram 302): `https://contract.mexc.com/api/v1/contract/ping`, `https://data-api.binance.vision/api/v3/ping`, `https://indodax.com`, `https://api.telegram.org`.
4. Swap 2 GB sebelum yang lain: Lampiran A di [`deploy-vps.md`](deploy-vps.md).
5. Claude CLI: `curl -fsSL https://claude.ai/install.sh | bash`, tambah `~/.local/bin` ke PATH di `~/.bashrc`, lalu login akun langganan. Jalankan di `tmux new -A -s deploy`; kalau putus, `claude --continue`.

## 3. Tiap app, satu per satu (cashflow dulu)
1. Pastikan app itu mati di tempat lama: bot Telegram, alert, sinkron Google Sheets.
2. Kirim dump ke home VPS: `cashflow_full.sql.gz`, `btcbot_full.sql.gz`, `btcti_full.sql.gz`; `chmod 600`, cocokkan sha256.
3. Khusus cashflow (private, belum bisa clone): kirim panduan `git archive --prefix=cashflow-panduan/ HEAD docs database/README.md | ssh finance-must 'tar -x -C ~'`.
4. Buka `claude` baru, tempel Prompt 1 dengan PILIHAN: panduan sesuai tabel, IP, isi database impor, username ikut impor, backup harian ya, swap sudah ada, boleh password DB acak. Sebut jumlah baris yang diharapkan (hitung dari dump) dan jadwal backup dalam UTC: cashflow `0 21 * * *` (04:00 WIB), bot `30 20 * * *`, investment `45 20 * * *`.
5. Claude VPS berhenti setelah Tahap 0. Tidak ada STOP = balas "lanjut".
6. Cashflow: public key yang ditampilkan ditambahkan di GitHub repo cashflow, Settings, Deploy keys, tanpa write access. Hapus deploy key VPS lama.
7. Reboot sekali setelah cashflow terpasang (kernel baru), sebelum app kedua.
8. Isi ulang kunci di Setting, lalu tes: kirim struk, sinkron Sheets, tes Telegram. IP ganti: salin ulang skrip [widget iPhone](widget-iphone.md) dari Setting, karena alamat app tertulis di dalamnya.
9. btc-ai-bot: posisi paper terbuka ikut pindah; candle 1 menit yang terlewat diputar ulang saat start. Cek saklar Bot aktif.

## 4. Verifikasi dari laptop
- Jumlah baris dan `CHECKSUM TABLE` sama dengan sumber (wajar beda: user_sessions, settings, bot_state, koneksi AI, candle terbaru).
- `/api/health` publik ketiga alamat 200; port 8001, 8002, 8003, 3306 tertutup dari luar.
- Service active dan enabled, `sudo crontab -l` berisi 3 baris backup, `free -h`, `ufw status`.
- Setelah beres: hapus file dump di home VPS, catat di changelog. IP jangan ditulis di dua repo BTC karena public. VPS lama baru dihapus setelah semua terbukti jalan.

Bila VPS lama hidup lagi setelah pindah, jangan biarkan servicenya jalan: token Telegram yang sama akan bentrok.
