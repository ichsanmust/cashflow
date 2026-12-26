# Desain: Kategori transaksi

Status: Sedang dikerjakan (mulai 2026-12-26; aktif di lokal, data lama dan Google Sheets selesai, tinggal coba bot Telegram)
Tanggal: 2026-12-26

Tanda **[P]** = keputusan pemilik. Tanda **[U]** = usulan Claude yang boleh dikoreksi.

## 1. Tujuan

Setiap pemasukan dan pengeluaran punya satu kategori: **Living**, **Playing**, atau **Saving** **[P]**. Kategori terlihat dan bisa disaring di mana pun transaksi tampil, dan totalnya per bulan ada di Resume **[P]**.

Ini mengganti butir "Kategori" di bagian Bukan tujuan pada [desain awal](2026-12-25-cashflow-design.md) dan [RENCANA](../../RENCANA.md).

### Bukan tujuan
- Anggaran per kategori, subkategori, atau lebih dari satu kategori per transaksi.
- AI menebak kategori dari struk. Pemilik yang memilih.
- Mengubah kategori banyak transaksi sekaligus dari web.

## 2. Pendekatan

| Pilihan | Kelebihan | Kekurangan |
|---|---|---|
| A. Tiga kategori tetap di kode | Paling sederhana | Menambah kategori perlu mengubah kode |
| **B. Tabel master, dikelola di Setting (dipilih) [P]** | Bisa ditambah dan diganti nama sendiri | Perlu halaman kelola dan aturan hapus |

## 3. Data [U]

- Tabel baru `categories`: `id`, `name` (unik tanpa membedakan huruf besar, maksimal 40 karakter), `active`. Migrasi mengisinya dengan Living, Playing, Saving.
- `transactions` dan `drafts` mendapat `category_id`, boleh kosong. Yang disimpan nomor kategorinya, jadi ganti nama langsung berlaku untuk semua transaksi.
- Semua kategori berlaku untuk pemasukan dan pengeluaran.

## 4. Kelola kategori di Setting

Bagian **Kategori** berisi tabel: nama, jumlah transaksi, dan tombol **[P]**. Aturannya **[U]**:

- **Tambah** dan **Ubah nama**: nama yang sama ditolak.
- **Hapus**: hanya bila belum pernah dipakai.
- **Nonaktifkan**: untuk yang sudah dipakai. Tidak muncul lagi sebagai pilihan, tetapi transaksi lamanya tetap memakainya dan tetap bisa disaring. Bisa diaktifkan lagi. Minimal satu kategori harus aktif.

## 5. Mencatat

Kategori **wajib** untuk transaksi baru, di web dan Telegram **[P]**.

- **Form web:** pilihan kategori di bawah tipe, tanpa pilihan awal, supaya tidak tersimpan salah karena terlewat. Transaksi lama yang kategorinya kosong tetap boleh disimpan kosong saat diedit; yang sudah berisi tidak bisa dikosongkan.
- **Telegram:** kartu mendapat tombol kategori di bawah tombol tipe, maksimal tiga per baris, dan baris `Kategori` di teksnya. Tombol Simpan muncul setelah tipe, nilai, dan kategori lengkap. Berlaku untuk struk maupun ketikan. Kartu yang dikirim sebelum pembaruan akan meminta kategori saat Simpan ditekan.
- Kategori yang dihapus atau dinonaktifkan selagi kartunya terbuka dianggap belum dipilih.

## 6. Menampilkan

- **Transaksi:** kolom Kategori, dan filter Semua / tiap kategori / Tanpa kategori. Bisa digabung dengan filter tipe dan pencarian. Seperti filter tipe sekarang, total di atas daftar tetap untuk seluruh bulan.
- **Resume:** bagian **Per kategori** untuk tahun yang dipilih: total setahun, lalu tabel bulan × kategori. Awalnya menampilkan Pengeluaran, dengan tombol untuk pindah ke Pemasukan. Keduanya tidak dijumlahkan, karena gaji berkategori Saving dan investasi berkategori Saving bukan hal yang sama. Kolom "Tanpa kategori" muncul bila ada isinya.

## 7. CSV, impor, dan template

- **Export CSV:** kolom Kategori setelah Tipe.
- **Impor:** kolom Kategori dikenali dari judulnya dan tidak wajib ada. Isi kosong boleh, dan pratinjau menyebut jumlahnya. Huruf besar kecil tidak dibedakan. Nama yang tidak ada di master ditandai salah, dengan alasan yang menyuruh menambahkannya di Setting. Transaksi yang sudah tercatat tetap dilewati walaupun kategorinya berbeda.
- **Template:** tombol **Download template** di menu Impor, file Excel berisi semua judul kolom dan satu baris contoh **[P]**. Keterangannya "Contoh, hapus baris ini", karena ikut terimpor bila tidak dihapus. Excel dipilih, bukan CSV, karena Excel berbahasa Indonesia memisahkan kolom CSV dengan titik koma.

## 8. Google Sheets

- Kolom Kategori setelah Tipe di semua tab.
- Pemilik memakai spreadsheet baru yang kosong untuk 2023 dan 2024 **[P]**. App tidak mengubah file berformat lama: sinkronnya berhenti dengan pesan supaya link-nya diganti ke spreadsheet baru. File lama tidak disentuh, jadi bisa disimpan sebagai arsip.
- Mengubah kategori satu transaksi memindahkan isi lamanya ke `Diedit`, seperti edit lain. Pengecualian **[U]**: kategori yang tadinya kosong, atau nama lamanya sudah tidak ada di master karena diganti nama, tidak dicatat. Tanpa ini, satu kali ganti nama bisa menambah ribuan baris ke `Diedit`.

## 9. Mengisi kategori data lama

- Pemasukan: Saving **[P]**.
- Pengeluaran: Claude memilah Living dan Playing dari keterangannya **[P]**. Usulannya ada di `data/kategori-usulan.xlsx`, satu baris per keterangan; file itu tidak masuk git. Pemilik bisa mengubah kolom Kategori sebelum diterapkan.
- Investasi ditandai Saving di usulan **[U]**.
- Diterapkan sekali setelah fitur aktif di lokal dan database di-backup, hanya ke transaksi yang kategorinya masih kosong. `updated_ts` tidak berubah. Dilakukan sebelum link spreadsheet baru diisi.

## 10. Deploy dan rollback

App masih di lokal: perubahan tabel lewat migrasi Alembic, tanpa file di `database/update/`. Backup penuh dibuat sebelum migrasi. Rollback: revert, lalu pulihkan backup itu; kategori yang diisi setelahnya ikut hilang.

## 11. Yang diuji

Kategori wajib di API dan kartu bot, tap ganda, kategori nonaktif di kartu terbuka, aturan hapus, ganti nama tanpa membanjiri `Diedit`, file Sheets berformat lama, impor dengan dan tanpa kolom kategori, export lalu impor ulang tidak menggandakan data, template dikenali penuh oleh pratinjau, dan total per kategori sama dengan total bulan.
