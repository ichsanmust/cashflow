// Resume: total setahun, chart per bulan dan per tahun, tabel bulan yang punya data, per kategori, dan export CSV.
import { amountText } from "/static/money.js";
import { drawChart, hideTips } from "/static/charts.js";
import { isHidden, onPrivacy, percent, rp, rpShort, signClass } from "/static/privacy.js";
import { api, busy, download, el, errorText, initShell, live, loadError, loading, MONTHS, wibNow } from "/static/shell.js";

const $ = (id) => document.getElementById(id);
const thisYear = Number(wibNow().slice(0, 4));
const asked = new URLSearchParams(location.search).get("year");
const view = { year: /^20\d\d$/.test(asked || "") ? Number(asked) : thisYear, data: null, token: 0,   // data null: angka belum tampil
  catType: "out" };   // tipe yang tampil di Per kategori; pemasukan dan pengeluaran tidak pernah dijumlahkan

// ---- chart --------------------------------------------------------------------------------
const lines = new Set(["in", "out", "net"]);   // garis yang tampil di chart performa

function renderCharts() {
  const d = view.data;
  if (!d) return;
  if (!$("chart-sec").hidden) {
    drawChart($("chart"), { type: "bar", label: `Masuk dan keluar per bulan, ${d.year}`,
      points: d.months.map((m) => ({ ...m, title: `${MONTHS[m.month - 1]} ${d.year}`, short: MONTHS[m.month - 1].slice(0, 3) })) });
  }
  if (!$("years-sec").hidden) {
    drawChart($("years-chart"), { type: "line", label: "Masuk, keluar, dan sisa per tahun", shown: [...lines],
      points: d.yearly.map((y) => ({ ...y, title: y.year === thisYear ? `${y.year} (sampai sekarang)` : String(y.year), short: String(y.year) })) });
  }
}

function paintLines() {
  for (const btn of $("years-lines").children) btn.setAttribute("aria-pressed", String(lines.has(btn.dataset.line)));
}

// ---- angka --------------------------------------------------------------------------------
function tile(label, value, cls) {
  return el("div", { class: "cyc-tile" }, el("span", { class: "cyc-tile-lbl", text: label }),
    el("span", { class: `cyc-tile-main num ${cls}`, text: rpShort(value) }));
}

function monthRow(year, m) {
  const href = `/transactions?month=${year}-${String(m.month).padStart(2, "0")}`;
  const name = MONTHS[m.month - 1];
  return el("tr", { class: "pick", onclick: (ev) => { if (!ev.target.closest("a")) location.assign(href); } },
    el("td", {}, el("a", { href, text: name })),
    el("td", { class: "r num", text: rpShort(m.in) }),
    el("td", { class: "r num", text: rpShort(m.out) }),
    el("td", { class: `r num ${signClass(m.net)}`, text: rpShort(m.net) }),
    el("td", { class: "r muted go", text: "›", "aria-hidden": "true" }));
}

/** Total setahun per kategori, lalu bulan x kategori. Hanya kategori yang ada nilainya untuk tipe yang dipilih. */
function renderCategories() {
  const d = view.data;
  const type = view.catType;
  const months = d.months.filter((m) => m.count > 0).map((m) => m.month).reverse();
  $("cat-sec").hidden = !months.length || !d.categories?.length;
  if ($("cat-sec").hidden) return;
  for (const pill of $("cat-type").children) {
    const on = pill.dataset.type === type;
    pill.classList.toggle("on", on);
    pill.setAttribute("aria-pressed", String(on));
  }
  const cats = d.categories.map((c) => ({ ...c, sum: c[type].reduce((a, b) => a + b, 0) })).filter((c) => c.sum);
  if (!cats.length) {
    $("cat-totals").replaceChildren(el("div", { class: "empty",
      text: `Belum ada ${type === "in" ? "pemasukan" : "pengeluaran"} di ${d.year}.` }));
    $("cat-months").replaceChildren();
    return;
  }
  $("cat-totals").replaceChildren(el("div", { class: "cyc-tiles cat-tiles" }, cats.map((c) => tile(c.name, c.sum, ""))));
  const cell = (c, month) => {
    const href = `/transactions?month=${d.year}-${String(month).padStart(2, "0")}&type=${type}&category=${c.id ?? "none"}`;
    const text = rpShort(c[type][month - 1]);
    return el("td", { class: "r num" }, el("a", { href, text, "aria-label": `${c.name}, ${MONTHS[month - 1]}: ${text}` }));
  };
  const focused = $("cat-months").querySelector("a:focus")?.getAttribute("href");
  const left = $("cat-months").scrollLeft;
  $("cat-months").replaceChildren(el("table", { class: "cat-grid" },
    el("thead", {}, el("tr", {}, el("th", { scope: "col", text: "Bulan" }),
      cats.map((c) => el("th", { class: "r", scope: "col" }, el("span", { text: c.name }))))),
    el("tbody", {}, months.map((month) => el("tr", {}, el("th", { scope: "row", text: MONTHS[month - 1] }),
      cats.map((c) => cell(c, month))))),
    el("tfoot", {}, el("tr", {}, el("th", { scope: "row", text: "Total" }),
      cats.map((c) => el("td", { class: "r num", text: rpShort(c.sum) }))))));
  $("cat-months").scrollLeft = left;
  if (focused) [...$("cat-months").querySelectorAll("a")].find((a) => a.getAttribute("href") === focused)?.focus();
}

