// Setting: bagian Backup ke Google Sheets. Isi file kunci hanya dibaca saat Simpan, tidak ditampilkan atau disimpan.
// Kabar baru tidak boleh menimpa isian yang sedang diubah, jadi baris tahun diperbarui tanpa dibuat ulang.
import { api, busy, el, errorText, loadError, MONTHS } from "/static/shell.js";

const $ = (id) => document.getElementById(id);

// ---- dipakai juga oleh settings.js ----------------------------------------------------------
export const errorSlot = (form, key) => form.querySelector(`[data-error="${key}"]`);

export function clearErrors(form) {
  for (const p of form.querySelectorAll("[data-error]")) p.textContent = "";
}

/** Menaruh detail "<kolom>: pesan" di bawah kolomnya; false bila kolom itu tidak ada di form ini. */
export function showFieldError(form, detail) {
  const i = detail.indexOf(": ");
  const slot = i > 0 ? errorSlot(form, detail.slice(0, i)) : null;
  if (!slot) return false;
  slot.textContent = detail.slice(i + 2);
  form.elements[detail.slice(0, i)]?.focus();
  return true;
}

export function say(node, text, isError = false) {
  node.className = isError ? "error" : "note";
  node.textContent = text;
}

/** "2026-12-25T13:20" -> "25 Des 2026, 13:20". */
export const when = (at) => `${Number(at.slice(8, 10))} ${MONTHS[Number(at.slice(5, 7)) - 1].slice(0, 3)} ${at.slice(0, 4)}, ${at.slice(11)}`;

// ---- keadaan --------------------------------------------------------------------------------
const MAX_KEY_FILE = 100 * 1024;   // kunci akun layanan hanya beberapa KB
const GAP_MS = 500;                // kabar beruntun digabung
const rows = new Map();            // tahun -> baris
let data = null;                   // jawaban server terakhir
let turn = 0;                      // bertambah saat Simpan: jawaban GET yang lebih lama dibuang
let loading = null, again = false, sending = false;
let only = null;                   // tahun yang tombolnya ditekan; null berarti semua tahun

const autoChanged = () => $("sheets-auto").checked !== data.auto;
const linkChanged = (row) => row.input.value.trim() !== row.link;
const dirty = () => autoChanged() || $("sheets-key").files.length > 0 || [...rows.values()].some(linkChanged);

// ---- tampilan -------------------------------------------------------------------------------
function yearRow(year) {
  const id = `sheets-link-${year}`;
  const input = el("input", { id, name: `links.${year}`, type: "url", inputmode: "url", autocomplete: "off",
                              spellcheck: "false", placeholder: "isi link spreadsheet" });
  const open = el("a", { class: "btn", target: "_blank", rel: "noopener", text: "Buka",
                         "aria-label": `Buka spreadsheet ${year}`, hidden: true });
  const syncBtn = el("button", { class: "btn", type: "button", text: "Sinkronkan", "aria-label": `Sinkronkan ${year}`,
                                 hidden: true, disabled: true, onclick: (ev) => sync(ev.currentTarget, null, year) });
  const count = el("td", { class: "r num sheets-count" });
  const last = el("td", { class: "num sheets-last" });
  const status = el("div", { class: "sheets-status" });   // masalah tahun ini, di bawah link-nya
  const node = el("tr", {},
    el("th", { scope: "row", class: "num" }, el("label", { for: id, text: String(year) })),
    el("td", { class: "sheets-link" }, el("div", { class: "field" }, input,
      el("p", { class: "error", "data-error": `links.${year}`, role: "alert" })), status),
    count, last, el("td", { class: "sheets-btns" }, el("div", {}, open, syncBtn)));
  return { year, node, input, open, syncBtn, count, last, status, link: "", shown: "", approve: null };
}

function lastText(y) {
  if (y.last) return `${when(y.last.at)} · ${y.last.how === "manual" ? "manual" : "otomatis"}`;
  return y.state === "no_link" ? "Belum ada link" : "Belum pernah";
}

