// Resume: total setahun, chart batang Masuk vs Keluar per bulan, dan tabel bulan yang punya data.
import { amountText } from "/static/money.js";
import { isHidden, onPrivacy, percent, rp, rpShort, signClass } from "/static/privacy.js";
import { api, el, initShell, live, loadError, loading, MONTHS, wibNow } from "/static/shell.js";

const $ = (id) => document.getElementById(id);
const thisYear = Number(wibNow().slice(0, 4));
const asked = new URLSearchParams(location.search).get("year");
const view = { year: /^20\d\d$/.test(asked || "") ? Number(asked) : thisYear, data: null, token: 0 };   // data null: angka belum tampil

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

// ---- chart --------------------------------------------------------------------------------
/** Batang dengan ujung atas membulat dan dasar rata. */
function barPath(x, base, w, h) {
  const r = Math.min(4, w / 2, h);
  return `M${x},${base}v${r - h}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}v${h - r}z`;
}

/** Batas atas sumbu: kelipatan bulat (1, 2, 2.5, 5) dibagi empat garis. */
function niceMax(max) {
  const raw = max / 4;
  const pow = 10 ** Math.floor(Math.log10(raw));
  return 4 * pow * [1, 2, 2.5, 5, 10].find((m) => m * pow >= raw);
}

function hideTip() {
  $("tip").hidden = true;
  document.querySelectorAll(".bar-hit.on").forEach((n) => n.classList.remove("on"));
}

function showTip(m, hit, center) {
  hideTip();
  hit.classList.add("on");
  const tip = $("tip");
  const row = (cls, label, value) => el("div", { class: "tip-row" },
    el("span", { class: `tip-key ${cls}` }), el("span", { class: "tip-main num", text: rp(value) }),
    el("span", { class: "tip-time", text: label }));
  tip.replaceChildren(
    el("div", { class: "tip-head" }, el("span", { class: "tip-who", text: `${MONTHS[m.month - 1]} ${view.data.year}` })),
    row("in", "Masuk", m.in), row("out", "Keluar", m.out), row("", "Sisa", m.net));
  tip.hidden = false;
  const width = $("chart").clientWidth;
  // di samping bulan yang dipilih supaya batangnya tidak tertutup
  const left = center < width / 2 ? center + 20 : center - 20 - tip.offsetWidth;
  tip.style.left = `${Math.max(4, Math.min(width - tip.offsetWidth - 4, left))}px`;
  tip.style.top = "8px";
}

function renderChart() {
  const host = $("chart");
  hideTip();
  if (!view.data || $("chart-sec").hidden) return;
  const months = view.data.months;
  const width = host.clientWidth;
  const height = width < 500 ? 220 : 260;
  const left = 52, right = 8, top = 12, bottom = 24;
  const base = height - bottom;
  const max = niceMax(Math.max(4, ...months.flatMap((m) => [m.in, m.out])));
  const band = (width - left - right) / 12;
  const bar = Math.max(3, Math.min(24, (band - 8) / 2));
  const y = (v) => base - (v / max) * (base - top);
  const root = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "group",
                            "aria-label": `Masuk dan keluar per bulan, ${view.data.year}` });
  for (let i = 0; i <= 4; i++) {
    const v = (max / 4) * i;
    const label = svg("text", { x: left - 6, y: y(v) + 4, class: "axis", "text-anchor": "end" });
    label.textContent = rpShort(v).replace(",0 ", " ");
    root.append(svg("line", { x1: left, x2: width - right, y1: y(v), y2: y(v), class: "grid" }), label);
  }
  months.forEach((m, i) => {
    const center = left + band * (i + 0.5);
    const hit = svg("rect", { x: left + band * i, y: top, width: band, height: base - top, class: "bar-hit",
      tabindex: "0", role: "img",
      "aria-label": `${MONTHS[i]}: masuk ${rp(m.in)}, keluar ${rp(m.out)}, sisa ${rp(m.net)}` });
    for (const ev of ["pointerenter", "pointerdown", "focus"]) hit.addEventListener(ev, () => showTip(m, hit, center));
    // di layar sentuh "leave" menyusul begitu jari diangkat, jadi nilainya dibiarkan tampil
    hit.addEventListener("pointerleave", (ev) => { if (ev.pointerType === "mouse") hideTip(); });
    hit.addEventListener("blur", hideTip);
    root.append(hit);
    [["in", m.in, center - bar - 1], ["out", m.out, center + 1]].forEach(([cls, v, x]) => {
      if (v > 0) root.append(svg("path", { d: barPath(x, base, bar, Math.max(2, base - y(v))), class: `col ${cls}` }));
    });
    const name = svg("text", { x: center, y: height - 7, class: "axis", "text-anchor": "middle" });
    name.textContent = MONTHS[i].slice(0, 3);
    root.append(name);
  });
  host.replaceChildren(root);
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
        el("a", { class: "link", href: `/transactions?month=${c.month}`, text: c.count ? `${amountText(c.count)} transaksi ›` : "Tambah ›" }))),
    card("in", "Masuk", c.in, versus(c.in, c.prev.in)),
    card("out", "Keluar", c.out, versus(c.out, c.prev.out)));
  $("now").title = c.prev.in || c.prev.out ? `Dibandingkan dengan bulan lalu sampai tanggal ${c.day}` : "";
  $("now").hidden = false;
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

