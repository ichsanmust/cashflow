// Rupiah: tulisan penuh, angka singkat, isian form, dan total. Aturannya sama dengan cashflow/money.py.
export const MAX_AMOUNT = 999_999_999_999;

const dots = (digits) => digits.replace(/\B(?=(\d{3})+(?!\d))/g, ".");

export function formatRp(n) {
  return `${n < 0 ? "-" : ""}Rp ${dots(String(Math.abs(n)))}`;
}

const UNITS = [[1e3, "rb"], [1e6, "jt"], [1e9, "M"], [1e12, "T"]];

/** 150000 -> "150 rb", 10000000 -> "10,0 jt". Satu desimal untuk jt ke atas yang di bawah 100. */
export function shortRp(n) {
  const sign = n < 0 ? "-" : "";
  const v = Math.abs(n);
  if (v < 1000) return sign + v;
  let i = 0;
  while (i < UNITS.length - 1 && v >= UNITS[i + 1][0]) i++;
  // 999.999 dibulatkan jadi "1000 rb": naik ke satuan berikutnya
  if (i < UNITS.length - 1 && Math.round(v / UNITS[i][0]) >= 1000) i++;
  const [size, unit] = UNITS[i];
  const x = v / size;
  // ribuan tanpa desimal (150 rb), kecuali yang kecil: 1.500 -> "1,5 rb"
  const decimal = unit === "rb" ? x < 9.95 && v % 1000 !== 0 : x < 99.95;
  const text = decimal ? x.toFixed(1).replace(".", ",") : String(Math.round(x));
  return `${sign}${text} ${unit}`;
}

// bilangan polos, atau ribuan yang dikelompokkan dengan benar
const WRITTEN = /^(\d+|\d{1,3}(\.\d{3})+)$/;

/** "25000" atau "25.000" -> 25000; selain itu null. */
export function parseAmount(text) {
  const t = text.trim();
  if (!WRITTEN.test(t)) return null;
  const n = Number(t.replace(/\./g, ""));
  return n <= MAX_AMOUNT ? n : null;
}

/** Nominal yang tertulis benar tetapi melewati batas. */
export const tooLarge = (text) => WRITTEN.test(text.trim()) && parseAmount(text) === null;

/** Mengelompokkan isian saat diketik tanpa memindahkan kursor. `before` = isi sebelum suntingan ini.
 *  Titik hanya boleh disusun ulang kalau isi sebelumnya sudah nominal yang benar dan yang dimasukkan
 *  tidak membawa titik/koma; kalau tidak, "1.5" akan diam-diam menjadi 15. */
export function groupInput(input, ev, before) {
  const v = input.value;
  const type = ev.inputType || "";
  if (type.startsWith("insert")) {
    const data = ev.data ?? ev.dataTransfer?.getData("text/plain");
    if (!data || /[.,]/.test(data)) return;
  } else if (!type.startsWith("delete")) {
    return;   // urungkan/ulangi dan isian otomatis dibiarkan apa adanya
  }
  if ((before !== "" && !WRITTEN.test(before)) || !/^[\d.]*$/.test(v)) return;
  const kept = v.slice(0, input.selectionStart).replace(/\./g, "").length;
  const next = dots(v.replace(/\./g, ""));
  if (next === v) return;
  input.value = next;
  let pos = 0;
  for (let seen = 0; seen < kept; pos++) if (next[pos] !== ".") seen++;
  input.setSelectionRange(pos, pos);
}

export const amountText = (n) => dots(String(n));

/** Pemasukan dikurangi potongan; pengeluaran ditambah admin. */
export function total(type, amount, deduction) {
  return type === "in" ? amount - deduction : amount + deduction;
}
