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

## 2026-12-25

### Fitur

- `47b4319` Kerangka app Cashflow: login satu pengguna, halaman awal di port 8003, `/api/health`, migrasi database, dan skrip lokal. Detail: [specs/2026-12-25-cashflow-design.md](superpowers/specs/2026-12-25-cashflow-design.md). Deploy: belum
