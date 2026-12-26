// Transaksi: daftar satu bulan, form tambah/ubah, dan hapus dengan konfirmasi.
import { amountText, formatRp, groupInput, MAX_AMOUNT, parseAmount, tooLarge, total } from "/static/money.js";
import { onPrivacy, rp, signClass } from "/static/privacy.js";
import { catchFiles, dropzone } from "/static/dropzone.js";
import { infoIcon } from "/static/info.js";
import { api, ApiError, busy, el, errorText, initShell, kept, live, loadError, loading, MONTHS, upload, wibNow } from "/static/shell.js";

const $ = (id) => document.getElementById(id);
const query = new URLSearchParams(location.search);
const asked = query.get("month");
const TYPES = { in: "Pemasukan", out: "Pengeluaran" };
const view = { month: /^20\d\d-(0[1-9]|1[0-2])$/.test(asked || "") ? asked : wibNow().slice(0, 7), token: 0,
  type: TYPES[query.get("type")] ? query.get("type") : "",   // "": semua tipe
  // cat: "" semua kategori, "none" tanpa kategori, selain itu nomor kategori
  cat: /^(none|[1-9]\d{0,8})$/.test(query.get("category") || "") ? query.get("category") : "",
  cats: null, catsError: null, paintCats: null,   // daftar kategori, dan penggambar pilihan di form yang terbuka
  q: "", page: 1,   // q: kata yang dicari di semua bulan; kosong: daftar satu bulan
  data: null, zone: null };   // data null: daftar belum tampil; zone: area file di form Tambah yang terbuka

const monthName = (ym) => `${MONTHS[Number(ym.slice(5, 7)) - 1]} ${ym.slice(0, 4)}`;

function shift(ym, step) {
  const d = new Date(Date.UTC(Number(ym.slice(0, 4)), Number(ym.slice(5, 7)) - 1 + step, 1));
  return d.toISOString().slice(0, 7);
}

/** "2026-12-25T13:20" -> "25 Des, 13:20"; tahunnya hanya perlu di hasil pencarian. */
const when = (at) => `${Number(at.slice(8, 10))} ${MONTHS[Number(at.slice(5, 7)) - 1].slice(0, 3)}` +
  `${view.q && ` ${at.slice(0, 4)}`}, ${at.slice(11)}`;

const PAGE_SIZE = 25;
const SAVE_TIMEOUT_MS = 20000;
const MAX_FILE = 10 * 1024 * 1024;   // sama dengan batas server
const GONE = "Transaksi itu sudah tidak ada. Daftar dimuat ulang.";

/** Permintaan yang mengubah data, dengan batas waktu supaya dialog tidak terkunci selamanya. */
function send(path, opts) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("timeout")), SAVE_TIMEOUT_MS);
  });
  return Promise.race([api(path, opts), late]).finally(() => clearTimeout(timer));
}

/** Tanpa jawaban yang jelas (putus, terlambat, galat server) perubahannya mungkin sudah tersimpan. */
const unsure = (e) => !(e instanceof ApiError) || e.status >= 500;

function notify(text) {
  $("notice").textContent = text;
  $("notice").hidden = !text;
}

function gone(box) {
  box.close();
  notify(GONE);
  load();
}

// ---- kategori -----------------------------------------------------------------------------
let catToken = 0, catLoad = null;

/** Ambil daftar kategori, lalu gambar ulang filter dan pilihan di form. Tidak pernah gagal: galatnya disimpan,
 *  dan daftar lama (bila ada) tetap dipakai. */
function loadCats() {
  const token = ++catToken;
  catLoad = (async () => {
    try {
      const { items } = await api("/api/categories");
      if (token !== catToken) return catLoad;   // sudah ada permintaan yang lebih baru: tunggu yang itu
      view.cats = items;
      view.catsError = null;
    } catch (e) {
      if (token !== catToken) return catLoad;
      view.catsError = e;
    }
    view.paintCats?.();
    if (view.data) paintFilter();
  })();
  return catLoad;
}

