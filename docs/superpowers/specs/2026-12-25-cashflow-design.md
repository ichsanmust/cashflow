# Desain: App Cashflow

Status: Selesai (2026-12-25, commit `47b4319..8ee215a`; aktif di lokal, VPS sejak 2026-12-26)
Tanggal: 2026-12-25

Tanda **[P]** = keputusan pemilik. Tanda **[U]** = usulan Claude yang boleh dikoreksi.

## 1. Tujuan

Pemilik mencatat pemasukan dan pengeluaran pribadi lewat Google Form yang tersambung ke Google Spreadsheet. Karena sebagian besar transaksinya cashless, bukti transaksi sudah ada sebagai gambar di iPhone. App ini membuat pencatatan cukup dengan share gambar itu, tanpa mengetik ulang isinya, lalu menampilkan resume bulanan dan tahunan.

**Berhasil jika:** share struk dari iPhone sampai tersimpan hanya butuh beberapa tap, dan angka resume bisa dipercaya.

**Gagal jika:** app terasa lebih repot daripada Google Form, atau hasil baca AI yang salah tersimpan tanpa sempat dicek.

### Bukan tujuan
- Kategori, anggaran, multi-rekening, saldo rekening, multi-pengguna, dan mata uang asing. *(Catatan 2026-12-26: kategori sudah ditambahkan, lihat [desain kategori](2026-12-26-kategori-design.md).)*
- Sinkron ke Google Spreadsheet setelah impor awal. Diganti oleh [desain backup ke Google Sheets](2026-12-26-backup-google-sheets-design.md).
- App native iPhone atau Shortcut (bisa ditambahkan nanti).

## 2. Pendekatan

| Pilihan | Kelebihan | Kekurangan |
|---|---|---|
| **Bot Telegram + web (dipilih) [P]** | Cek dan simpan di chat, tanpa setup di iPhone | Gambar melewati server Telegram, perlu memilih chat |
| Shortcut iPhone + web | Tap paling sedikit | Setup di tiap iPhone, lebih sulit dicek saat gagal |
| App iPhone native | Paling mulus | Akun developer berbayar, paling rumit |

## 3. Batasan

- Satu VPS dengan BTC AI Bot dan BTC Crypto Trade and Investment **[P]**. Keduanya tidak boleh terganggu.
- Simpel **[P]**.
- Token bot Telegram diisi di menu Setting **[P]**.
- Repo sendiri dengan teknologi yang sama: Python 3.11+, FastAPI, SQLAlchemy, Alembic, MySQL, HTML/JS tanpa framework, satu proses dan satu worker **[U]**.

## 4. Data dan perhitungan

Satu transaksi:

| Isian | Wajib | Keterangan |
|---|---|---|
| Waktu | ya | Ditampilkan dalam WIB (Asia/Jakarta) **[U]** |
| Tipe | ya | Pemasukan atau Pengeluaran |
| Keterangan | ya | Teks bebas |
| Nilai | ya | Rupiah bulat, lebih dari 0 |
| Potongan / admin | tidak | Rupiah bulat, 0 atau lebih; default 0 |
| Keterangan potongan | tidak | Misalnya "pajak", "admin" |

Aplikasi yang menghitung total **[P]**:

- **Pemasukan:** total = nilai − potongan. Contoh: 1.000.000 − 30.000 = **970.000**.
- **Pengeluaran:** total = nilai + potongan/admin. Contoh: 10.000 + 1.000 = **11.000**.

Aturan tambahan **[U]**:
- Potongan pemasukan tidak boleh melebihi nilai.
- Total tidak disimpan; selalu dihitung dari nilai dan potongan oleh satu fungsi yang dipakai bot, web, dan resume.
- Belanja dengan diskon atau promo: nilai = yang dibayar, dan potongan kosong. Diskon tidak masuk isian potongan karena di pengeluaran isian itu menambah.
- Bulan ditentukan dari waktu transaksi dalam WIB, bukan waktu input.