/** "12% lebih banyak dari bulan lalu"; pembandingnya bulan lalu sampai tanggal yang sama. */
function versus(value, before) {
  if (!before) return "";
  if (isHidden()) return `${percent()} dari bulan lalu`;
  const pct = Math.round((Math.abs(value - before) / before) * 100);
  if (!pct) return "Sama dengan bulan lalu";
  return pct > 999 ? "Jauh di atas bulan lalu" : `${value > before ? "▲" : "▼"} ${pct}% dari bulan lalu`;
}

/** Kartu bulan berjalan: selalu bulan ini, tahun mana pun yang dipilih di bawahnya. */
function renderNow(c) {
  const name = `${MONTHS[Number(c.month.slice(5)) - 1]} ${c.month.slice(0, 4)}`;
  const used = c.in ? Math.round((c.out / c.in) * 100) : null;
  const card = (cls, label, value, note) => el("div", { class: `now-card ${cls}` },
    el("span", { class: "now-lbl", text: label }), el("span", { class: "now-val num", text: rp(value) }),
    note && el("span", { class: "now-note", text: note }));
  const bar = el("i");
  bar.style.width = `${isHidden() ? 0 : Math.min(100, used ?? 0)}%`;
  $("now").replaceChildren(
    el("div", { class: "now-main" },
      el("div", { class: "now-head" }, el("h2", { text: name }), el("span", { class: "now-day", text: `Hari ${c.day} dari ${c.days}` })),
      el("span", { class: "now-lbl", text: "Sisa bulan ini" }),
      el("span", { class: `now-net num ${signClass(c.net)}`, text: rp(c.net) }),
      used !== null && el("div", { class: `now-bar ${used > 100 && !isHidden() ? "over" : ""}`, "aria-hidden": "true" }, bar),
      el("div", { class: "now-foot" },
        el("span", { text: !c.count ? "Belum ada transaksi bulan ini" : used === null ? "Belum ada pemasukan" : `${percent(amountText(used))} pemasukan terpakai` }),
        el("a", { class: "link", href: `/transactions?month=${c.month}`, text: c.count ? `${amountText(c.count)} transaksi` : "Tambah transaksi" }))),
    card("in", "Masuk", c.in, versus(c.in, c.prev.in)),
    card("out", "Keluar", c.out, versus(c.out, c.prev.out)));
  $("now").title = c.prev.in || c.prev.out ? `Dibandingkan dengan bulan lalu sampai tanggal ${c.day}` : "";
  $("now").hidden = false;
}

/** Yang terakhir dicatat, dari web, bot, atau impor. `known`: yang sudah tampil sebelumnya; sisanya disorot sebentar. */
function renderLatest(items, known) {
  $("latest-sec").hidden = !items.length;
  $("latest").replaceChildren(...items.map((t) => {
    const at = t.occurred_at;
    const when = `${Number(at.slice(8, 10))} ${MONTHS[Number(at.slice(5, 7)) - 1].slice(0, 3)} ${at.slice(0, 4)}, ${at.slice(11)}`;
    const income = t.type === "in";
    return el("li", { class: known && !known.has(t.id) && "fresh" },
      el("a", { href: `/transactions?month=${at.slice(0, 7)}` },
        el("span", { class: "latest-desc", text: t.description }),
        el("span", { class: income ? "num up" : "num", text: `${income ? "+" : "−"}${rp(t.total)}` }),
        el("span", { class: "latest-sub", text: t.category || "Tanpa kategori" }), el("span", { class: "latest-sub num", text: when })));
  }));
}

/** Token menurut bulan gambarnya dikirim, bukan tanggal di struknya. */
function renderAi(ai) {
  $("ai-sec").hidden = !ai.calls;
  if (!ai.calls) return;
  const num = (label, value) => el("div", { class: "cyc-tile" }, el("span", { class: "cyc-tile-lbl", text: label }),
    el("span", { class: "cyc-tile-main num", text: amountText(value) }));
  $("ai-totals").replaceChildren(
    el("div", { class: "cyc-tiles sum-tiles" }, num("Dibaca AI", ai.calls), num("Input", ai.input), num("Output", ai.output)),
    ai.unknown ? el("p", { class: "note", text: `${amountText(ai.unknown)} pembacaan tidak dilaporkan tokennya oleh penyedia AI, jadi jumlah di atas kurang dari sebenarnya.` }) : "");
  $("ai-months").replaceChildren(el("table", { class: "months" },
    el("thead", {}, el("tr", {}, ["Bulan", "Dibaca", "Input", "Output"].map((h, i) => el("th", { class: i ? "r" : "", text: h })))),
    el("tbody", {}, [...ai.months].reverse().map((m) => el("tr", {}, el("td", { text: MONTHS[m.month - 1] }),
      [m.calls, m.input, m.output].map((v) => el("td", { class: "r num", text: amountText(v) })))))));
}