const catKey = (item) => (item.category == null ? "none" : String(item.category_id));
const byType = (items, type) => items.filter((item) => !type || item.type === type);
const byCat = (items, cat) => items.filter((item) => !cat || catKey(item) === cat);
const visible = (items) => byCat(byType(items, view.type), view.cat);
const catName = (cat) => view.cats?.find((c) => String(c.id) === cat)?.name ??
  view.data?.items.find((item) => catKey(item) === cat)?.category;

// ---- daftar -------------------------------------------------------------------------------
function tile(label, value, cls) {
  return el("div", { class: "cyc-tile" }, el("span", { class: "cyc-tile-lbl", text: label }),
    el("span", { class: `cyc-tile-main num ${cls}`, text: rp(value) }));
}

/** Isi ikon i di transaksi yang berasal dari gambar. */
function tokenText(ai) {
  if (!ai.calls) return "Dibaca AI sebelum token per transaksi dicatat.";
  return ["Token AI untuk membaca gambar", `Input: ${amountText(ai.input)}`, `Output: ${amountText(ai.output)}`,
    ai.calls > 1 && `Dibaca ${ai.calls} kali, semuanya dijumlahkan.`,
    ai.unknown && "Sebagian tidak dilaporkan penyedia AI."].filter(Boolean).join("\n");
}

function row(item, fresh) {
  const income = item.type === "in";
  const extra = item.deduction
    ? `Nilai ${rp(item.amount)} ${income ? "− potongan" : "+ admin"} ${rp(item.deduction)}` +
      (item.deduction_note ? ` (${item.deduction_note})` : "")
    : "";
  return el("tr", { class: fresh && "fresh" },
    el("td", { class: "desc" }, item.description,
      item.ai && infoIcon(`token AI ${item.description}`, tokenText(item.ai)), extra && el("span", { class: "sub", text: extra })),
    el("td", { class: item.category ? "cat" : "cat muted", text: item.category || "Tanpa kategori" }),
    el("td", { class: "muted num", text: when(item.occurred_at) }),
    el("td", { class: "r amount" },
      el("span", { class: "label", text: income ? "Pemasukan" : "Pengeluaran" }),
      el("span", { class: `num ${income ? "up" : "down"}`, text: `${income ? "+" : "−"}${rp(item.total)}` })),
    el("td", { class: "r row-actions" },
      el("button", { class: "btn", type: "button", text: "Ubah", "aria-label": `Ubah ${item.description}`,
                     onclick: () => openForm(item) }),
      el("button", { class: "btn", type: "button", text: "Hapus", "aria-label": `Hapus ${item.description}`,
                     onclick: () => confirmDelete(item) })));
}

/** Tombol tipe dan kategori, dengan jumlah transaksinya bila daftar sudah ada. Jumlah di satu baris mengikuti
 *  pilihan di baris lainnya. */
function paintFilter() {
  const items = view.data?.items;
  for (const pill of $("filter").children) {
    const type = pill.dataset.type;
    const count = items && byCat(byType(items, type), view.cat).length;
    pill.textContent = (TYPES[type] || "Semua") + (count === undefined ? "" : ` ${amountText(count)}`);
    pill.classList.toggle("on", type === view.type);
    pill.setAttribute("aria-pressed", String(type === view.type));
  }
  paintCatFilter();
}