Resume: **Masuk** = jumlah total pemasukan, **Keluar** = jumlah total pengeluaran, **Sisa** = Masuk − Keluar. Sisa tidak dibawa ke bulan berikutnya.

## 5. Bot Telegram

Bot baru, terpisah dari bot app BTC **[U]**. Bot membaca pesan dengan long polling, jadi tidak butuh webhook.

### 5.1 Struk
1. Pemilik share gambar ke chat bot. Yang diterima: foto, file gambar (JPG, PNG, WebP), dan PDF tanpa password sampai 3 halaman **[U]**. PDF diubah menjadi gambar dulu; ini berguna untuk slip gaji.
2. Bot membalas "Membaca struk…", lalu menggantinya dengan kartu:

```
Pemasukan
Gaji Desember
Waktu    : 25 Des 2026, 09:00
Kategori : Living
Nilai    : Rp 1.000.000
Potongan : Rp 30.000 (pajak)
Total    : Rp 970.000

[Simpan]  [Ubah]  [Batal]
```

   Kalau gambar dikirim dengan caption, caption dipakai sebagai Keterangan **[U]**.
3. **Simpan** menyimpan transaksi. Tap dua kali tetap menghasilkan satu transaksi.
4. **Ubah** menampilkan tombol per isian. Tipe langsung berganti; isian lain diketik, lalu kartu diperbarui.
5. **Batal** membuang draf.

Tidak ada yang masuk resume sebelum **Simpan** ditekan. Draf bertahan saat app restart dan dihapus setelah 7 hari. Beberapa gambar sekaligus menghasilkan satu kartu per gambar.

### 5.2 Ketik manual
Format: `masuk|keluar <nilai> <keterangan> [potongan|admin <nilai> [keterangan]]`, dibaca oleh aturan di kode, bukan AI.

- `keluar 25rb makan siang`
- `masuk 1jt gaji potongan 30rb pajak`
- `keluar 10.000 transfer admin 1000`

Nilai menerima `25000`, `25.000`, `25rb`, `25k`, `1jt`, dan `1,5jt`. Waktunya saat pesan dikirim. Hasilnya kartu yang sama. Teks yang tidak dikenali dibalas dengan contoh format.

### 5.3 Akses
- Bot hanya melayani chat pribadi dengan chat ID yang ada di Setting; pesan dan tombol dari akun lain diabaikan.
- Selama chat ID masih kosong, bot hanya membalas `/start` dengan chat ID pengirim supaya mudah disalin ke Setting.

## 6. Pembacaan gambar

AI mengembalikan JSON: jenis dokumen, waktu, keterangan, nilai, potongan, keterangan potongan, dan total yang tercetak. Isian yang tidak terbaca dikosongkan, bukan ditebak.

- **Bukti transfer:** pemilik selalu memilih sendiri lewat tombol **Pemasukan** atau **Pengeluaran** di kartu; Simpan baru muncul setelah dipilih. Bila yang dipilih Pemasukan, biaya admin di bukti itu tidak dihitung karena dibayar pengirim (keputusan pemilik saat uji coba 2026-12-25, karena nama penerima sering tidak sama dengan nama pemilik).
- **Slip gaji:** nilai = total pendapatan kotor, potongan = jumlah semua potongan.
- **Pengeluaran dengan admin terpisah:** nilai = nominal pokok, potongan = admin. Kalau hanya ada total, nilai = total dan potongan kosong.
- **Waktu tidak terbaca:** memakai waktu pesan, dan kartu memberi tanda. Tanggal tanpa jam memakai 12:00.
- **Tipe:** struk belanja langsung Pengeluaran dan slip gaji langsung Pemasukan; keduanya bisa diganti di kartu. Selain itu pemilik memilih dulu.
- **Nilai kosong:** tombol Simpan tidak muncul sampai diisi. Keterangan kosong diisi "Tanpa keterangan".
- **Total hitungan berbeda dari total tercetak:** kartu menampilkan peringatan, tetapi tetap bisa disimpan.
- **Kemungkinan dobel:** gambar yang sama pernah disimpan, atau ada transaksi dengan tipe, nilai, dan hari yang sama. Kartu menampilkan peringatan, tetapi tetap bisa disimpan.

