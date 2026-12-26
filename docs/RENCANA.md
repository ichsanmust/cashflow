# Rencana

Hal yang sudah dipertimbangkan tetapi belum dikerjakan. Tujuan app ini tetap: catatan cashflow yang simple.

## Berikutnya

1. **Backup otomatis.** Di lokal, backup hanya ada kalau `scripts/db.py backup` dijalankan sendiri. Panduan VPS sudah memasang backup harian (simpan 14 hari). Transaksi sudah punya salinan di Google Sheets ([panduan](backup-google-sheets.md)), tetapi backup penuh database tetap perlu. Yang masih perlu diputuskan: salinan di luar VPS, supaya data tetap ada kalau VPS-nya hilang.
2. **Pindah ke VPS.** Di lokal, bot hanya membalas selama laptop dan aplikasinya menyala. Cashflow dipasang pertama di VPS baru, di alamat utama: [`deploy-vps.md`](deploy-vps.md). Dua app BTC menyusul di VPS yang sama. Sekaligus membereskan nomor 1 dan membuat app bisa dibuka dari iPhone.

## Kalau nanti terasa perlu

- **Widget iPhone lewat Scriptable** (dicatat atas permintaan pemilik, dikerjakan setelah VPS). Web app tidak bisa membuat widget sendiri. Scriptable adalah aplikasi gratis di App Store yang menjalankan skrip kecil sebagai widget.
  - Isi widget: Sisa, Masuk, dan Keluar bulan ini; diketuk membuka halaman Resume.
  - Yang perlu dibuat di app: satu alamat baca-saja yang hanya memberi tiga angka itu, dengan token khusus yang dibuat dan dicabut di Setting. Bukan password login, dan tidak bisa mengubah data.
  - Yang perlu diingat: iPhone yang menentukan kapan widget diperbarui, jadi angkanya bisa terlambat; dan angkanya terlihat di layar utama.
- **Ringkasan bulanan di Telegram.** Satu pesan tiap tanggal 1: Masuk, Keluar, dan Sisa bulan lalu.

## Sengaja tidak ditambahkan

- Anggaran, banyak dompet, target tabungan: setiap pencatatan jadi butuh keputusan tambahan. Untuk total per hal tertentu, pakai kotak cari di Transaksi.

Kategori sudah ada (Living, Playing, Saving), lihat [desain kategori](superpowers/specs/2026-12-26-kategori-design.md).