function paintCatFilter() {
  const box = $("cat-filter");
  const items = view.data?.items;
  box.hidden = !items?.length;
  if (box.hidden) return box.replaceChildren();
  const typed = byType(items, view.type);
  // yang aktif selalu tampil; yang nonaktif hanya bila ada isinya atau sedang dipilih
  const known = new Map((view.cats || []).map((c) => [String(c.id), { name: c.name, active: c.active }]));
  for (const item of items) {
    if (item.category != null && !known.has(catKey(item))) known.set(catKey(item), { name: item.category, active: false });
  }
  known.set("none", { name: "Tanpa kategori", active: false });
  const options = [["", "Semua"], ...[...known]
    .filter(([key, c]) => c.active || key === view.cat || byCat(typed, key).length)
    .map(([key, c]) => [key, c.name])];
  const focused = box.contains(document.activeElement) ? document.activeElement.dataset.cat : null;
  const scrolled = box.scrollLeft;
  box.replaceChildren(...options.map(([key, name]) => el("button", {
    class: key === view.cat ? "pill on" : "pill", type: "button", "data-cat": key, "aria-pressed": String(key === view.cat),
    text: `${name} ${amountText(byCat(typed, key).length)}`, onclick: () => setFilter({ cat: key }) })));
  if (focused !== null) [...box.children].find((b) => b.dataset.cat === focused)?.focus();
  // di HP barisnya digulir ke samping: posisinya dijaga, dan yang dipilih selalu terlihat
  box.scrollLeft = scrolled;
  const frame = box.getBoundingClientRect(), on = box.querySelector(".on")?.getBoundingClientRect();
  if (on && on.right > frame.right - 28) box.scrollLeft += on.right - frame.right + 28;   // ujung kanannya memudar
  else if (on && on.left < frame.left) box.scrollLeft -= frame.left - on.left + 16;
}

function remember() {
  history.replaceState(null, "", `/transactions?month=${view.month}${view.type && `&type=${view.type}`}` +
    `${view.cat && `&category=${view.cat}`}`);
}

function setFilter(change) {
  Object.assign(view, change);
  view.page = 1;
  remember();
  if (view.data) render(view.data);
  else paintFilter();
}

const fetchList = () => (view.q ? api("/api/search", { body: { q: view.q } }) : api(`/api/transactions?month=${view.month}`));

function paintFound(data) {
  $("found").hidden = !view.q;
  $("month-nav").hidden = !!view.q;
  if (!view.q) return;
  $("found").textContent = data ? `${amountText(data.items.length)} transaksi cocok di semua bulan.` : "Mencari di semua bulan…";
}

/** Potongan `items` untuk halaman sekarang, sekaligus menggambar tombol halamannya. */
function pageOf(items) {
  const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
  view.page = Math.min(view.page, pages);   // yang terakhir di halaman ini bisa baru dihapus
  const from = (view.page - 1) * PAGE_SIZE;
  const shown = items.slice(from, from + PAGE_SIZE);
  $("pager").hidden = pages === 1;
  $("page-text").textContent = `${amountText(from + 1)}–${amountText(from + shown.length)} dari ${amountText(items.length)}`;
  $("page-prev").disabled = view.page === 1;
  $("page-next").disabled = view.page === pages;
  return shown;
}

function turn(step) {
  view.page += step;
  render(view.data);
  $("filter").scrollIntoView({ block: "nearest" });
}

/** Total di atas dari semua transaksi bulan itu (atau semua yang cocok); filter tipe hanya menyaring daftarnya. */
function render(data, known = null) {
  $("totals").replaceChildren(el("div", { class: "cyc-tiles tx-tiles" }, tile("Masuk", data.totals.in, ""),
    tile("Keluar", data.totals.out, ""), tile("Sisa", data.totals.net, signClass(data.totals.net))));
  // nomor kategori di alamat yang tidak dikenal sama dengan Semua
  if (view.cat && view.cat !== "none" && view.cats && catName(view.cat) === undefined) {
    view.cat = "";
    remember();
  }
  paintFilter();
  paintFound(data);
  const items = visible(data.items);
  const shown = pageOf(items);
  if (!items.length) {
    const what = (view.type ? TYPES[view.type].toLowerCase() : "transaksi") +
      (!view.cat ? "" : view.cat === "none" ? " tanpa kategori" : ` berkategori ${catName(view.cat) ?? "itu"}`);
    $("list").replaceChildren(el("div", { class: "empty", text: view.q ? `Tidak ada ${what} yang cocok.` : `Belum ada ${what} di ${monthName(data.month)}.` }));
    return;
  }
  $("list").replaceChildren(el("table", { class: "table-blocks tx-table tx-list" },
    el("thead", {}, el("tr", {}, ["Keterangan", "Kategori", "Waktu", "Total", ""].map((h, i) =>
      el("th", { class: i > 2 ? "r" : "", text: h })))),
    el("tbody", {}, shown.map((item) => row(item, known && !known.has(JSON.stringify(item)))))));
}

