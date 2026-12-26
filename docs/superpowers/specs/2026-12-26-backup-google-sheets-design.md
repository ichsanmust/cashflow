# Desain: Backup transaksi ke Google Sheets

Status: Sedang dikerjakan (Task 1 sampai 7 selesai 2026-12-26; Task 8, percobaan dengan Google sungguhan, belum)
Tanggal: 2026-12-26

Tanda **[P]** = keputusan pemilik. Tanda **[U]** = usulan Claude yang boleh dikoreksi.

## 1. Tujuan

Google Sheets menjadi salinan cadangan transaksi **[P]**. Hanya data transaksi yang perlu di-backup **[P]**, dengan satu file spreadsheet per tahun dan satu tab per bulan di dalamnya **[P]**.

**Berhasil jika:** database hilang, dan semua transaksi bisa kembali dengan mengunduh file tiap tahun dari Google Sheets lalu mengimpornya.

**Gagal jika:** kesalahan di app (transaksi terhapus, database kosong) ikut menghapus isi backup, atau backup berhenti tanpa diketahui pemilik.

### Bukan tujuan
- Mengubah data app dari Sheets. Arahnya hanya app → Sheets.
- Backup setting, koneksi AI, pemakaian AI, draf, dan login. Itu tetap tugas `scripts/db.py backup`.
- Mencatat setiap langkah edit. Yang masuk ke tab `Diedit` adalah isi yang terakhir ada di Sheets. Bila satu transaksi diedit beberapa kali di antara dua sinkron, versi di tengahnya tidak tercatat.

Ini mengganti butir "Sinkron ke Google Spreadsheet setelah impor awal" di bagian Bukan tujuan pada [desain awal](2026-12-25-cashflow-design.md).

## 2. Pendekatan

| Pilihan | Kelebihan | Kekurangan |
|---|---|---|
| **A. App menulis langsung lewat akun layanan Google (dipilih) [P]** | Otomatis; akses app terbatas ke file yang dibagikan | Penyiapan awal di Google Cloud agak panjang |
| B. Skrip di dalam spreadsheet yang menerima data dari app | Tanpa Google Cloud | Alamatnya terbuka di internet, hanya dijaga kode rahasia |
| C. Backup penuh database ke Google Drive | Paling lengkap | Tidak bisa dibaca langsung; pulih lewat terminal |

Pemilik memilih A karena hanya transaksi yang ingin di-backup.

## 3. Isi spreadsheet [U]

Setiap tahun (WIB) punya file spreadsheet sendiri **[P]**. Pemilik membuat file kosong, membagikannya ke email akun layanan, lalu mengisi link-nya untuk tahun itu di Setting. App tidak membuat file sendiri, karena akun layanan tidak punya ruang simpan di Google Drive pribadi. File kunci dan akun layanannya sama untuk semua tahun.

Di setiap file, app membuat tab berikut. Isinya hanya transaksi tahun itu:

| Tab | Isi |
|---|---|
| `Semua transaksi` (selalu paling kiri) | Semua transaksi tahun itu, terlama dulu. Kolom: Waktu, Tipe, Keterangan, Nilai, Potongan, Keterangan potongan, ID, Dicatat |
| `2026-12`, `2026-11`, ... | Satu tab per bulan (WIB) yang punya transaksi. Masuk, Keluar, dan Sisa di atas, lalu tabelnya dengan kolom Total |
| `Diedit` **[P]** | Isi lama transaksi yang diedit di app: kolom yang sama dengan `Semua transaksi`, ditambah Diedit pada. Hanya bertambah |
| `Dihapus` (paling kanan) | Transaksi yang sudah dihapus di app: kolom yang sama dengan `Semua transaksi`, ditambah Dihapus pada. Hanya bertambah |

Contoh tab bulanan:

```
Masuk    8.000.000
Keluar      77.500
Sisa     7.922.500

Waktu                Tipe         Keterangan  Nilai      Potongan  Keterangan potongan  Total
2026-12-01 09:00:00  Pemasukan    Gaji        8.000.000                                 8.000.000
2026-12-03 12:10:00  Pengeluaran  Makan          75.000     2.500  Admin                   77.500
```

