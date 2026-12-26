# Skrip widget gagal saat pertama dijalankan

Status: Diperbaiki (commit `fa89292`); di `main` sejak 2026-12-26, belum aktif di VPS

- **Gejala:** skrip pertama kali dijalankan di Scriptable (iPhone, 2026-12-26 19:29) berhenti dengan `cashflow-widget.json does not exist`, lalu `TypeError: null is not an object (evaluating 'isi.data')`. Widget tidak tampil.
- **Akar masalah:** file simpanan belum ada saat pertama dijalankan. `FileManager.readString` di Scriptable mengembalikan `null` untuk file yang tidak ada, bukan melempar error, sehingga `JSON.parse(null)` menghasilkan `null` dan tidak tertangkap `catch`. Scriptable tiruan di test melempar error, jadi test lolos.
- **Perbaikan:** `bacaSimpanan` memeriksa `fileExists` dulu, dan isi yang kosong dianggap belum ada (`cashflow/web/static/widget-scriptable.js`). Tiruannya disamakan dengan Scriptable asli (`tests/scriptable_stub.js`).
- **Dampak:** hanya widget iPhone. Token, data, dan halaman web tidak terpengaruh.
- **Verifikasi:** dengan tiruan yang sudah benar, 14 test gagal dengan error yang sama sebelum perbaikan dan lolos sesudahnya. Di iPhone: belum dicoba.
- **Rollback:** `git revert fa89292`.
- **Pelajaran:** tiruan harus meniru perilaku aslinya saat gagal, bukan hanya saat berhasil. Skrip yang sudah disalin ke iPhone tidak ikut diperbarui; harus disalin ulang.