/** Ada kabar dari server: ganti daftarnya di tempat, dan tandai baris yang baru atau berubah. */
async function refresh(tries = 0) {
  if (!view.data) return load();
  const token = ++view.token;
  try {
    const data = await fetchList();
    if (token !== view.token || JSON.stringify(data) === JSON.stringify(view.data)) return;
    const known = new Set(view.data.items.map((item) => JSON.stringify(item)));
    view.data = data;
    render(data, known);
  } catch {   // daftar lama tetap tampil
    if (tries < 3) setTimeout(() => { if (token === view.token) refresh(tries + 1); }, 5000);
  }
}

/** `savedId`: transaksi yang baru disimpan; halaman tempatnya berada yang dibuka. */
async function load(savedId = null) {
  const token = ++view.token;
  view.data = null;
  const month = view.month;
  $("month-name").textContent = monthName(month);
  $("prev").disabled = month <= "2000-01";
  $("next").disabled = month >= "2099-12";
  $("totals").replaceChildren();
  paintFilter();
  paintFound(null);
  $("pager").hidden = true;
  $("list").replaceChildren(loading());
  try {
    const [data] = await Promise.all([fetchList(), view.cats || loadCats()]);
    if (token !== view.token) return;
    view.data = data;
    const at = visible(data.items).findIndex((item) => item.id === savedId);
    if (at >= 0) view.page = Math.floor(at / PAGE_SIZE) + 1;
    render(data);
  } catch (e) {
    if (token !== view.token) return;
    $("found").hidden = true;
    loadError($("list"), e, () => load(savedId));
  }
}

/** Buka satu bulan; pencarian yang sedang tampil ditutup. */
function go(month, savedId = null) {
  notify("");
  view.month = month;
  view.q = $("search").value = "";
  view.page = 1;
  remember();
  load(savedId);
}

// ---- dialog -------------------------------------------------------------------------------
function openDialog(cls, label, content) {
  notify("");
  const box = el("dialog", { class: `modal ${cls}`, "aria-label": label }, content);
  // jangan ditutup (Esc) selagi menunggu server
  box.addEventListener("cancel", (ev) => { if (box.querySelector(".is-busy")) ev.preventDefault(); });
  box.addEventListener("close", () => { box.remove(); document.body.classList.remove("modal-open"); });
  document.body.append(box);
  document.body.classList.add("modal-open");
  box.showModal();
  return box;
}

function field(id, label, attrs) {
  const input = el("input", { id, autocomplete: "off", ...attrs });
  const text = el("label", { for: id, text: label });
  return { input, label: text, node: el("div", { class: "field" }, text, input) };
}

const FILE_HINT = "JPG, PNG, WebP, atau PDF, maksimal 10 MB. Dibaca AI, tidak disimpan.";