- `Semua transaksi` paling kiri karena impor otomatis memilih tab pertama yang judul kolomnya dikenali.
- `Semua transaksi` dan tab bulanan selalu sama dengan isi app saat sinkron terakhir **[P]**.
- Total dihitung dengan `cashflow.money.total`, bukan rumus di Sheets.
- Waktu ditulis sebagai teks `YYYY-MM-DD HH:MM:SS`, supaya tidak bergantung pada bahasa spreadsheet. Nilai ditulis sebagai angka.
- Keterangan selalu ditulis sebagai teks, sehingga isi struk yang diawali `=` tidak menjadi rumus.
- Tab buatan app diberi peringatan saat diedit. Editan di `Semua transaksi` dan tab bulanan bisa tertimpa. Tab lain milik pemilik tidak disentuh.
- Bulan yang semua transaksinya dihapus: tabnya tetap ada, tabelnya kosong.

### Pergantian tahun dan link

- Tahun yang punya transaksi tetapi belum punya link tidak di-backup. Setting menandainya **Belum ada link**. Dalam mode otomatis, bot mengirim satu pesan saat transaksi pertama di tahun berjalan tercatat dan tahun itu belum punya link, setelah file kunci dan minimal satu link terisi. Tahun lampau tanpa link cukup ditandai di Setting.
- Setelah link diisi, semua transaksi tahun itu ikut pada sinkron berikutnya, termasuk yang dicatat sebelum link ada.
- Satu file hanya untuk satu tahun: link yang sama ditolak untuk tahun lain. Bila `Semua transaksi` di file itu berisi transaksi tahun lain, sinkron tahun itu berhenti dengan pesan bahwa link-nya mungkin tertukar.
- Mengganti link: file baru diisi lengkap, file lama dibiarkan. Isi `Diedit` dan `Dihapus` di file lama tidak dipindahkan.
- File tahun lalu tetap diperbarui bila transaksi tahun itu berubah.

## 4. Kapan sinkron berjalan

Ada pilihan **Sinkron otomatis** di Setting **[P]**. Tombol **Sinkronkan sekarang** selalu ada, baik otomatis menyala maupun mati **[P]**. Awalnya pilihan ini menyala, dan mulai bekerja setelah file kunci dan link satu tahun diisi. Rincian di bawah ini **[U]**.

**Otomatis menyala:**
- Setelah transaksi ditambah, diubah, dihapus, atau diimpor, dari web maupun bot. Perubahan beruntun digabung: app menunggu sekitar 10 detik sejak perubahan terakhir, paling lama 1 menit.
- Setiap kali app dinyalakan, supaya perubahan yang belum terkirim saat app mati tidak terlewat. Begitu juga saat pilihan ini baru dinyalakan.
- Bila gagal karena jaringan, batas pemakaian, atau gangguan Google: dicoba lagi setelah 1 menit, lalu jedanya digandakan sampai paling lama 1 jam.
- Bila gagal karena kunci ditolak, spreadsheet belum dibagikan, atau tidak ditemukan: berhenti dan menunggu perbaikan pemilik, perubahan baru, atau tombol.

**Otomatis mati:**
- App hanya menghubungi Google saat tombol ditekan. Bila gagal, alasannya ditampilkan dan tidak dicoba lagi sendiri.
- Setting menampilkan "Ada perubahan yang belum disinkronkan" bila ada transaksi yang berubah sejak sinkron terakhir.

**Keduanya:**
- Tombol menyinkronkan semua tahun yang punya link dan menulis ulang semua tab bulanannya. Sinkron otomatis hanya membuka file tahun yang berubah dan hanya menulis tab bulan yang isinya berubah.
- Setiap tahun berdiri sendiri: masalah di satu file tidak menahan file lain.
- Hanya satu sinkron berjalan pada satu waktu. Dalam mode otomatis, perubahan yang masuk di tengah jalan memicu satu sinkron lagi.
- Menyimpan transaksi tidak pernah menunggu atau gagal karena Google.

