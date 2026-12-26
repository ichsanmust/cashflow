# Widget iPhone Implementation Plan

Status: Sedang dikerjakan (Task 4 selesai; tinggal dicoba di iPhone)

**Goal:** Widget sedang di iPhone berisi Sisa, Masuk, Keluar, pembanding, dan 3 transaksi terakhir, dengan nominal yang bisa disembunyikan.

**Architecture:** `cashflow/widget.py` mengurus token dan data; `web/widget_api.py` alamatnya. Skrip Scriptable adalah file statis tanpa rahasia; Setting mengisi alamat app saat skrip disalin.

**Spec:** [`docs/superpowers/specs/2026-12-26-widget-iphone-design.md`](../specs/2026-12-26-widget-iphone-design.md)

Dikerjakan langsung di sesi utama.

## Review Focus

1. Token salah, dicabut, atau diganti: 401, dan angka lama di iPhone dihapus (Task 1, 3).
2. Cookie login tidak membuka `/api/widget`, dan token widget tidak membuka alamat lain (Task 1).
3. Bulan lalu lebih pendek, atau tanpa pengeluaran: kalimat pembanding tetap benar (Task 3).
4. Server mati: angka terakhir dengan jam lama, atau pesan bila belum pernah ada (Task 3).
5. Mode tersembunyi tidak membocorkan nominal, tanda plus/minus, atau warna (Task 3).

## Task 1: Token dan alamat baca-saja
Tingkat: sedang · Model: sonnet. File: `cashflow/widget.py`, `cashflow/web/widget_api.py`, `cashflow/web/app.py`, `tests/test_widget_api.py`

- [x] `widget.create(s, now) -> str`, `revoke(s)`, `status(s) -> dict`, `valid(s, token) -> bool`, `data(s, now) -> dict`
- [x] `GET /api/widget` (Bearer); `GET/POST/DELETE /api/widget/token` (login, Origin untuk perubahan)

## Task 2: Kartu Widget iPhone di Setting
Tingkat: sedang · Model: sonnet. File: `settings.html`, `settings.js`, `widget.js`, `app.css`, `tests/test_pages.py`

- [x] Buat, ganti, dan cabut token; Salin token; Salin skrip

## Task 3: Skrip Scriptable
Tingkat: sedang · Model: sonnet. File: `static/widget-scriptable.js`, `tests/test_widget_script.py` (dijalankan node dengan Scriptable tiruan)

## Task 4: Panduan dan catatan
Tingkat: gampang · Model: haiku. File: `docs/widget-iphone.md`, README, RENCANA, changelog, tabel status

## Task 5: Coba di iPhone bersama pemilik
- [ ] Widget tampil, mata mengganti mode, dan seberapa cepat widget ikut berubah