Tulisan di gambar diperlakukan sebagai data, dan jawaban AI divalidasi oleh kode sebelum menjadi draf.

Gambar tidak disimpan di VPS **[U]**; aslinya tetap ada di chat Telegram. Isi struk terkirim ke Telegram dan penyedia AI yang dipilih.

## 7. Halaman web

Semua halaman butuh login dan nyaman dibuka di iPhone.

Tampilannya disamakan dengan BTC AI Bot dan BTC Crypto Trade and Investment **[P]**: warna, font, header, kartu, tombol, tabel, form, dan warna chart memakai gaya yang sama. Komponen baru dibuat hanya bila kedua app itu tidak punya padanannya.

### Resume (halaman utama)
```
2026 ▾        Masuk 120 jt   Keluar 85 jt   Sisa 35 jt
[ chart batang Masuk vs Keluar, Jan–Des ]

Bulan      Masuk     Keluar    Sisa
Desember   10,0 jt   7,2 jt    2,8 jt   >
November   10,0 jt   6,9 jt    3,1 jt   >
```
Pilihan tahun berisi tahun yang punya data dan tahun berjalan. Tap satu bulan membuka daftar transaksinya. Di daftar, angka tampil penuh dalam rupiah.

**Token AI (ditambahkan 2026-12-25):** di bawah daftar bulan tampil berapa kali AI membaca gambar serta token input dan outputnya, setahun dan per bulan, menurut waktu gambarnya dikirim. Dicatat per panggilan di tabel `ai_usage`, termasuk yang gagal atau tidak jadi disimpan karena tetap ditagih. Tombol tes di Setting tidak dihitung.

**Kartu bulan berjalan dan token per transaksi (ditambahkan 2026-12-25):** paling atas di Resume tampil bulan ini (tidak ikut pilihan tahun): sisa, persen pemasukan yang terpakai, masuk, dan keluar, dibanding bulan lalu sampai tanggal yang sama. Di Transaksi, yang berasal dari gambar punya ikon i berisi token input dan output, dicocokkan lewat `source_hash` di `ai_usage`. File yang dibaca beberapa kali dijumlahkan.

**Perangkat (ditambahkan 2026-12-25):** sama dengan BTC AI Bot: iPhone 15 Pro (393px), Lenovo Legion Tab Gen 3 (tegak 800px, mendatar 1280px), dan laptop. Di layar sentuh, tombol dan isian minimal 44px.

### Transaksi
Daftar satu bulan, terbaru di atas, dengan total bulan itu. Ada tombol tambah (form manual), ubah, dan hapus dengan konfirmasi. Form menampilkan total yang langsung dihitung. Saat menambah, pemilik bisa mengunggah gambar atau PDF (maksimal 10 MB): AI mengisi form, pemilik mengecek lalu menyimpan. Filenya tidak disimpan.

### Setting
- **Telegram:** token bot, chat ID, saklar "Bot aktif", dan tombol **Tes kirim Telegram**. Berlaku tanpa restart.
- **Koneksi AI:** beberapa koneksi (nama, tipe API OpenAI atau Anthropic, alamat, model, thinking, API key) yang bisa ditambah, diubah, dihapus, dites, dan dipilih dengan **Pakai**; satu yang dipakai untuk membaca struk. Sama dengan BTC AI Bot (keputusan pemilik 2026-12-25; sebelumnya satu koneksi).
- **Susunan:** seperti BTC AI Bot. Kiri: grup terlipat dengan ringkasan (Telegram, Kelola koneksi AI) dan impor yang juga terlipat; token dan chat ID dihapus dengan toggle lalu Simpan. Kanan: koneksi AI yang dipakai dengan tombol tes, tes Telegram dan status bot, ganti password.
- **Impor data lama** dan **ganti password**.

