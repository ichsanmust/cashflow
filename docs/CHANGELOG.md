# Changelog

Ringkasan semua perubahan aplikasi, terbaru di atas. Satu baris per perubahan; detail ada di file yang ditautkan.

- **Bug fix**: detail lengkap (gejala, akar masalah, perbaikan, dampak, rollback) di [`docs/superpowers/fixes/`](superpowers/fixes/).
- **Fitur besar**: desain dan rencananya di [`docs/superpowers/specs/`](superpowers/specs/) dan [`plans/`](superpowers/plans/).
- Status semuanya ada di [`docs/superpowers/README.md`](superpowers/README.md).

## Cara menulis entri

Setiap tanggal punya kelompok **Perbaikan bug**, **Fitur**, dan **Dokumen** (yang kosong tidak ditulis). Format satu baris:

```
- `<hash>` <apa yang berubah, dari sisi perilaku aplikasi>. Detail: <link>. Deploy: <belum | lokal sejak ... | VPS sejak ...>
```

- Kolom Deploy hanya untuk perubahan kode, dan diperbarui saat perubahan aktif di lokal atau VPS.
- Rollback perubahan apa pun: `git revert <hash>`, lalu restart aplikasi.

Mencari kapan suatu file berubah:

```bash
git log --oneline -- cashflow/auth.py
```

---

## 2026-12-26

### Perbaikan bug

- `b639b42` Tombol di Setting → Widget iPhone tidak lagi menempel: Salin skrip, Ganti token, dan Cabut token sebaris di semua ukuran, dan token baru tampil di bawahnya. Deploy: belum
- `fa89292` Skrip widget iPhone tidak lagi gagal saat pertama dijalankan. Skrip yang sudah ada di Scriptable perlu disalin ulang. Detail: [catatan](superpowers/fixes/2026-12-26-widget-simpanan-kosong.md). Deploy: belum

### Fitur

- `af7a56b` Widget iPhone lewat Scriptable: Sisa, Masuk, Keluar, pembanding bulan lalu, dan 3 transaksi terakhir, dengan ikon mata untuk menyembunyikan nominal. Token baca-saja dibuat dan dicabut di Setting. Tanpa perubahan struktur database. Detail: [panduan](widget-iphone.md), [spec](superpowers/specs/2026-12-26-widget-iphone-design.md). Deploy: belum
- `5195fc6` Pesan bot Telegram dirapikan: judul kartu tebal dan memuat statusnya ("Pengeluaran tersimpan"), keterangan tepat di bawahnya, tabel hanya untuk waktu, kategori, dan angka, serta peringatan dan petunjuk sebagai teks biasa. Contoh ketikan dan chat ID bisa disalin dengan sekali ketuk, dan petunjuk biaya admin tidak lagi memakai contoh pajak. Tombol, alur, dan hitungan tidak berubah. Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `5f7e89e` Warna aksen diganti dari kuningan pucat ke emas pekat, dan hijau serta merah dibuat lebih menyala. Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `ee937ea` Warna dark theme dirapikan memakai warna ikon app: kuningan untuk tombol utama, link, dan pilihan aktif; hijau untuk uang masuk; merah untuk minus, galat, dan hapus. Pengeluaran biasa memakai warna teks. Garis dan titik warna-warni di Setting serta gradasi biru di Resume dihapus. Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `6c4cc9f` Tampilan proporsional di iPhone 15 Pro, Legion Tab Gen 3, dan desktop: tombol lebih kecil dengan area ketuk tetap 44px, ikon di menu bawah, ringkasan dan filter Transaksi lebih ringkas, dan transaksi terakhir di samping Resume pada layar lebar. Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `418c839` Card 5 transaksi terakhir di halaman Resume, urut waktu dicatat; transaksi baru muncul tanpa muat ulang. Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `eb9ab4b` Bagian Per bulan dan Per kategori di Resume terlipat secara default. Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `2b17ef9..e05a4cd` Kategori transaksi (awalnya Living, Playing, Saving) yang dikelola di Setting: wajib untuk transaksi baru di web dan bot, dengan kolom dan filter di Transaksi, total per bulan di Resume, serta ikut di export, impor, template impor, dan Google Sheets. Detail: [spec](superpowers/specs/2026-12-26-kategori-design.md). Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `21f5ff2` Daftar tahun di Setting → Backup ke Google Sheets menjadi tabel ringkas, dan tiap tahun punya tombol **Sinkronkan** sendiri. Detail: [panduan](backup-google-sheets.md). Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26
- `16a285a..b5f5372` Backup transaksi ke Google Sheets, satu file per tahun dengan tab per bulan, sinkron otomatis atau lewat tombol di Setting. Sudah dicoba dengan Google sungguhan memakai data 2024. Detail: [panduan](backup-google-sheets.md). Deploy: lokal sejak 2026-12-26; VPS sejak 2026-12-26