function render() {
  const d = view.data;
  renderNow(d.current);
  const years = [...new Set([...d.years, d.year])].sort((a, b) => b - a);
  $("year").replaceChildren(...years.map((v) => el("option", { value: String(v), text: String(v) })));
  $("year").value = String(d.year);
  const rows = d.months.filter((m) => m.count > 0).reverse();
  const tiles = el("div", { class: "cyc-tiles sum-tiles" }, tile("Masuk", d.totals.in, ""),
    tile("Keluar", d.totals.out, ""), tile("Sisa", d.totals.net, signClass(d.totals.net)));
  $("totals").replaceChildren(tiles, rows.length ? "" : el("div", { class: "empty" },
    `Belum ada transaksi di ${d.year}. `, el("a", { class: "link", href: "/transactions", text: "Tambah transaksi" })));
  $("chart-sec").hidden = $("months-sec").hidden = !rows.length;
  $("months").replaceChildren(el("table", { class: "months" },
    el("thead", {}, el("tr", {}, ["Bulan", "Masuk", "Keluar", "Sisa", ""].map((h, i) =>
      el("th", { class: i ? "r" : "", text: h })))),
    el("tbody", {}, rows.map((m) => monthRow(d.year, m)))));
  renderAi(d.ai);
  renderChart();
}

/** Ada kabar dari server: ganti angkanya di tempat, tanpa mengosongkan halaman dulu. */
async function refresh(tries = 0) {
  if (!view.data) return load();
  const token = ++view.token;
  try {
    const data = await api(`/api/summary?year=${view.year}`);
    if (token !== view.token || JSON.stringify(data) === JSON.stringify(view.data)) return;
    view.data = data;
    render();
  } catch {   // angka lama tetap tampil
    if (tries < 3) setTimeout(() => { if (token === view.token) refresh(tries + 1); }, 5000);
  }
}

async function load() {
  const token = ++view.token;
  // angka tahun sebelumnya tidak boleh tampil di bawah tahun yang baru dipilih
  view.data = null;
  hideTip();
  $("ai-sec").hidden = true;
  $("chart-sec").hidden = $("months-sec").hidden = false;
  $("totals").replaceChildren(loading());
  $("chart").replaceChildren(loading("Memuat chart…"));
  $("months").replaceChildren(loading());
  // kartu bulan berjalan tidak ikut tahun yang dipilih, jadi yang sudah tampil dibiarkan
  const noCard = !$("now").querySelector(".now-main");
  if (noCard) {
    $("now").replaceChildren(loading());
    $("now").hidden = false;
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
    if (noCard) $("now").hidden = true;
    loadError($("totals"), e, load);
  }
}

$("year").addEventListener("change", () => {
  view.year = Number($("year").value);
  history.replaceState(null, "", `/?year=${view.year}`);
  load();
});
document.addEventListener("pointerdown", (ev) => { if (!ev.target.closest(".bar-hit")) hideTip(); });
let lastWidth = 0;
new ResizeObserver(([entry]) => {
  const w = Math.round(entry.contentRect.width);
  if (w && w !== lastWidth) { lastWidth = w; renderChart(); }
}).observe($("chart"));

onPrivacy(() => { if (view.data) render(); });
live("transactions", () => refresh());
live("sync", () => refresh());
initShell();
load();