## 5. Menjaga isi backup [U]

1. Sebelum menulis satu file, app membaca `Semua transaksi` di file itu dan membandingkannya dengan seluruh database, bukan hanya tahun itu.
2. Baris yang ada di Sheets tetapi tidak ada lagi di database ditambahkan ke `Dihapus`. Transaksi dianggap sama bila ID dan Dicatat-nya sama. Bila tidak ada yang cocok, dibandingkan tipe, waktu, keterangan, dan nilainya, seperti pada impor. Dengan begitu, memulihkan data lewat impor (yang memberi ID baru) tidak memenuhi tab `Dihapus`.
3. Baris yang ID dan Dicatat-nya sama tetapi isinya berbeda berarti sudah diedit. Isi lamanya ditambahkan ke `Diedit`, lalu isi barunya ditulis di `Semua transaksi` dan tab bulanannya **[P]**. Menyimpan tanpa mengubah isi tidak dihitung sebagai edit. Bila pemilik mengedit `Semua transaksi` langsung di Sheets, isi editannya juga masuk ke `Diedit` sebelum tertimpa.
4. Dalam satu file, penambahan ke `Diedit` dan `Dihapus` serta penulisan ulang tab lain dikirim dalam satu permintaan yang berhasil semua atau gagal semua. Percobaan ulang tidak menggandakan baris, karena perbandingannya dimulai lagi dari isi Sheets.
5. **Rem pengaman:** bila lebih dari 10 transaksi akan hilang dari satu file dalam satu sinkron, atau database kosong padahal file itu berisi, app tidak menulis apa pun ke file itu. Setting menampilkan jumlahnya, dengan tombol **Tetap sinkronkan**. Persetujuan itu hanya berlaku untuk jumlah yang ditampilkan; bila jumlahnya bertambah, app bertanya lagi.
6. **Pindah tahun:** transaksi yang tanggalnya diedit ke tahun lain dihitung sebagai edit, bukan hapus. Isi lamanya masuk ke `Diedit` di file tahun lama, dan isi barunya ke file tahun baru. File tahun baru ditulis lebih dulu; bila gagal atau belum punya link, file tahun lama tetap diperbarui dan tahun baru ditandai bermasalah atau belum ada link.
7. Bila tab dengan nama yang sama sudah ada tetapi judul kolomnya bukan buatan app, sinkron berhenti dengan pesan, bukan menimpanya.

Hanya satu aplikasi yang boleh mengisi file-file ini. Saat pindah ke VPS, sinkron otomatis di aplikasi lokal dimatikan dulu dan tombolnya tidak dipakai lagi; ini ditulis di panduan.

## 6. Halaman Setting [U]

Bagian baru **Backup ke Google Sheets**, tertutup seperti bagian Impor data lama:

```
Backup ke Google Sheets     Otomatis · Sinkron terakhir 5 Jan 2027, 10:15
  File kunci (.json) [ Pilih file ]   terisi
  Bagikan setiap spreadsheet sebagai Editor ke:
    cashflow@nama-proyek.iam.gserviceaccount.com       [Salin]
  [x] Sinkron otomatis

  2027  [ https://docs.google.com/spreadsheets/d/... ]  [Buka]
        5 Jan 2027, 10:15 (manual) · 6 transaksi
  2026  [ https://docs.google.com/spreadsheets/d/... ]  [Buka]
        31 Des 2026, 21:40 (otomatis) · 412 transaksi
  2025  [ isi link spreadsheet ]
        Belum ada link · 380 transaksi belum di-backup

  [Simpan]  [Sinkronkan sekarang]
```