Token, chat ID, dan API key tidak pernah dikirim balik ke browser. Token dan API key disimpan terenkripsi.

### Data langsung dan upload (ditambahkan 2026-12-25)

- **WebSocket `/ws`:** halaman yang terbuka memperbarui diri setiap ada transaksi baru, diubah, atau dihapus, dari web, bot, maupun impor; status bot di Setting juga langsung berubah. Isi kabarnya hanya tanda dan progress; data tetap diambil lewat API yang memeriksa login. Terputus: menyambung sendiri, lalu mengambil data terbaru.
- **Area file:** klik, seret, atau tempel (Ctrl/Cmd+V). Di halaman Transaksi, file yang diseret atau ditempel tanpa membuka form langsung membuka form Tambah.
- **Progress:** pengiriman file, tahap baca AI (lamanya tidak bisa diperkirakan, jadi yang tampil detik berjalan), dan jumlah baris impor.
- **File tidak disimpan:** struk dan file impor hanya ada di memori selama diproses.

## 8. Impor data lama **[U]**

Pemilik mengunduh spreadsheet sebagai Excel (.xlsx) atau CSV dan mengunggahnya di Setting; bila Excel-nya punya beberapa sheet, sheet yang judul kolomnya cocok dipilih otomatis dan bisa diganti. Sel Excel yang berisi pecahan (125.999 yang diketik sebagai ribuan di sheet berbahasa Inggris) ditolak dan dilaporkan, bukan ditebak; kolom waktu yang mencampur tanggal asli dan teks diberi peringatan. File hanya diproses di memori dan tidak disimpan. Halaman menampilkan pratinjau, pencocokan kolom, pilihan format tanggal (hari/bulan atau bulan/hari), jumlah baris yang siap, dan baris yang bermasalah beserta alasannya. Data baru masuk setelah pemilik menekan **Impor**.

Baris bermasalah dilewati dan dilaporkan. Baris yang sudah ada di database dengan waktu, tipe, keterangan, dan nilai yang sama juga dilewati, jadi file aman diunggah ulang. Baris kembar di dalam file yang sama tetap masuk semua.

## 9. Kalau ada yang gagal

| Kejadian | Yang terjadi |
|---|---|
| AI gagal, lambat, atau jawabannya rusak | Coba ulang sekali, lalu bot memberi tahu dan menampilkan contoh ketik manual |
| Koneksi AI belum diisi | Bot meminta mengisinya di Setting; ketik manual tetap jalan |
| File tidak didukung, terlalu besar, atau PDF berpassword | Bot menjelaskan alasannya |
| App mati | Pesan yang masih ditahan Telegram (paling lama 24 jam) diproses saat app hidup lagi; yang lebih lama perlu di-share ulang |
| Token salah, atau dipakai dua app sekaligus | Status dan penyebabnya tampil di Setting; web tetap jalan |

Token yang sama tidak bisa dibaca dua app sekaligus. Saat app sudah di VPS, "Bot aktif" di Mac dimatikan.

## 10. Yang dipakai ulang

- **Dari BTC Crypto Trade and Investment:** login, sesi, pengaman request, setting, notifier, migrasi, skrip database, gaya tampilan, dan pola dokumen deploy.
- **Dari BTC AI Bot:** enkripsi rahasia dan klien AI. Klien itu sekarang hanya mengirim teks, jadi perlu ditambah dukungan gambar.
- Nama cookie sesi harus berbeda dari kedua app itu, karena cookie di localhost tidak membedakan port.

### Aturan kerja: `CLAUDE.md` **[P]**
Isinya disamakan dengan kedua project BTC: branch dulu dan merge setelah disetujui, changelog dan catatan bug fix, status spec/plan/fix, model per task, perubahan database (lokal atau VPS), dan menjalankan test sebelum minta merge. Struktur `docs/superpowers/` dan `docs/CHANGELOG.md` juga sama.