/** `saved`: isian yang belum disimpan saat halaman terpaksa ditinggalkan (lihat keep). */
function openForm(item, saved = null) {
  let type = item ? item.type : "out";
  // tanpa pilihan awal; transaksi lama yang kosong boleh tetap kosong
  let category = item?.category_id ?? null;
  const at = field("f-at", "Waktu (WIB)", { type: "datetime-local", min: "2000-01-01T00:00", max: "2099-12-31T23:59" });
  const desc = field("f-desc", "Keterangan", { type: "text", maxlength: "255" });
  // tanpa maxlength: tempelan yang kepanjangan tidak boleh terpotong menjadi angka lain yang sah
  const money = { type: "text", inputmode: "numeric" };
  const amount = field("f-amount", "Nilai (Rp)", { ...money, placeholder: "mis. 25.000" });
  const deduction = field("f-deduction", "", { ...money, placeholder: "0" });
  const note = field("f-note", "", { type: "text", maxlength: "255" });
  at.input.value = item ? item.occurred_at : wibNow();
  desc.input.value = item ? item.description : "";
  amount.input.value = item ? amountText(item.amount) : "";
  deduction.input.value = item && item.deduction ? amountText(item.deduction) : "";
  note.input.value = (item && item.deduction_note) || "";
  const noteHint = el("span", { class: "hint" });
  note.node.append(noteHint);

  const sum = el("output", { class: "v num", for: "f-amount f-deduction" });
  const err = el("p", { class: "error", role: "alert" });
  const pills = [["out", "Pengeluaran"], ["in", "Pemasukan"]].map(([value, text]) =>
    el("button", { class: "pill", type: "button", "data-type": value, text,
                   onclick: () => {
                     if (value === "in") dropSenderFee();
                     type = value;
                     picked = !readOnce;   // pilihan untuk file sebelumnya tidak berlaku untuk file baru
                     refresh();
                   } }));

  for (const f of [amount, deduction]) f.node.classList.add("half");   // berdampingan

  // ---- kategori
  const catBox = el("div", { class: "cat-pills", role: "group", "aria-labelledby": "f-cat-label" });
  function paintCats() {
    if (!view.cats) {
      if (view.catsError) loadError(catBox, view.catsError, () => { view.catsError = null; paintCats(); loadCats(); });
      else catBox.replaceChildren(loading("Memuat kategori…"));
      return;
    }
    // yang nonaktif hanya tampil bila memang milik transaksi yang diedit
    const options = view.cats.filter((c) => c.active || c.id === item?.category_id);
    if (category !== null && !options.some((c) => c.id === category)) {
      category = null;
      if (ready) keep();
    }
    const focused = catBox.contains(document.activeElement) ? document.activeElement.dataset.cat : null;
    catBox.replaceChildren(...options.map((c) => el("button", {
      class: c.id === category ? "pill on" : "pill", type: "button", "data-cat": c.id,
      "aria-pressed": String(c.id === category), text: c.active ? c.name : `${c.name} (nonaktif)`,
      onclick: () => {
        category = c.id;
        err.textContent = "";
        paintCats();
        keep();
      } })));
    if (focused !== null) [...catBox.children].find((b) => b.dataset.cat === focused)?.focus();
  }

  // ---- isi dari file (hanya saat menambah): AI mengisi form, pemilik yang menyimpan
  let sourceHash = null, reading = null, printed = null, picked = false, readOnce = false, senderFee = null, hints = [];
  const auto = new Map();   // isian terakhir dari AI; ketikan pemilik tidak ditimpa oleh isian yang tidak terbaca
  const put = (f, value) => {
    if (!value) return;
    f.input.value = value;
    auto.set(f, f.input.value);
    f.input.dispatchEvent(new Event("filled"));
  };
  const clearAuto = () => {   // sisa dari file sebelumnya
    for (const [f, value] of auto) {
      if (f.input.value === value) f.input.value = f === at ? wibNow() : "";
      f.input.dispatchEvent(new Event("filled"));
    }
    auto.clear();
  };
  /** Admin di bukti transfer dibayar pengirim, bukan potongan pemasukan (sama dengan drafts.set_type).
   *  Potongan yang diketik pemilik tidak disentuh. */
  const dropSenderFee = () => {
    if (senderFee === null || deduction.input.value !== senderFee) return;
    senderFee = null;
    deduction.input.value = note.input.value = "";
    deduction.input.dispatchEvent(new Event("filled"));
  };
  const notes = el("ul", { class: "hint file-notes" });
  const unlock = () => { fields.inert = save.disabled = false; };
  const zone = item ? null : dropzone({
    id: "f-file", label: "Isi dari struk (opsional)", hint: FILE_HINT,
    accept: "image/jpeg,image/png,image/webp,application/pdf",
    onFile: readFile,
    onCancel: () => {
      reading?.abort();
      reading = null;
      zone.idle();
      unlock();
    },
  });
  zone?.node.append(notes);
  async function readFile(chosen) {
    reading?.abort();
    const mine = reading = new AbortController();
    sourceHash = printed = senderFee = null;
    hints = [];
    clearAuto();
    refresh();
    if (chosen.size > MAX_FILE) {
      zone.fail("File ini lebih dari 10 MB.");
      unlock();
      return;
    }
    zone.start(chosen);
    fields.inert = save.disabled = true;
    try {
      const r = await upload("/api/receipt", chosen, { signal: mine.signal,
        onProgress: (text, ratio) => { if (mine === reading) zone.progress(text, ratio); } });
      if (mine !== reading) return;
      if (r.type || !picked) type = r.type;
      sourceHash = r.source_hash;
      printed = r.printed_total;
      hints = r.notes;
      answered = false;
      checked = "";
      put(at, r.occurred_at);
      put(desc, r.description);
      put(amount, r.amount && amountText(r.amount));
      put(deduction, r.deduction && amountText(r.deduction));
      put(note, r.deduction_note);
      senderFee = r.sender_fee ? deduction.input.value : null;
      if (type === "in") dropSenderFee();
      picked = false;
      readOnce = true;
      err.textContent = "";
      refresh();
      zone.done("Form sudah diisi. Cek dulu, lalu tekan Simpan.");
    } catch (e) {
      if (mine !== reading) return;
      zone.fail(errorText(e));
    } finally {
      if (mine === reading) unlock();
    }
  }

  const boxes = { at, desc, amount, deduction, note };
  // ---- mungkin sudah tercatat: dicek ke server setiap isiannya berubah, tidak menghalangi simpan
  const twin = el("p", { class: "note twin", "aria-live": "polite", hidden: true });
  let checked = "", checking = 0, answered = false;   // answered: petunjuk dari pembacaan file sudah digantikan
  function checkTwin(a) {
    const body = { type, occurred_at: at.input.value.slice(0, 16), amount: a, ...(sourceHash && { source_hash: sourceHash }) };
    const key = JSON.stringify(body);
    if (item || key === checked) return;
    checked = key;
    clearTimeout(checking);
    twin.hidden = true;
    if (type === null || !a || !body.occurred_at) return;
    checking = setTimeout(async () => {
      try {
        const { match } = await api("/api/similar", { body });
        if (key !== checked) return;
        if (!answered) { answered = true; refresh(); }
        twin.textContent = match ? `Mungkin sudah tercatat: ${match.description}, ${rp(match.amount)}, ${when(match.occurred_at)}. Tetap bisa disimpan.` : "";
        twin.hidden = !match;
      } catch { /* hanya petunjuk */ }
    }, 300);
  }

  const keep = () => kept.set({ item, type, category_id: category, sourceHash, printed, senderFee, hints, readOnce, picked, saved_at: Date.now(),
    auto: Object.entries(boxes).filter(([, f]) => auto.has(f)).map(([k, f]) => [k, auto.get(f)]),
    values: Object.fromEntries(Object.entries(boxes).map(([k, f]) => [k, f.input.value])) });

  const deducted = () => (deduction.input.value.trim() ? parseAmount(deduction.input.value) : 0);
  function refresh() {
    for (const p of pills) {
      const on = p.dataset.type === type;
      p.classList.toggle("on", on);
      p.setAttribute("aria-pressed", String(on));
    }
    deduction.label.textContent = type === "in" ? "Potongan (Rp)" : "Admin / tambahan (Rp)";
    note.label.textContent = type === "in" ? "Keterangan potongan (opsional)" : "Keterangan tambahan (opsional)";
    const a = parseAmount(amount.input.value), d = deducted();
    // catatan tanpa potongan tidak disimpan, jadi kotaknya baru aktif setelah ada potongan
    note.input.disabled = !(d > 0);
    noteHint.textContent = d > 0 ? "" : `Isi ${type === "in" ? "potongan" : "admin / tambahan"} dulu.`;
    const count = type === null || a === null || d === null ? null : total(type, a, d);
    const list = hints.filter((h) => (type === null || !h.startsWith("Pilih ")) && !(answered && h.startsWith("Mungkin sudah tercatat")));
    if (printed !== null && count !== null && count !== printed) list.push(`Total di struk ${formatRp(printed)}, hitungan ${formatRp(count)}`);
    notes.replaceChildren(...list.map((text) => el("li", { text })));
    sum.textContent = count === null ? "—" : formatRp(count);
    checkTwin(a);
    if (ready) keep();
  }
  let ready = false;   // form yang baru dibuka belum berisi apa pun yang perlu dijaga
  if (saved) {
    ({ type, sourceHash, printed, senderFee, hints, readOnce, picked } = saved);
    if (saved.category_id !== undefined) category = saved.category_id;   // simpanan lama belum punya kategori
    for (const [k, f] of Object.entries(boxes)) f.input.value = saved.values[k];
    for (const [k, value] of saved.auto) auto.set(boxes[k], value);
  }
  for (const f of [amount, deduction]) {
    let before = f.input.value;
    f.input.addEventListener("filled", () => { before = f.input.value; });
    f.input.addEventListener("input", (ev) => {
      groupInput(f.input, ev, before);
      before = f.input.value;
      refresh();
    });
  }
  for (const f of [desc, note]) f.input.addEventListener("input", keep);
  at.input.addEventListener("input", refresh);

  const save = el("button", { class: "btn primary", type: "submit", text: "Simpan" });
  const cancel = el("button", { class: "btn", type: "button", text: "Batal", onclick: () => box.close() });
  const submit = (ev) => {
    ev.preventDefault();
    const a = parseAmount(amount.input.value), d = deducted();
    if (a === null || d === null) {
      const name = a === null ? "Nilai" : deduction.label.textContent.replace(" (Rp)", "");
      err.textContent = tooLarge((a === null ? amount : deduction).input.value)
        ? `${name} maksimal ${formatRp(MAX_AMOUNT)}`
        : `${name} tidak dikenali. Contoh: 25000 atau 25.000`;
      return;
    }
    if (type === null) {
      err.textContent = "Pilih Pengeluaran atau Pemasukan dulu.";
      return;
    }
    if (category === null && (!item || item.category_id != null)) {
      err.textContent = view.cats ? "Kategori wajib dipilih" : "Daftar kategori belum termuat. Coba lagi dulu.";
      return;
    }
    err.textContent = "";
    busy(save, "Menyimpan…", async () => {
      cancel.disabled = true;
      if (zone) zone.input.disabled = true;
      try {
        const saved = await send(item ? `/api/transactions/${item.id}` : "/api/transactions", {
          method: item ? "PUT" : "POST",
          body: { type, category_id: category, occurred_at: at.input.value.slice(0, 16), description: desc.input.value, amount: a,
                  deduction: d, deduction_note: note.input.value, ...(sourceHash && { source_hash: sourceHash }) },
        });
        box.close();
        if (saved.type !== view.type) view.type = "";   // jangan sampai yang baru disimpan tersaring
        if (view.cat && catKey(saved) !== view.cat) view.cat = "";
        if (item && view.q) {   // hasil pencariannya tetap terbuka
          remember();
          return load(saved.id);
        }
        go(saved.occurred_at.slice(0, 7), saved.id);   // tampilkan bulan tempat transaksinya berada
      } catch (e) {
        if (e.status === 404) return gone(box);
        if (!unsure(e)) {
          err.textContent = errorText(e);
          if (e.status === 422) loadCats();   // kategorinya bisa baru dinonaktifkan atau dihapus
          return;
        }
        err.textContent = "Koneksi terputus atau server tidak menjawab. Transaksi mungkin sudah tersimpan: " +
          "periksa daftar dulu sebelum mencoba lagi.";
        view.type = view.cat = "";
        remember();
        if (at.input.value) go(at.input.value.slice(0, 7));   // bulan tempat transaksi itu akan muncul
        else load();
      } finally {
        cancel.disabled = false;
        if (zone) zone.input.disabled = false;
      }
    });
  };

  const title = item ? "Ubah transaksi" : "Tambah transaksi";
  const fields = el("div", { class: "tx-fields" },
    el("div", { class: "type-pills seg", role: "group", "aria-label": "Tipe" }, pills),
    el("div", { class: "field" }, el("span", { class: "cat-label", id: "f-cat-label", text: "Kategori" }), catBox),
    at.node, desc.node, amount.node, deduction.node, note.node,
    el("div", { class: "kv tx-total" }, el("span", { class: "k", text: "Total" }), sum), twin);
  const form = el("form", { novalidate: true, onsubmit: submit },
    el("div", { class: "modal-body" },
      el("h4", { class: "modal-title", text: title }),
      saved && el("p", { class: "note", role: "status", text: "Isian yang belum disimpan dikembalikan. Periksa, lalu tekan Simpan." }),
      zone?.node, fields, err),
    el("div", { class: "modal-actions" }, cancel, save));
  refresh();
  paintCats();
  ready = true;
  view.paintCats = paintCats;
  if (!view.cats) loadCats();
  const box = openDialog("tx-modal", title, form);
  view.zone = zone;
  box.addEventListener("close", () => {
    clearTimeout(checking);
    checked = null;   // jawaban yang masih di jalan tidak boleh menyimpan ulang isian form ini
    reading?.abort();
    view.zone = view.paintCats = null;
    kept.drop();
  });
  return zone;
}