function render(known = null) {
  const d = view.data;
  renderNow(d.current);
  renderLatest(d.latest ?? [], known);   // server versi lama belum mengirimnya
  const years = [...new Set([...d.years, d.year])].sort((a, b) => b - a);
  $("year").replaceChildren(...years.map((v) => el("option", { value: String(v), text: String(v) })));
  $("year").value = String(d.year);
  const rows = d.months.filter((m) => m.count > 0).reverse();
  const tiles = el("div", { class: "cyc-tiles sum-tiles" }, tile("Masuk", d.totals.in, ""),
    tile("Keluar", d.totals.out, ""), tile("Sisa", d.totals.net, signClass(d.totals.net)));
  $("totals").replaceChildren(tiles, rows.length ? "" : el("div", { class: "empty" },
    `Belum ada transaksi di ${d.year}. `, el("a", { class: "link", href: "/transactions", text: "Tambah transaksi" })));
  $("chart-sec").hidden = $("months-sec").hidden = $("export").hidden = !rows.length;
  $("years-sec").hidden = !d.yearly?.length;   // server versi lama belum mengirimnya
  $("months").replaceChildren(el("table", { class: "months" },
    el("thead", {}, el("tr", {}, ["Bulan", "Masuk", "Keluar", "Sisa", ""].map((h, i) =>
      el("th", { class: i ? "r" : "", text: h })))),
    el("tbody", {}, rows.map((m) => monthRow(d.year, m)))));
  renderCategories();
  renderAi(d.ai);
  renderCharts();
}

/** Ada kabar dari server: ganti angkanya di tempat, tanpa mengosongkan halaman dulu. */
async function refresh(tries = 0) {
  if (!view.data) return load();
  const token = ++view.token;
  try {
    const data = await api(`/api/summary?year=${view.year}`);
    if (token !== view.token || JSON.stringify(data) === JSON.stringify(view.data)) return;
    const known = new Set((view.data.latest ?? []).map((t) => t.id));
    view.data = data;
    render(known);
  } catch {   // angka lama tetap tampil
    if (tries < 3) setTimeout(() => { if (token === view.token) refresh(tries + 1); }, 5000);
  }
}

async function load() {
  const token = ++view.token;
  // angka tahun sebelumnya tidak boleh tampil di bawah tahun yang baru dipilih
  view.data = null;
  hideTips();
  $("ai-sec").hidden = $("cat-sec").hidden = $("export").hidden = true;
  $("export-msg").textContent = "";
  $("chart-sec").hidden = $("months-sec").hidden = false;
  $("totals").replaceChildren(loading());
  $("chart").replaceChildren(loading("Memuat chart…"));
  $("months").replaceChildren(loading());
  // kartu bulan berjalan dan chart per tahun tidak ikut tahun yang dipilih, jadi yang sudah tampil dibiarkan
  const noCard = !$("now").querySelector(".now-main");
  if (noCard) {
    $("now").replaceChildren(loading());
    $("years-chart").replaceChildren(loading("Memuat chart…"));
    $("now").hidden = $("years-sec").hidden = false;
  }
  try {
    const data = await api(`/api/summary?year=${view.year}`);
    if (token !== view.token) return;
    view.data = data;
    render();
  } catch (e) {
    if (token !== view.token) return;
    if (!$("year").options.length) $("year").append(el("option", { value: String(view.year), text: String(view.year) }));
    $("chart-sec").hidden = $("months-sec").hidden = true;
    if (noCard) $("now").hidden = $("years-sec").hidden = true;
    loadError($("totals"), e, load);
  }
}

$("year").addEventListener("change", () => {
  view.year = Number($("year").value);
  history.replaceState(null, "", `/?year=${view.year}`);
  load();
});
$("export").addEventListener("click", () => busy($("export"), "Mengekspor…", async () => {
  const year = view.year;
  $("export-msg").textContent = "";
  try {
    await download(`/api/export?year=${year}`, `cashflow-${year}.csv`);
  } catch (e) {
    $("export-msg").textContent = `Export gagal. ${errorText(e)}`;
  }
}));
for (const pill of $("cat-type").children) {
  pill.addEventListener("click", () => {
    view.catType = pill.dataset.type;
    if (view.data) renderCategories();
  });
}
for (const btn of $("years-lines").children) {
  btn.addEventListener("click", () => {
    if (!lines.delete(btn.dataset.line)) lines.add(btn.dataset.line);
    paintLines();
    renderCharts();
  });
}
paintLines();
// kartu terlipat tidak punya lebar, jadi chart-nya digambar saat dibuka
for (const id of ["chart-sec", "years-sec"]) $(id).addEventListener("toggle", renderCharts);
let lastWidth = 0;
new ResizeObserver(([entry]) => {
  const w = Math.round(entry.contentRect.width);
  if (w && w !== lastWidth) { lastWidth = w; renderCharts(); }
}).observe(document.querySelector("main"));

onPrivacy(() => { if (view.data) render(); });
live("transactions", () => refresh());
live("sync", () => refresh());
initShell();
load();