Yang disesuaikan hanya bagian khusus trading **[U]**:
- Task "Sulit" di sini: perhitungan total dan resume, prompt dan validasi hasil baca AI, alur draf dan tap ganda, polling Telegram, dan impor data lama.
- Yang tidak boleh di-commit: rahasia, kunci enkripsi, backup database, CSV transaksi, serta gambar struk dan slip gaji.

## 11. Deploy

| | Nilai **[U]** |
|---|---|
| Folder project di Mac **[P]** | `~/Web Programming/experiment/cashflow` |
| Port | `127.0.0.1:8003` |
| Alamat | `https://<IP_VPS>.sslip.io` (alamat utama; app BTC di `btc-ai-bot.<IP_VPS>.sslip.io` dan `btc-trade-investment.<IP_VPS>.sslip.io`) |
| Folder, user Linux, service | `/opt/cashflow`, `cashflow`, `cashflow` |
| Database | `cashflow`, user `cashflow_user` |

Dokumen deploy disamakan dengan kedua project BTC **[P]**:

| File | Isi |
|---|---|
| `docs/deploy-local.md` | Menjalankan di Mac |
| `docs/deploy-vps.md` | VPS baru yang masih kosong |
| `docs/deploy-vps-existing.md` | VPS yang sudah menjalankan app lain; ini yang dipakai untuk rencana sekarang |
| `docs/prompt-agent-vps.md` | Prompt untuk Claude CLI di VPS: deploy pertama dan update rutin |
| `database/README.md` | Backup dan update database |

### Ketiga app saling melindungi **[P]**

Berlaku dua arah: memasang, meng-update, atau melepas satu app tidak boleh mengganggu dua lainnya. Peta berikut ditulis sama di panduan ketiga repo:

| App | Port | Folder | User Linux | Service | Database |
|---|---|---|---|---|---|
| BTC AI Bot | 8001 | `/opt/btc-ai-bot` | `btcbot` | `btc-ai-bot` | `btc_ai_bot` |
| BTC Crypto Trade and Investment | 8002 | `/opt/btc-trade-investment` | `btcti` | `btc-trade-investment` | `btc_trade_investment` |
| Cashflow | 8003 | `/opt/cashflow` | `cashflow` | `cashflow` | `cashflow` |

- Folder, user, service, database, `.env`, kunci enkripsi, blok Caddy, cron, dan backup app lain tidak disentuh atau dibaca.
- Kesehatan app lain yang terpasang dicek sebelum dan sesudah deploy, update, dan rollback. Kalau sebelumnya sehat lalu berubah, berhenti dan lapor.
- User database tiap app hanya punya akses ke database-nya sendiri.
- Service cashflow dibatasi memorinya (512 MB) supaya pembacaan PDF atau gambar tidak menghabiskan RAM milik bot trading **[U]**.
- Perubahan di kedua repo BTC hanya dokumen, dikerjakan di branch masing-masing, dan di-merge setelah disetujui pemilik. Kode dan setting trading tidak berubah.

Blok Caddy ditambahkan tanpa mengubah blok lama. Port, RAM, dan disk dicek sebelum pemasangan. Backup database harian memakai pola app BTC, dan kunci enkripsi ikut dibackup terpisah.

## 12. Pengujian

- Otomatis: perhitungan total, batas bulan WIB, pembacaan teks manual, validasi jawaban AI, alur draf termasuk tap ganda, akses chat ID, impor CSV, login, dan API. Telegram dan AI diganti tiruan.
- Manual sebelum dianggap selesai: beberapa struk, bukti transfer, dan slip gaji asli milik pemilik lewat bot sungguhan. File ini tidak masuk git.

## 13. Diserahkan ke pembangun

Struktur modul, nama tabel, isi prompt AI, pustaka PDF, ukuran gambar yang dikirim ke AI, pustaka chart, dan detail tampilan yang mengikuti app BTC.
