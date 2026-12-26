# Widget iPhone lewat Scriptable

Widget ukuran sedang berisi Sisa, Masuk, dan Keluar bulan ini, pembanding dengan bulan lalu, dan 3 transaksi yang terakhir dicatat. Nominalnya tersembunyi sejak awal.

## Pasang
1. Pasang **Scriptable** dari App Store.
2. Buka Cashflow di iPhone, masuk ke **Setting → Widget iPhone**, lalu tekan **Salin skrip**.
3. Di Scriptable, tekan **+**, tempel skripnya, dan beri nama `Cashflow`.
4. Kembali ke Setting, tekan **Buat token**, lalu **Salin token**.
5. Jalankan skrip `Cashflow` di Scriptable dan tempel tokennya. Contoh widgetnya langsung tampil.
6. Di layar utama, tahan lama, tambahkan widget **Scriptable** ukuran sedang. Tahan widget itu, pilih **Edit Widget**, lalu pilih skrip `Cashflow`.

## Pakai
- Ketuk baris **Terakhir** (ada ikon matanya): Scriptable terbuka, nominal ditampilkan atau disembunyikan, dan isi widget langsung terlihat di sana. Widget di layar utama menyusul saat iPhone memperbaruinya.
- Ketuk bagian lain: halaman Resume.
- Jam di kanan bawah adalah waktu datanya diambil. Skrip meminta pembaruan tiap 15 menit, tetapi iPhone yang menentukan waktunya.

## Token
- Hanya bisa membaca isi widget; tidak bisa login atau mengubah data. Tidak ada masa berlaku.
- iPhone hilang atau token bocor: **Setting → Widget iPhone → Cabut token**.
- Ganti password tidak mencabut token ini.

## Bila bermasalah
| Yang tampil | Yang dilakukan |
|---|---|
| Token tidak berlaku lagi | Buat token baru di Setting, ketuk widget, lalu tempel. |
| Cashflow belum bisa dihubungi | Cek alamat Cashflow di Safari. Widget mencoba lagi sendiri. |
| Jamnya lama | iPhone belum memperbarui widget, atau server tidak bisa dihubungi. Jalankan skripnya di Scriptable untuk mengecek. |
| Alamat Cashflow berubah (misalnya pindah VPS) | Salin skrip lagi dari Setting di alamat baru dan ganti isi skrip lama. Token lama tetap berlaku bila databasenya ikut dipindah. |
