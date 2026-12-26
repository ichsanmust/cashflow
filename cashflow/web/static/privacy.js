// Tombol mata di topbar: angka uang di halaman diganti bintang. Pilihannya diingat di perangkat ini.
import { formatRp, shortRp } from "/static/money.js";

const KEY = "cashflow-hide";
const STARS = "*****";
const watchers = new Set();

function read() {
  try { return localStorage.getItem(KEY) === "1"; } catch { return false; }   // penyimpanan bisa ditolak browser
}
let on = read();

export const isHidden = () => on;

/** Pengganti formatRp dan shortRp untuk angka yang ditampilkan. Isian form tetap memakai angka asli. */
export const rp = (n) => (on ? `Rp ${STARS}` : formatRp(n));
export const rpShort = (n) => (on ? STARS : shortRp(n));

/** Persentase juga membocorkan perbandingan masuk dan keluar. */
export const percent = (text) => (on ? "**%" : `${text}%`);

/** Warna sisa: merah hanya saat minus; saat angka disembunyikan, merahnya juga tidak ditunjukkan. */
export const signClass = (n) => (on || !n ? "" : n < 0 ? "down" : "");

/** Panggil fn setiap pilihan berubah, supaya halaman menggambar ulang angkanya. */
export const onPrivacy = (fn) => watchers.add(fn);

function apply(next) {
  if (next === on) return;
  on = next;
  for (const fn of watchers) fn();
}

export function togglePrivacy() {
  try { localStorage.setItem(KEY, on ? "0" : "1"); } catch { /* berlaku sampai halaman dimuat ulang */ }
  apply(!on);
}

// diubah di tab lain
addEventListener("storage", (ev) => { if (ev.key === KEY || ev.key === null) apply(read()); });
