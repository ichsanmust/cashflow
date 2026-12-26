# Desain: Widget iPhone lewat Scriptable

Status: Sedang dikerjakan (Task 4 selesai; tinggal dicoba di iPhone)
Tanggal: 2026-12-26

Tanda **[P]** = keputusan pemilik. Tanda **[U]** = usulan Claude yang boleh dikoreksi.

## 1. Tujuan

Melihat keadaan bulan ini dari layar utama iPhone tanpa membuka app, tanpa memperlihatkan nominal ke orang di sekitar.

### Bukan tujuan
- Widget Android, layar kunci, ukuran kecil, kategori, grafik, dan total tahunan.
- Mencatat atau mengubah transaksi dari widget.

## 2. Pendekatan

| Pilihan | Kelebihan | Kekurangan |
|---|---|---|
| **A. Scriptable, ikon mata membuka Scriptable sebentar (dipilih) [P]** | Gratis, tanpa app sendiri | Widget bisa terlambat berubah setelah mata diketuk |
| B. Scriptable tanpa ikon mata | Paling sederhana | Nominal hanya bisa dilihat di Resume |
| C. App iOS sendiri | Mata bekerja langsung di widget | App terpisah, pasang ulang tiap 7 hari atau akun developer berbayar |

## 3. Tampilan (ukuran sedang) [P]

- Kiri: Sisa bulan ini paling besar, lalu Masuk dan Keluar.
- Kanan: ikon mata dan 3 transaksi yang terakhir dicatat.
- Bawah: Keluar dibanding bulan lalu sampai tanggal yang sama, dan jam data diambil.
- Hijau hanya untuk uang masuk. Sisa merah saat minus. Saat tersembunyi, tanda dan warnanya juga tidak terlihat.
- Nominal tersembunyi sejak awal. Nama transaksi dan persentase tetap terlihat.
- Ketuk baris mata: Scriptable terbuka, mode berganti, dan isi widget langsung ditampilkan di sana. Ketuk bagian lain: Resume.
- Internet mati: angka terakhir tetap tampil dengan jam lamanya.

## 4. Data dan token [U]

- `GET /api/widget` hanya menerima `Authorization: Bearer <token>`, tidak menerima cookie login. Token itu tidak berlaku di alamat lain dan tidak bisa mengubah data.
- Satu token. Yang disimpan hanya sha256-nya, di tabel `settings` (`widget_token`), jadi tidak ada perubahan struktur database.
- Token dibuat, diganti, dan dicabut di Setting, dan hanya ditampilkan sekali. Tidak ada masa berlaku.
- Di iPhone, token disimpan di Keychain, bukan di dalam skrip. Token yang ditolak menghapus angka yang tersimpan di iPhone.
