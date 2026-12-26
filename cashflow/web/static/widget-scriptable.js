// Widget Cashflow untuk Scriptable (iPhone, ukuran sedang).
// Token tidak ditulis di sini: diminta saat skrip pertama dijalankan, lalu disimpan di Keychain iPhone.
const ALAMAT = "__ALAMAT__";
const KUNCI = "cashflow-widget-token";
const SEGARKAN_MENIT = 15;   // permintaan ke iPhone; waktu pastinya iPhone yang menentukan

const WARNA = { latar: "#131312", teks: "#eeece6", lembut: "#bfbbb1", redup: "#969187", aksen: "#ffb300", masuk: "#1fd17f", minus: "#ff8278" };
const BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];

// ---- simpanan di iPhone: mode mata dan angka terakhir ----
const fm = FileManager.local();
const FILE = fm.joinPath(fm.documentsDirectory(), "cashflow-widget.json");

function bacaSimpanan() {
  if (!fm.fileExists(FILE)) return {};   // pertama kali dijalankan
  try { return JSON.parse(fm.readString(FILE)) || {}; } catch (e) { return {}; }
}
function simpan(isi) { fm.writeString(FILE, JSON.stringify(isi)); }

// ---- teks ----
const titik = (n) => String(Math.abs(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const penuh = (n) => (n < 0 ? "-" : "") + titik(n);

/** 850000 -> "850.000", 7340000 -> "7,34 jt" */
function singkat(n) {
  if (Math.abs(n) < 1e6) return penuh(n);
  const satuan = [[1e6, "jt"], [1e9, "M"], [1e12, "T"]];
  let i = 0;
  while (i < 2 && Math.abs(n) >= satuan[i + 1][0]) i++;
  const teks = (x) => x.toFixed(x < 99.995 ? 2 : 0);
  let x = Math.abs(n) / satuan[i][0];
  if (i < 2 && Number(teks(x)) >= 1000) x = Math.abs(n) / satuan[++i][0];
  return `${n < 0 ? "-" : ""}${teks(x).replace(".", ",")} ${satuan[i][1]}`;
}

function pembanding(d) {
  const [tahun, bulan] = d.month.split("-").map(Number);
  const akhir = new Date(tahun, bulan - 1, 0);   // hari terakhir bulan lalu
  const sampai = Math.min(d.day, akhir.getDate());
  const kapan = `${sampai === 1 ? "1" : `1–${sampai}`} ${BULAN[akhir.getMonth()].slice(0, 3)}`;
  if (!d.prev_out) return `Tidak ada pengeluaran pada ${kapan}`;
  const persen = Math.round((Math.abs(d.out - d.prev_out) / d.prev_out) * 100);
  if (persen === 0) return `Keluar hampir sama dengan ${kapan}`;
  return `Keluar ${titik(persen)}% lebih ${d.out < d.prev_out ? "sedikit" : "banyak"} dari ${kapan}`;
}

function jamTeks(ms) {
  const t = new Date(ms), dua = (n) => String(n).padStart(2, "0");
  const jam = `${dua(t.getHours())}.${dua(t.getMinutes())}`;
  return t.toDateString() === new Date().toDateString() ? jam : `${t.getDate()} ${BULAN[t.getMonth()].slice(0, 3)} ${jam}`;
}

const potong = (teks, maks) => (teks.length > maks ? `${teks.slice(0, maks - 1).trimEnd()}…` : teks);

// ---- tampilan ----
function tulis(wadah, teks, ukuran, warna, tebal) {
  const t = wadah.addText(teks);
  t.font = tebal ? Font.semiboldSystemFont(ukuran) : Font.systemFont(ukuran);
  t.textColor = new Color(warna);
  t.lineLimit = 1;
  t.minimumScaleFactor = 0.6;
  return t;
}

function baris(wadah, kiri, kanan, warnaKiri, warnaKanan) {
  const b = wadah.addStack();
  b.centerAlignContent();
  tulis(b, kiri, 13, warnaKiri);
  b.addSpacer();
  tulis(b, kanan, 13, warnaKanan);
}

function alamatSkrip(aksi) {
  const url = URLScheme.forRunningScript();
  return aksi ? `${url}${url.includes("?") ? "&" : "?"}aksi=${aksi}` : url;
}

function kosong() {
  const w = new ListWidget();
  w.backgroundColor = new Color(WARNA.latar);
  w.setPadding(15, 16, 13, 16);
  w.refreshAfterDate = new Date(Date.now() + SEGARKAN_MENIT * 60000);
  return w;
}

function widgetPesan(teks, url) {
  const w = kosong();
  w.url = url;
  tulis(w, "Cashflow", 15, WARNA.teks, true);
  w.addSpacer(6);
  const t = tulis(w, teks, 13, WARNA.lembut);
  t.lineLimit = 4;
  return w;
}

function widgetIsi(d, jam, tampil) {
  const w = kosong();
  w.url = `${ALAMAT}/`;
  const uang = (teks, tutup) => (tampil ? teks : tutup);
  const warna = (kode) => (tampil ? kode : WARNA.teks);   // warna juga membocorkan tanda plus dan minus

  const atas = w.addStack();
  const kiri = atas.addStack();
  kiri.layoutVertically();
  kiri.size = new Size(126, 0);
  tulis(kiri, `Sisa ${BULAN[Number(d.month.slice(5)) - 1]}`, 13, WARNA.redup);
  const sisa = kiri.addStack();   // baris selebar kolom, supaya semuanya rata kiri
  tulis(sisa, uang(penuh(d.net), "••••••"), 23, warna(d.net < 0 ? WARNA.minus : WARNA.teks), true);
  sisa.addSpacer();
  kiri.addSpacer(6);
  baris(kiri, "Masuk", uang(singkat(d.in), "••••"), WARNA.redup, warna(WARNA.masuk));
  kiri.addSpacer(3);
  baris(kiri, "Keluar", uang(singkat(d.out), "••••"), WARNA.redup, WARNA.teks);

  atas.addSpacer(22);
  const kanan = atas.addStack();
  kanan.layoutVertically();
  const kepala = kanan.addStack();   // seluruh baris bisa diketuk, bukan hanya ikonnya
  kepala.centerAlignContent();
  kepala.url = alamatSkrip("mata");
  tulis(kepala, "Terakhir", 13, WARNA.redup);
  kepala.addSpacer();
  const ikon = kepala.addImage(SFSymbol.named(tampil ? "eye" : "eye.slash").image);
  ikon.imageSize = new Size(20, 16);
  ikon.tintColor = new Color(WARNA.aksen);
  if (!d.latest.length) {
    kanan.addSpacer(7);
    baris(kanan, "Belum ada transaksi", "", WARNA.lembut, WARNA.teks);
  }
  for (const t of d.latest) {
    const masuk = t.type === "in";
    const nominal = uang(`${masuk ? "+" : ""}${penuh(t.total)}`, "••••");
    kanan.addSpacer(7);
    baris(kanan, potong(t.description, Math.max(6, 22 - nominal.length)), nominal, WARNA.teks, warna(masuk ? WARNA.masuk : WARNA.teks));
  }

  w.addSpacer();
  const bawah = w.addStack();
  bawah.centerAlignContent();
  tulis(bawah, pembanding(d), 12, WARNA.lembut);
  bawah.addSpacer(8);
  bawah.addSpacer();
  tulis(bawah, jamTeks(jam), 12, WARNA.redup);
  return w;
}

// ---- data ----
class TokenDitolak extends Error {}

async function ambil(token) {
  const req = new Request(`${ALAMAT}/api/widget`);
  req.headers = { Authorization: `Bearer ${token}`, Accept: "application/json" };
  req.timeoutInterval = 15;
  const teks = await req.loadString();
  const kode = req.response.statusCode;
  if (kode === 401) throw new TokenDitolak("Token ditolak");
  if (kode !== 200) throw new Error(`HTTP ${kode}`);
  return JSON.parse(teks);
}

async function buatWidget() {
  const isi = bacaSimpanan();
  if (!Keychain.contains(KUNCI)) return widgetPesan("Ketuk untuk memasukkan token widget.", alamatSkrip());
  try {
    isi.data = await ambil(Keychain.get(KUNCI));
    isi.jam = Date.now();
    simpan(isi);
  } catch (e) {
    if (e instanceof TokenDitolak) {
      simpan({ tampil: isi.tampil });   // akses sudah dicabut: angka lama ikut dihapus
      return widgetPesan("Token tidak berlaku lagi. Ketuk untuk memasukkan token baru.", alamatSkrip("token"));
    }
    if (!isi.data) return widgetPesan("Cashflow belum bisa dihubungi. Dicoba lagi nanti.", `${ALAMAT}/`);
  }
  return widgetIsi(isi.data, isi.jam, isi.tampil === true);
}

/** Meminta token di dalam app Scriptable; false kalau dibatalkan. */
async function mintaToken(pesan) {
  const a = new Alert();
  a.title = "Token widget Cashflow";
  a.message = pesan;
  a.addSecureTextField("Token");
  a.addAction("Simpan");
  a.addCancelAction("Batal");
  if ((await a.presentAlert()) !== 0) return false;
  const token = a.textFieldValue(0).trim();
  if (!token) return false;
  try {
    await ambil(token);
  } catch (e) {
    if (e instanceof TokenDitolak) return mintaToken("Token itu ditolak. Salin lagi dari Setting, bagian Widget iPhone.");
    // server sedang tidak bisa dihubungi: token tetap disimpan dan diperiksa saat widget diperbarui
  }
  Keychain.set(KUNCI, token);
  return true;
}

// ---- jalan ----
if (config.runsInWidget) {
  Script.setWidget(await buatWidget());
} else {
  const aksi = args.queryParameters.aksi;
  if (aksi === "mata") {
    const isi = bacaSimpanan();
    isi.tampil = isi.tampil !== true;
    simpan(isi);
  }
  if (aksi === "token" || !Keychain.contains(KUNCI)) await mintaToken("Tempel token dari Setting, bagian Widget iPhone.");
  const w = await buatWidget();
  Script.setWidget(w);
  await w.presentMedium();
}
Script.complete();
