# Panduan Backup Transaksi ke Google Sheets

Transaksi bisa disalin ke Google Sheets sebagai cadangan. Satu file spreadsheet untuk satu tahun, dengan satu tab per bulan. Salinan hanya berjalan dari app ke Google. App tidak pernah mengubah data dari Sheets.

Desain lengkapnya ada di [spec](superpowers/specs/2026-12-26-backup-google-sheets-design.md).

---

## Sebelum mulai

- Pakai **akun Google pribadi**, bukan akun kantor. Akun kantor atau organisasi sering melarang pembuatan file kunci.
- Siapkan waktu sekitar 20 menit.
- Semua langkah di bawah dilakukan di browser, di komputer yang sama dengan app.

Istilah yang dipakai:

- **Project Google Cloud**: wadah untuk pengaturan akses. Cukup satu project untuk semua tahun.
- **Akun layanan**: akun "robot" milik project itu. App login sebagai akun ini, bukan sebagai Anda.
- **File kunci (.json)**: file yang berisi rahasia akun layanan. Siapa pun yang memegangnya bisa login sebagai akun itu.

---

## Bagian 1: Penyiapan awal (sekali saja)

### Langkah 1: Buat project

1. Buka [console.cloud.google.com](https://console.cloud.google.com/) dan login dengan akun Google pribadi.
2. Di bagian atas, klik nama project (atau pilihan project). Lalu klik **New Project**. Bila tombol itu tidak terlihat, buka menu **Manage resources** lalu klik **Create project**.
3. Isi **Project name**, misalnya `cashflow-backup`. Lalu klik **Create**.
4. Pastikan project itu dipilih di bagian atas sebelum lanjut.

Tidak perlu mengisi billing dan tidak perlu memberi peran apa pun.

### Langkah 2: Aktifkan Google Sheets API

1. Klik menu (tiga garis) di kiri atas.
2. Pilih **APIs & Services**, lalu **Library**.
3. Cari **Google Sheets API** dan klik.
4. Klik **Enable**.

### Langkah 3: Buat akun layanan

1. Klik menu (tiga garis), pilih **IAM & Admin**, lalu **Service Accounts**.
2. Klik **Create service account**.
3. Isi nama, misalnya `cashflow`. Console otomatis membuat ID dari nama itu. Biarkan.
4. Klik **Create and continue**.
5. Bagian peran bersifat opsional. **Jangan pilih peran apa pun.** Klik **Done**.

Akun layanan tanpa peran hanya bisa membuka spreadsheet yang Anda bagikan kepadanya (lihat Bagian 2).

### Langkah 4: Buat file kunci JSON

1. Di daftar **Service Accounts**, klik alamat email akun layanan yang tadi dibuat.
2. Buka tab **Keys**.
3. Klik **Add key**, lalu **Create new key**.
4. Pilih **Key type** **JSON**, lalu klik **Create**.
5. Browser mengunduh file `.json`. **File ini hanya bisa diunduh sekali.** Bila hilang, buat kunci baru dan hapus yang lama.
6. Catat alamat email akun layanan (bentuknya `nama@nama-project.iam.gserviceaccount.com`). Alamat ini dipakai di Bagian 2.

**Peringatan:**

- Pindahkan file `.json` dari folder **Downloads** ke tempat yang aman, lalu hapus salinan di Downloads setelah diunggah di Setting.
- Jangan pernah memasukkan file `.json` ke git, ke chat, atau ke folder yang dibagikan.

---

## Bagian 2: Menghubungkan spreadsheet

Ulangi langkah ini untuk setiap tahun. Satu file spreadsheet hanya untuk satu tahun.

1. Buka [Google Sheets](https://sheets.google.com/) dan klik **Blank** untuk membuat spreadsheet kosong.
2. Beri nama, misalnya `Cashflow 2026`.
3. Klik tombol **Share** di kanan atas.
4. Isi alamat email akun layanan dari Bagian 1 Langkah 4.
5. Ubah peran menjadi **Editor**, lalu klik **Send**. (Jangan pilih Viewer atau Commenter; app harus bisa menulis.)
6. Salin link dari address bar browser. Link ini dipakai di Setting.

Biarkan file itu kosong. App akan membuat tab-tabnya sendiri.

---

## Bagian 3: Mengisi Setting di app

1. Buka halaman **Setting** di app.
2. Buka bagian **Backup ke Google Sheets** (tertutup secara awal; klik judulnya untuk membuka).
3. Di **File kunci (.json)**, klik **Pilih file** dan pilih file `.json` dari Bagian 1. Setelah berhasil, tertulis **terisi**.
4. Baca alamat email yang ditampilkan di bawahnya. Pastikan spreadsheet sudah dibagikan ke alamat itu sebagai Editor.
5. Di daftar tahun, isi link spreadsheet untuk tahun itu di kotak yang sesuai.
6. Klik **Simpan**.
7. Klik **Sinkronkan sekarang** untuk semua tahun, atau **Sinkronkan** di baris satu tahun saja.
8. Tunggu sampai muncul waktu sinkron terakhir di setiap tahun. Buka spreadsheet itu di Google Sheets dan pastikan tab **Semua transaksi** dan tab bulan sudah terisi.

### Kolom Kategori

- Semua tab punya kolom **Kategori** tepat setelah **Tipe**.
- Mengganti nama kategori atau mengisi kategori yang kosong tidak masuk tab **Diedit**. Mengganti kategori satu transaksi yang sudah berisi masuk tab **Diedit**, seperti edit lain.

### Pilihan Sinkron otomatis

- **Sinkron otomatis** menyala: app menyalin setiap perubahan transaksi sendiri, sekitar 10 detik sampai 1 menit setelah perubahan.
- **Sinkron otomatis** mati: app hanya menyalin saat Anda menekan **Sinkronkan sekarang** (semua tahun) atau **Sinkronkan** di baris satu tahun.

Bila ingin mematikan pengiriman otomatis, hapus centang **Sinkron otomatis** lalu klik **Simpan**. Tombol **Sinkronkan sekarang** tetap ada.

### Bila sinkron berhenti karena rem pengaman

Bila lebih dari 10 transaksi akan hilang dari satu file, atau database kosong padahal file berisi, app tidak menulis apa pun. Setting menampilkan jumlahnya.

- Periksa dulu. Bila memang ingin menerima perubahan itu, klik **Tetap sinkronkan**.
- Bila tidak yakin, jangan klik. Isi spreadsheet tetap utuh selama Anda belum menyetujui; data bisa dipulihkan dari sana (lihat Bagian 6).

---

## Bagian 4: Setiap awal tahun

1. Di Google Sheets, buat spreadsheet kosong baru untuk tahun yang baru (Bagian 2).
2. Di Setting, isi link tahun baru di daftar tahun, lalu klik **Simpan**.
3. Klik **Sinkronkan sekarang**.

File tahun lalu tetap ada dan tetap diperbarui bila ada transaksi tahun itu. Tahun lalu tidak perlu dihapus.

Bila tahun punya transaksi tetapi belum punya link, Setting menulis **Belum ada link**. Transaksi tahun itu belum di-backup sampai linknya diisi. Setelah link diisi, semua transaksi tahun itu ikut pada sinkron berikutnya.

### Bila file dibuat sebelum ada kategori

File yang dibuat sebelum fitur kategori tidak punya kolom **Kategori**, dan app menolak menulis ke file itu. Ganti file-nya dengan spreadsheet baru yang kosong:

1. Buat spreadsheet kosong baru di Google Sheets (Bagian 2), lalu bagikan ke alamat akun layanan sebagai **Editor**.
2. Di Setting, ganti link tahun itu dengan link spreadsheet baru, lalu klik **Simpan**.
3. Klik **Sinkronkan** di baris tahun itu.

File lama boleh disimpan sebagai arsip. Tidak perlu dihapus.

---

## Bagian 5: Pesan error dan artinya

Pesan ini muncul di Setting, persis seperti tertulis di bawah. Bila pesan muncul, perbaiki sesuai penjelasannya, lalu klik **Sinkronkan sekarang**.

| Pesan di layar | Artinya dan yang dilakukan |
|---|---|
| `File kunci ditolak Google. Unggah file kunci akun layanan yang baru, dan pastikan jam komputer benar.` | Kunci dicabut, salah, atau jam komputer meleset. Buat kunci baru di Bagian 1 Langkah 4, unggah ulang, dan cek jam komputer. |
| `File kunci tidak bisa dipakai. Unggah file kunci akun layanan (.json) yang asli.` | File yang diunggah bukan file kunci akun layanan. Unggah file yang benar. |
| `Tidak boleh membuka spreadsheet. Bagikan spreadsheet ke <alamat email> sebagai Editor.` | Spreadsheet belum dibagikan ke akun layanan, atau perannya bukan Editor. Ulangi Bagian 2 Langkah 3 sampai 5. |
| `Spreadsheet tidak ditemukan. Periksa link-nya.` | Link salah, atau file sudah dihapus. Salin ulang link dari address bar. |
| `Link ini menunjuk file Excel, bukan Google Sheets. Silakan buat spreadsheet baru di Google Sheets, lalu pakai link-nya.` | File yang dibuka adalah Excel (.xlsx) di Google Drive. Buat spreadsheet baru dari Google Sheets (Bagian 2), lalu pakai link-nya. |
| `Google Sheets API belum diaktifkan di project Google Cloud. Aktifkan, tunggu beberapa menit, lalu coba lagi.` | Langkah Bagian 1 Langkah 2 belum selesai, atau belum berlaku. Aktifkan, tunggu beberapa menit, lalu coba lagi. |
| `Google sedang membatasi permintaan.` | Terlalu banyak permintaan dalam waktu singkat. Tunggu beberapa menit. Dalam mode otomatis app mencoba lagi sendiri. |
| `Google sedang tidak bisa dihubungi.` | Masalah jaringan atau gangguan Google. Cek koneksi internet. Dalam mode otomatis app mencoba lagi sendiri. |
| `Tab "<nama>" sudah ada dan isinya bukan dari app ini. Ganti nama tab itu, atau pakai spreadsheet baru yang kosong.` | Ada tab dengan nama yang sama tetapi isinya buatan Anda. Ganti nama tab itu di Google Sheets, atau pakai spreadsheet baru yang kosong. |
| `File untuk <tahun> berisi transaksi tahun <tahun lain>. Link-nya mungkin tertukar; periksa link tiap tahun.` | Link tahun itu menunjuk file tahun lain. Periksa daftar link di Setting. |
| `File kunci yang tersimpan tidak bisa dibuka. Unggah ulang file kunci.` | File `data/secret.key` di komputer app hilang atau berbeda, misalnya setelah pindah ke VPS. Unggah lagi file `.json`-nya. |
| `Belum ada link` | Tahun itu punya transaksi tetapi belum ada link. Isi linknya (Bagian 4). |

Bila pesan tidak ada di tabel ini, catat teks lengkapnya dan tanyakan kepada pengembang.

---

## Bagian 6: Memulihkan data

Ikuti langkah ini bila database hilang, atau bila ingin mengambil transaksi yang terhapus atau sudah diedit.

1. Buka file tahun yang ingin dipulihkan di Google Sheets.
2. Klik **File**, lalu **Download**, lalu **Microsoft Excel (.xlsx)**.
3. Di app, buka **Setting**, lalu bagian **Impor data lama**.
4. Unggah file `.xlsx` itu, periksa pratinjaunya, lalu klik **Impor**.
5. Tab **Semua transaksi** dipilih otomatis. Ulangi untuk setiap tahun, satu file per tahun.

Untuk transaksi yang terhapus atau isi lama sebelum diedit:

- Buka tab **Dihapus** atau **Diedit** di file unduhan.
- Impor memasukkan semua baris di tab yang diimpor. Jadi, **hapus dulu baris yang tidak perlu** dari file unduhan, lalu impor.
- Isi lama yang diimpor menjadi transaksi baru. Bila versi yang sekarang di app juga ada dan tidak dipakai, hapus sendiri di app.

Impor yang sudah pernah dilakukan dipakai apa adanya. Transaksi yang sudah tercatat tidak digandakan.

---

## Bagian 7: Mencabut kunci

Bila file kunci bocor atau tidak dipakai lagi:

1. Buka **console.cloud.google.com**, pilih project, lalu **IAM & Admin**, **Service Accounts**.
2. Klik alamat email akun layanan, buka tab **Keys**.
3. Hapus kunci yang bersangkutan.
4. Di Setting, unggah file kunci baru (atau kosongkan bila tidak dipakai lagi).

Bila ingin menghentikan akses sepenuhnya, hapus juga akun layanan itu, atau cabut akses Editor di setiap spreadsheet lewat **Share**.

---

## Catatan

- Data transaksi tersimpan di Google. Siapa pun yang punya akses ke spreadsheet bisa membacanya. Bagikan hanya ke akun layanan app.
- Backup ini bukan pengganti backup database. Backup penuh tetap dibuat dengan `scripts/db.py backup`.
- Sebelum memindahkan app ke VPS, matikan **Sinkron otomatis** di app lokal, dan jangan pakai tombol di app lokal lagi. Hanya satu aplikasi yang boleh mengisi file yang sama.