function confirmDelete(item) {
  const err = el("p", { class: "error", role: "alert" });
  const cancel = el("button", { class: "btn", type: "button", text: "Batal", onclick: () => box.close() });
  const remove = el("button", { class: "btn danger", type: "button", text: "Hapus", onclick: () =>
    busy(remove, "Menghapus…", async () => {
      cancel.disabled = true;
      try {
        await send(`/api/transactions/${item.id}`, { method: "DELETE" });
        box.close();
        load();
      } catch (e) {
        if (e.status === 404) return gone(box);
        err.textContent = unsure(e)
          ? "Koneksi terputus atau server tidak menjawab. Periksa daftar dulu sebelum mencoba lagi."
          : errorText(e);
        if (unsure(e)) load();
      } finally {
        cancel.disabled = false;
      }
    }) });
  const box = openDialog("confirm-modal", "Hapus transaksi", [
    el("div", { class: "modal-body" },
      el("h4", { class: "modal-title", text: "Hapus transaksi ini?" }),
      el("p", { class: "modal-text", text: `"${item.description}" senilai ${rp(item.total)} akan dihapus permanen.` }),
      err),
    el("div", { class: "modal-actions" }, cancel, remove)]);
  cancel.focus();
}

$("add").addEventListener("click", () => openForm(null));
for (const pill of $("filter").children) pill.addEventListener("click", () => setFilter({ type: pill.dataset.type }));
let typing = 0;
function find() {
  clearTimeout(typing);
  const q = $("search").value.trim();
  if (q === view.q) return;
  notify("");
  view.q = q;
  view.page = 1;
  load();
}
$("search").addEventListener("input", () => {
  clearTimeout(typing);
  typing = setTimeout(find, $("search").value.trim() ? 350 : 0);   // tunggu selesai mengetik
});
$("search").addEventListener("keydown", (ev) => {
  if (ev.key !== "Enter" || ev.isComposing) return;
  find();
  $("search").blur();   // menutup keyboard HP supaya hasilnya terlihat
});
$("page-prev").addEventListener("click", () => turn(-1));
$("page-next").addEventListener("click", () => turn(1));
$("prev").addEventListener("click", () => go(shift(view.month, -1)));
$("next").addEventListener("click", () => go(shift(view.month, 1)));

catchFiles({ zone: () => view.zone, open: () => openForm(null) });

onPrivacy(() => { if (view.data) render(view.data); });
for (const type of ["transactions", "sync"]) live(type, () => { refresh(); loadCats(); });
initShell();
load();

const unsaved = kept.get();
if (unsaved && Date.now() - unsaved.saved_at < 86400e3) {
  try {
    openForm(unsaved.item, unsaved);
  } catch {   // bentuknya dari versi lama
    kept.drop();
  }
} else kept.drop();