function statusParts(row, y) {
  row.approve = null;
  if (y.state === "blocked") {
    row.approve = el("button", { class: "btn", type: "button", text: "Tetap sinkronkan",
                                 onclick: (ev) => sync(ev.currentTarget, { [y.year]: y.missing }) });
    return [el("p", { class: "error", role: "alert",
      text: `${y.missing} transaksi di Sheets sudah tidak ada di app. Sinkron dihentikan supaya bisa Anda periksa dulu.` }), row.approve];
  }
  if (y.state === "error") return [el("p", { class: "error", role: "alert", text: y.message })];
  if (y.state === "pending" && y.last) return [el("p", { class: "note", text: "Ada perubahan yang belum disinkronkan" })];
  return [];
}

/** `sent`: isian yang baru disimpan (tahun -> teks); yang tidak diubah lagi sejak itu mengikuti server. */
function paintRow(row, y, sent) {
  const follow = !linkChanged(row) || (sent && row.input.value === sent.get(row.year));
  row.link = y.link;
  if (follow && row.input.value !== y.link) row.input.value = y.link;
  row.open.hidden = row.syncBtn.hidden = !y.link;
  if (y.link) row.open.setAttribute("href", y.link);
  else row.open.removeAttribute("href");
  const shown = JSON.stringify([y.state, y.count, y.message, y.missing, y.last]);
  if (shown !== row.shown) {   // tombol yang sedang difokus tidak diganti tanpa perlu
    row.shown = shown;
    row.count.textContent = String(y.count);
    row.last.textContent = lastText(y);
    row.status.replaceChildren(...statusParts(row, y));
  }
}

function paintYears(years, sent) {
  const list = $("sheets-years");
  const keep = new Set(years.map((y) => y.year));
  for (const [year, row] of rows) {
    if (keep.has(year) || linkChanged(row)) continue;
    row.node.remove();
    rows.delete(year);
  }
  let next = list.firstElementChild;   // baris lama tidak dipindah, supaya fokus dan kursornya tetap
  for (const y of years) {
    let row = rows.get(y.year);
    if (!row) {
      row = yearRow(y.year);
      rows.set(y.year, row);
      list.insertBefore(row.node, next);
    } else {
      while (next && next !== row.node) next = next.nextElementSibling;
      next = row.node.nextElementSibling;
    }
    paintRow(row, y, sent);
  }
}

function summary() {
  if (data.key_unreadable) return "Bermasalah";
  if (!data.key_set || !data.years.some((y) => y.link)) return "Belum diatur";
  if (data.years.some((y) => y.state === "error" || y.state === "blocked")) return "Bermasalah";
  const latest = data.years.map((y) => y.last?.at).filter(Boolean).sort().pop();
  return `${data.auto ? "Otomatis" : "Manual"} · ${latest ? `Sinkron terakhir ${when(latest)}` : "Belum pernah sinkron"}`;
}

/** Kenapa tombol sinkron mati; teks kosong berarti boleh ditekan. */
function blocker() {
  if (!data.key_set || !data.years.some((y) => y.link)) return "Isi file kunci dan link spreadsheet, lalu Simpan.";
  return dirty() ? "Ada isian yang belum disimpan. Simpan dulu, lalu sinkronkan." : "";
}

function paintButtons() {
  if (!data) return;
  const why = blocker(), running = data.running || sending, btn = $("sheets-sync");
  if (!running) only = null;
  btn.disabled = running || why !== "";
  btn.classList.toggle("is-busy", running && only === null);
  btn.textContent = running && only === null ? "Menyinkronkan…" : "Sinkronkan sekarang";
  $("sheets-why").textContent = running ? "" : why;
  for (const row of rows.values()) {
    row.syncBtn.disabled = running || why !== "";
    row.syncBtn.classList.toggle("is-busy", running && only === row.year);
    if (row.approve) row.approve.disabled = running || dirty();
  }
}

function paint(next, sent) {
  const follow = !data || !autoChanged() || (sent && $("sheets-auto").checked === sent.auto);
  data = next;
  if (follow) $("sheets-auto").checked = data.auto;
  $("sheets-sum").textContent = summary();
  $("sheets-key-state").textContent = data.key_unreadable ? "tidak terbaca, unggah ulang" : data.key_set ? "terisi" : "belum diisi";
  $("sheets-share").hidden = !data.email;
  $("sheets-email").textContent = data.email;
  paintYears(data.years, sent?.links);
  paintButtons();
}