### Dokumen

- Langkah lengkap memasang ulang atau memindahkan ketiga app ke VPS lain: mengambil data terbaru, menyiapkan VPS, prompt, isi ulang kunci, sampai verifikasi. Detail: [pindah-vps.md](pindah-vps.md)
- Cashflow aktif di VPS sejak 2026-12-26 bersama dua app BTC, dengan data pindahan dari lokal. Data di VPS sekarang yang utama, jadi perubahan database wajib lewat `database/update/`.
- Panduan VPS: Cashflow memakai alamat utama `<IP_VPS>.sslip.io`, dan app BTC memakai `btc-ai-bot.<IP_VPS>.sslip.io` dan `btc-trade-investment.<IP_VPS>.sslip.io`. Prompt agent menyesuaikan: `data/secret.key` tidak dibawa (token dan API key diisi ulang di Setting), dan swap dipasang dulu di VPS 2 GB. Detail: [deploy-vps.md](deploy-vps.md)
- Desain dan rencana kategori transaksi. Detail: [spec](superpowers/specs/2026-12-26-kategori-design.md), [plan](superpowers/plans/2026-12-26-kategori.md).
- Desain dan rencana backup transaksi ke Google Sheets, satu file per tahun. Detail: [spec](superpowers/specs/2026-12-26-backup-google-sheets-design.md), [plan](superpowers/plans/2026-12-26-backup-google-sheets.md).

## 2026-12-25

### Perbaikan bug

