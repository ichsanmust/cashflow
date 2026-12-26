# Rencana

Hal yang sudah dipertimbangkan tetapi belum dikerjakan. Tujuan app ini tetap: catatan cashflow yang simple.

## Berikutnya

1. **Salinan backup di luar VPS.** Sejak 2026-12-26 Cashflow jalan di VPS dengan backup harian (04:00 WIB, simpan 14 hari), tetapi filenya ada di VPS yang sama. Transaksi sudah punya salinan di Google Sheets ([panduan](backup-google-sheets.md)). Yang masih perlu diputuskan: ke mana backup penuh database disalin, supaya data tetap ada kalau VPS-nya hilang.

## Kalau nanti terasa perlu

- **Widget iPhone lewat Scriptable** (dicatat atas permintaan pemilik, dikerjakan setelah VPS). Web app tidak bisa membuat widget sendiri. Scriptable adalah aplikasi gratis di App Store yang menjalankan skrip kecil sebagai widget.
  - Isi widget: Sisa, Masuk, dan Keluar bulan ini; diketuk membuka halaman Resume.
  - Yang perlu dibuat di app: satu alamat baca-saja yang hanya memberi tiga angka itu, dengan token khusus yang dibuat dan dicabut di Setting. Bukan password login, dan tidak bisa mengubah data.
  - Yang perlu diingat: iPhone yang menentukan kapan widget diperbarui, jadi angkanya bisa terlambat; dan angkanya terlihat di layar utama.
- **Ringkasan bulanan di Telegram.** Satu pesan tiap tanggal 1: Masuk, Keluar, dan Sisa bulan lalu.

## Sengaja tidak ditambahkan

- Anggaran, banyak dompet, target tabungan: setiap pencatatan jadi butuh keputusan tambahan. Untuk total per hal tertentu, pakai kotak cari di Transaksi.

Kategori sudah ada (Living, Playing, Saving), lihat [desain kategori](superpowers/specs/2026-12-26-kategori-design.md).