/** Ambil keadaan terbaru. Panggilan yang datang selagi menunggu digabung menjadi satu permintaan susulan. */
export function refreshSheets() {
  if (loading) {
    again = true;
    return loading;
  }
  loading = (async () => {
    do {
      again = false;
      const mine = turn;
      try {
        const next = await api("/api/sheets");
        if (mine !== turn) continue;
        paint(next);
        $("sheets-load").replaceChildren();
        $("sheets-save").disabled = false;
      } catch (e) {
        if (!data) {
          $("sheets-sum").textContent = "Gagal memuat";
          loadError($("sheets-load"), e, refreshSheets);
        } else {   // jalannya sinkron tidak diketahui: tombolnya jangan ikut macet
          data.running = false;
          paintButtons();
        }
      }
      if (again) await new Promise((done) => setTimeout(done, GAP_MS));
    } while (again);
  })().finally(() => { loading = null; });
  return loading;
}

// ---- tindakan -------------------------------------------------------------------------------
async function save(ev) {
  ev.preventDefault();
  if (!data || $("sheets-save").disabled) return;
  const form = ev.currentTarget, msg = $("sheets-msg"), picker = $("sheets-key");
  clearErrors(form);
  say(msg, "");
  const body = {}, links = {};
  const sent = { auto: $("sheets-auto").checked, links: new Map() };
  if (autoChanged()) body.auto = sent.auto;
  for (const row of rows.values()) {
    sent.links.set(row.year, row.input.value);
    if (linkChanged(row)) links[row.year] = row.input.value.trim();
  }
  if (Object.keys(links).length) body.links = links;
  const file = picker.files[0];
  if (!file && !Object.keys(body).length) return say(msg, "Tidak ada perubahan.");
  await busy($("sheets-save"), "Menyimpan…", async () => {
    try {
      if (file) {
        // isian kosong berarti hapus kunci, jadi file kosong tidak boleh terkirim
        const text = file.size > MAX_KEY_FILE ? null : await file.text().catch(() => "");
        if (!text?.trim()) {
          picker.value = "";
          errorSlot(form, "key").textContent = text === null ? "file terlalu besar untuk kunci akun layanan" : "file kosong atau tidak bisa dibaca";
          return;
        }
        body.key = text;
      }
      const next = await api("/api/sheets", { method: "PUT", body });
      turn++;
      picker.value = "";
      paint(next, sent);
      say(msg, "Tersimpan.");
    } catch (e) {
      if (e.status === 422 && e.message.startsWith("key: ")) picker.value = "";
      if (!(e.status === 422 && showFieldError(form, e.message))) say(msg, `Gagal menyimpan: ${errorText(e)}`, true);
    }
  });
  paintButtons();
}

/** Tidak menunggu sinkron selesai; jalannya dikabarkan server. */
async function sync(btn, approve, year = null) {
  if (sending || btn.disabled) return;
  const msg = $("sheets-msg");
  say(msg, "");
  sending = true;
  only = year;
  paintButtons();
  try {
    await api("/api/sheets/sync", { body: { ...(approve && { approve }), ...(year && { years: [String(year)] }) } });
    turn++;
    data.running = true;
  } catch (e) {
    say(msg, `Gagal: ${errorText(e)}`, true);
  } finally {
    sending = false;
    paintButtons();
    refreshSheets();
  }
}

async function copyEmail() {
  const msg = $("sheets-copy-msg");
  try {
    await navigator.clipboard.writeText(data.email);
    say(msg, "Tersalin.");
  } catch {
    getSelection().selectAllChildren($("sheets-email"));   // tanpa HTTPS browser menolak menyalin
    say(msg, "Tidak bisa menyalin otomatis. Salin teks yang terpilih.", true);
  }
}

export function initSheets() {
  const form = $("sheets-form");
  form.addEventListener("submit", save);
  form.addEventListener("input", paintButtons);
  form.addEventListener("change", paintButtons);
  $("sheets-sync").addEventListener("click", (ev) => sync(ev.currentTarget));
  $("sheets-copy").addEventListener("click", copyEmail);
}