- `2e0a912` Update dan rollback di VPS berhenti bila backup gagal, dan dua backup dalam menit yang sama tidak lagi bentrok. Kedua panduan VPS sudah dicoba di Ubuntu 24.04. Detail: [catatan](superpowers/fixes/2026-12-25-update-lanjut-saat-backup-gagal.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `45e4278` Restore backup lama tidak lagi membuat aplikasi gagal start: perintah baru `scripts/db.py restore`, yang menyimpan isi sekarang dulu. Detail: [catatan](superpowers/fixes/2026-12-25-restore-backup-lama.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `3b26c97` Database yang menggantung tidak lagi menahan web dan bot; permintaan yang butuh database dijawab dengan pesan jelas. Detail: [catatan](superpowers/fixes/2026-12-25-kekurangan-kecil.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `3b26c97` Bot tidak lagi mengira "admin 100 orang" sebagai admin Rp 100, dan menerima "keluar 25000 500 gram gula". Detail: [catatan](superpowers/fixes/2026-12-25-kekurangan-kecil.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `3b26c97` Isian form transaksi kembali setelah login ulang bila sesi habis saat form terbuka. Detail: [catatan](superpowers/fixes/2026-12-25-kekurangan-kecil.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `3b26c97` Kartu Telegram yang gagal diperbarui ditampilkan ulang setelah Telegram pulih. Detail: [catatan](superpowers/fixes/2026-12-25-kekurangan-kecil.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `3b26c97` File impor diterima satu per satu, jadi beberapa pratinjau sekaligus tidak menumpuk di memori. Detail: [catatan](superpowers/fixes/2026-12-25-kekurangan-kecil.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- Biaya admin di bukti transfer tidak lagi mengurangi pemasukan, juga bila tipenya salah tap lalu dikoreksi; potongan yang diketik sendiri tetap dipakai (migrasi 0006). Form web membandingkan total di struk dengan hitungan setelah tipe dipilih. Detail: [spec bagian 6](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `scripts/local.sh db` berhenti sebelum mengubah apa pun bila nama database atau user MySQL sudah dipakai app lain.

### Fitur

- `7e0300e` Form Tambah di web memberi tahu bila transaksi mungkin sudah tercatat (tipe, nilai, dan hari sama), tanpa menghalangi simpan. Perlu restart aplikasi. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `7e0300e` Ikon Dompet untuk layar utama iPhone. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `927a5ab` Chart Performa per tahun punya ruang 30% di atas garis tertinggi (dan di bawah yang minus), jadi tidak mentok. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `a6373bc` Kotak cari di Transaksi: kata di keterangan atau nominal, di semua bulan. Perlu restart aplikasi. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `a6373bc` Daftar Transaksi dibagi 25 per halaman. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `f109e3f` Chart Masuk vs Keluar dan Performa per tahun terlipat saat halaman dibuka; garis performa melengkung halus. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `306c0bb` Chart Performa per tahun punya garis Sisa yang juga bisa dimatikan; sumbunya turun ke bawah nol bila Sisa minus. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `dbb4c7f` Resume punya chart garis Performa per tahun: semua tahun dalam satu chart, garis Masuk dan Keluar bisa dimatikan. Perlu restart aplikasi. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `dbb4c7f` Export CSV per tahun di Resume, dengan kolom yang sama seperti impor; mengimpornya lagi tidak menggandakan data. Perlu restart aplikasi. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `de5bcf9` Tombol mata di topbar mengganti semua angka uang di halaman dengan bintang; pilihannya diingat di perangkat itu. Isian form tetap memakai angka asli. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `0affc57` Ikon baru di menu dan tab browser: dompet emas di latar hitam. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `8e3950f` Transaksi bisa disaring: Semua, Pemasukan, atau Pengeluaran, dengan jumlahnya. Total di atas tetap total sebulan. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `8e3950f` Tabel, chart, dan kartu bulan berjalan menampilkan lingkaran berputar selama datanya dimuat. Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- Tampilan disesuaikan untuk Lenovo Legion Tab Gen 3 (tegak dan mendatar) dan iPhone 15 Pro: tombol dan isian minimal 44 px di layar sentuh, dan isi tidak tertutup Dynamic Island saat iPhone mendatar. Detail: [spec bagian 7](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- Resume dibuka dengan kartu bulan berjalan (sisa, masuk, keluar, dibanding bulan lalu sampai tanggal yang sama), dan transaksi dari gambar punya ikon i berisi token AI-nya (migrasi 0008). Detail: [spec bagian 7](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- Resume menampilkan token input dan output AI per bulan dan per tahun, dicatat setiap kali gambar dibaca (migrasi 0007). Detail: [spec bagian 7](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- Halaman diperbarui langsung lewat WebSocket, struk bisa diseret atau ditempel dengan progress, dan impor data lama menerima Excel (.xlsx) selain CSV. File yang diunggah tidak disimpan. Detail: [spec bagian 7 dan 8](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- Halaman Setting disamakan dengan BTC AI Bot: isian terlipat, toggle hapus token dan chat ID, beberapa koneksi AI yang bisa dikelola, serta kartu koneksi aktif dan tes Telegram di kanan. Koneksi AI lama dipindah otomatis (migrasi 0005). Detail: [spec bagian 7](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- Kartu bot punya tombol Pemasukan dan Pengeluaran (bukti transfer harus dipilih dulu), setting nama pemilik dihapus, dan form Tambah di web bisa diisi dari upload struk. Detail: [spec bagian 6 dan 7](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `47b4319..2e86b48` Versi pertama: struk, bukti transfer, atau slip gaji yang di-share ke bot Telegram (atau diketik) menjadi kartu yang baru tersimpan setelah ditekan Simpan; halaman Resume, Transaksi, dan Setting di web; setting dengan token dan API key terenkripsi; impor CSV data lama. Detail: [specs/2026-12-25-cashflow-design.md](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26
- `47b4319` Kerangka app Cashflow: login satu pengguna, halaman awal di port 8003, `/api/health`, migrasi database, dan skrip lokal. Detail: [specs/2026-12-25-cashflow-design.md](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: lokal sejak 2026-12-25; VPS sejak 2026-12-26

### Dokumen

- Panduan lokal dan VPS: nama database bawaan `cashflow`, sama dengan nama app. Restore di Mac memakai nama dari `.env`, supaya tidak menimpa database app lain. Detail: [deploy-local.md](deploy-local.md)
- `a2f5842`, `677538b` README, panduan deploy lokal dan VPS (baru dan berdampingan dengan kedua app BTC), prompt agent, panduan database, serta contoh service systemd dan Caddyfile. Detail: [deploy-vps-existing.md](deploy-vps-existing.md)