- Daftar tahun: tahun berjalan, semua tahun yang punya transaksi, dan semua tahun yang sudah punya link, terbaru di atas.
- Email akun layanan diambil dari file kunci setelah diunggah.
- Info sinkron terakhir **[P]** ditampilkan per tahun dan berisi waktu berhasil terakhir, caranya (otomatis atau manual), dan jumlah transaksinya. Sebelum pernah berhasil: "Belum pernah". Judul bagian memuat mode (**Otomatis** atau **Manual**) dan waktu sinkron terakhir dari semua tahun, jadi terlihat tanpa membuka bagian ini.
- Bila satu tahun gagal, status di judul menjadi **Bermasalah**, dan di baris tahun itu ada alasan dan langkah perbaikannya dalam Bahasa Indonesia. Waktu berhasil terakhir tetap ditampilkan.
- Hanya dalam mode otomatis: bila backup satu tahun sudah gagal lebih dari 24 jam, atau rem pengaman aktif, bot mengirim satu pesan ke pemilik. Pesan berikutnya baru dikirim setelah tahun itu sempat pulih lalu bermasalah lagi.

## 7. Keamanan

- File kunci disimpan terenkripsi dengan `secret_box`, seperti token bot. Isinya tidak pernah dikirim balik ke browser dan tidak ditulis ke log.
- App hanya bicara dengan alamat Google yang ditulis tetap di kode. Alamat di dalam file kunci dan di link yang diisi pemilik tidak dipakai; dari setiap link hanya diambil ID spreadsheet-nya.
- Akun layanan tidak diberi peran apa pun di proyek Google Cloud. Aksesnya hanya ke spreadsheet yang dibagikan kepadanya.
- Data transaksi tersimpan di Google. Siapa pun yang diberi akses ke spreadsheet bisa membacanya.

## 8. Memulihkan data

1. Buka file tahun yang ingin dipulihkan di Google Sheets: File → Download → Microsoft Excel (.xlsx).
2. Di Setting → Impor data lama: unggah file itu, periksa pratinjau, lalu impor. Tab `Semua transaksi` terpilih otomatis. Ulangi untuk tahun lain, satu file per tahun.
3. Bila yang dicari transaksi terhapus atau isi lama sebelum diedit, pilih tab `Dihapus` atau `Diedit`. Isi lama masuk sebagai transaksi baru, jadi versi yang sekarang perlu dihapus sendiri bila tidak dipakai. Impor memasukkan semua isi tab, jadi hapus dulu baris yang tidak diperlukan dari file unduhan.

Impor yang sudah ada dipakai apa adanya. Transaksi yang sudah tercatat tidak digandakan.

## 9. Untuk pelaksana

- Tidak ada tabel atau kolom baru. Kunci, pilihan otomatis, dan daftar link per tahun disimpan di `settings`; status sinkron per tahun dan sidik isi tiap bulan di `bot_state`. Jadi tidak ada migrasi dan tidak perlu file `database/update/`.
- Pemicu memakai kejadian setelah commit seperti di `cashflow/events.py`. Proses latar dinyalakan dan dihentikan di lifespan `create_app`, seperti `Poller`.
- Tidak perlu pustaka baru: token Google dibuat dengan `cryptography` dan dikirim dengan `httpx`, keduanya sudah dipakai.
- Panduan penyiapan ditulis di `docs/backup-google-sheets.md`: buat proyek, aktifkan Google Sheets API, buat akun layanan, unduh kunci, bagikan spreadsheet. Langkahnya dicek ke dokumentasi Google saat ditulis.
- Risiko: akun Google milik kantor atau organisasi bisa melarang pembuatan file kunci. Panduan menyarankan akun Google pribadi.

### Pengujian
- Test otomatis memakai Google tiruan, tanpa jaringan: tambah, ubah (isi lama masuk `Diedit` sekali saja), hapus, pindah bulan, mode manual tidak menghubungi Google tanpa tombol, impor banyak, gagal lalu dicoba lagi, balasan hilang setelah data tertulis, rem pengaman, tab yang bukan buatan app, pindah tahun, tahun tanpa link, link tertukar, satu file gagal sementara yang lain berhasil, dan app mati sebelum sinkron.
- Test bolak-balik: isi `Semua transaksi` dijadikan .xlsx, diimpor ke database kosong, dan hasilnya sama dengan data asal, termasuk keterangan yang diawali `=` dan transaksi kembar.
- Sebelum merge: satu percobaan nyata dengan spreadsheet pemilik, termasuk mengunduh .xlsx dari Google dan melihat pratinjau impornya.
