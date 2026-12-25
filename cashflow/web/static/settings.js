// Setting: Telegram, koneksi AI, nama pemilik, impor CSV, dan ganti password.
// Token, chat ID, dan API key tidak pernah dikirim server: kolomnya selalu kosong, kosong = tidak diubah.
import { formatRp } from "/static/money.js";
import { api, busy, el, errorText, initShell, loadError, MONTHS } from "/static/shell.js";

const $ = (id) => document.getElementById(id);
const view = { saved: null };

const forms = { telegram: $("telegram-form"), ai: $("ai-form"), owner: $("owner-names") };
const SECRETS = {
  telegram_bot_token: { name: "Token", empty: "Belum ada token.", title: "Hapus token?" },
  telegram_chat_id: { name: "Chat ID", empty: "Belum ada chat ID.", title: "Hapus chat ID?" },
  ai_api_key: { name: "API key", empty: "Belum ada API key.", title: "Hapus API key?" },
};
const URL_EXAMPLES = { openai: "https://nano-gpt.com/api/v1", anthropic: "https://api.anthropic.com" };
const BOT_STATES = {
  off: ["Mati", "muted"], connecting: ["Menghubungkan…", ""], ok: ["Tersambung", "up"],
  bad_token: ["Token salah", "down"], conflict: ["Token dipakai app lain", "down"], error: ["Gangguan", "down"],
};

const errorSlot = (form, key) => form.querySelector(`[data-error="${key}"]`);

function clearErrors(form) {
  for (const p of form.querySelectorAll("[data-error]")) p.textContent = "";
}

/** Menaruh detail "<kolom>: pesan" di bawah kolomnya; false bila kolom itu tidak ada di form ini. */
function showFieldError(form, detail) {
  const i = detail.indexOf(": ");
  const slot = i > 0 ? errorSlot(form, detail.slice(0, i)) : null;
  if (!slot) return false;
  slot.textContent = detail.slice(i + 2);
  form.elements[detail.slice(0, i)]?.focus();
  return true;
}

function say(node, text, isError = false) {
  node.className = isError ? "error" : "note";
  node.textContent = text;
}

// ---- setting ------------------------------------------------------------------------------
/** Petunjuk dan tombol hapus kolom rahasia; isi kolom lain tidak disentuh. */
function paintSecrets() {
  const s = view.saved;
  for (const [key, secret] of Object.entries(SECRETS)) {
    const set = s[`${key}_set`], broken = s[`${key}_unreadable`];
    const hint = document.querySelector(`[data-hint="${key}"]`);
    const tail = s[`${key}_hint`];
    hint.textContent = broken
      ? `${secret.name} yang tersimpan tidak bisa dibaca lagi. Isi ulang.`
      : set ? `tersimpan${tail ? ` ${tail}` : ""} · kosongkan kalau tidak diubah` : secret.empty;
    hint.classList.toggle("down", !!broken);
    document.querySelector(`[data-clear="${key}"]`).hidden = !(set || broken);
  }
}

function paintKind() {
  const kind = forms.ai.elements.ai_kind.value;
  forms.ai.elements.ai_base_url.placeholder = URL_EXAMPLES[kind];
  $("ai-url-hint").textContent = `Contoh: ${URL_EXAMPLES[kind]}. Setelah disimpan, alamat bisa tampil lebih lengkap.`;
  $("ai-kind-hint").hidden = !view.saved || kind === view.saved.ai_kind;
}

/** Mengisi satu form dari yang tersimpan, supaya ketikan di form lain tidak hilang. */
function fill(name) {
  const s = view.saved, f = forms[name].elements;
  if (name === "telegram") {
    f.telegram_bot_token.value = "";
    f.telegram_chat_id.value = "";
    f.bot_enabled.checked = s.bot_enabled;
  } else if (name === "ai") {
    f.ai_kind.value = s.ai_kind;
    f.ai_base_url.value = s.ai_base_url;
    f.ai_model.value = s.ai_model;
    f.ai_api_key.value = "";
    paintKind();
  } else {
    f.owner_names.value = s.owner_names;
  }
}

/** Yang berbeda dari yang tersimpan; objek kosong berarti tidak ada perubahan. */
function changesIn(name) {
  const s = view.saved, f = forms[name].elements, out = {};
  if (name === "telegram") {
    for (const key of ["telegram_bot_token", "telegram_chat_id"]) {
      if (f[key].value.trim()) out[key] = f[key].value.trim();
    }
    if (f.bot_enabled.checked !== s.bot_enabled) out.bot_enabled = f.bot_enabled.checked;
  } else if (name === "ai") {
    const kind = f.ai_kind.value, url = f.ai_base_url.value.trim(), key = f.ai_api_key.value.trim();
    if (kind !== s.ai_kind) out.ai_kind = kind;
    // key baru dan tipe baru selalu disertai alamatnya: server menolak key lama untuk alamat lain
    if (url !== s.ai_base_url || kind !== s.ai_kind || key) out.ai_base_url = url;
    if (f.ai_model.value.trim() !== s.ai_model) out.ai_model = f.ai_model.value.trim();
    if (key) out.ai_api_key = key;
  } else if (f.owner_names.value.trim() !== s.owner_names) {
    out.owner_names = f.owner_names.value.trim();
  }
  return out;
}

async function save(ev, name) {
  ev.preventDefault();
  if (!view.saved) return;
  const form = forms[name];
  const msg = $(`${name}-msg`);
  clearErrors(form);
  say(msg, "");
  const changes = changesIn(name);
  if (!Object.keys(changes).length) return say(msg, "Tidak ada perubahan.");
  await busy(form.querySelector('button[type="submit"]'), "Menyimpan…", async () => {
    try {
      view.saved = await api("/api/settings", { body: changes });
      fill(name);
      paintSecrets();
      clearTest(name);
      say(msg, "Tersimpan.");
      if (name === "telegram") refreshStatus();
    } catch (e) {
      if (!(e.status === 422 && showFieldError(form, e.message))) say(msg, `Gagal menyimpan: ${errorText(e)}`, true);
    }
  });
}

function confirmDialog(title, message, onConfirm) {
  const err = el("p", { class: "error", role: "alert" });
  const cancel = el("button", { class: "btn", type: "button", text: "Batal", onclick: () => box.close() });
  const ok = el("button", { class: "btn danger", type: "button", text: "Hapus", onclick: () =>
    busy(ok, "Menghapus…", async () => {
      cancel.disabled = true;
      try {
        await onConfirm();
        box.close();
      } catch (e) {
        err.textContent = errorText(e);
      } finally {
        cancel.disabled = false;
      }
    }) });
  const box = el("dialog", { class: "modal confirm-modal", "aria-label": title },
    el("div", { class: "modal-body" },
      el("h4", { class: "modal-title", text: title }),
      el("p", { class: "modal-text", text: message }),
      err),
    el("div", { class: "modal-actions" }, cancel, ok));
  box.addEventListener("cancel", (ev) => { if (box.querySelector(".is-busy")) ev.preventDefault(); });
  box.addEventListener("close", () => { box.remove(); document.body.classList.remove("modal-open"); });
  document.body.append(box);
  document.body.classList.add("modal-open");
  box.showModal();
  cancel.focus();
}

function clearSecret(btn) {
  const key = btn.dataset.clear;
  const form = btn.closest("form");
  const name = form === forms.ai ? "ai" : "telegram";
  confirmDialog(SECRETS[key].title, `${SECRETS[key].name} yang tersimpan akan dihapus. Untuk memakainya lagi harus diisi ulang.`,
    async () => {
      view.saved = await api("/api/settings", { body: { [key]: "" } });
      clearErrors(form);
      form.elements[key].value = "";
      paintSecrets();
      clearTest(name);
      say($(`${name}-msg`), `${SECRETS[key].name} dihapus.`);
      if (name === "telegram") refreshStatus();
    });
}

async function loadSettings() {
  try {
    view.saved = await api("/api/settings");
  } catch (e) {
    loadError($("load-box"), e, loadSettings);
    return;
  }
  $("load-box").replaceChildren();
  for (const name of Object.keys(forms)) {
    fill(name);
    forms[name].querySelector('button[type="submit"]').disabled = false;
  }
  paintSecrets();
  $("test-telegram").disabled = false;
  $("test-ai").disabled = false;
}

// ---- tes koneksi ----------------------------------------------------------------------------
/** Hasil tes lama tidak berlaku lagi setelah isinya diganti. */
function clearTest(name) {
  const msg = $(`test-${name}-msg`);
  if (msg) say(msg, "");
}

async function test(name, label) {
  const msg = $(`test-${name}-msg`);
  say(msg, "");
  // tes selalu memakai yang tersimpan, jadi isian yang belum disimpan jangan dianggap ikut dites
  if (Object.keys(changesIn(name)).length) return say(msg, "Ada perubahan yang belum disimpan. Simpan dulu, lalu tes.", true);
  await busy($(`test-${name}`), label, async () => {
    try {
      const r = await api(`/api/test/${name}`, { body: {} });
      say(msg, `${r.ok ? "Berhasil" : "Gagal"}: ${r.detail}`, !r.ok);
    } catch (e) {
      say(msg, `Gagal: ${errorText(e)}`, true);
    }
  });
}

// ---- status bot -------------------------------------------------------------------------------
let statusToken = 0;

async function refreshStatus() {
  const token = ++statusToken;
  let state, detail;
  try {
    ({ state, detail } = await api("/api/bot/status"));
  } catch (e) {
    detail = errorText(e);
  }
  if (token !== statusToken) return;
  const [label, cls] = BOT_STATES[state] || ["Tidak diketahui", "muted"];
  $("bot-state").className = `v ${cls}`;
  $("bot-state").textContent = label;
  $("bot-detail").hidden = !detail;
  $("bot-detail").textContent = detail || "";
}

// ---- impor ------------------------------------------------------------------------------------
const IMPORT_FIELDS = [["time", "Waktu"], ["type", "Tipe"], ["description", "Keterangan"], ["amount", "Nilai"],
  ["deduction", "Potongan / admin (opsional)"], ["deduction_note", "Keterangan potongan (opsional)"]];
const ORDERS = [["dmy", "hari/bulan (25/12/2026)"], ["mdy", "bulan/hari (12/25/2026)"]];
// chosen: urutan tanggal yang dipilih pemilik; selama kosong, server menebak dari kolom waktu yang dipakai
const imp = { csv: null, columns: null, order: null, chosen: null, ready: 0, token: 0 };
const MAX_BODY = 4 * 1024 * 1024;   // sama dengan batas server, yang menghitung seluruh isi JSON
const BODY_MARGIN = 1024;           // ruang untuk pilihan kolom dan urutan tanggal
const TOO_BIG = "File terlalu besar, maksimal 4 MB";

/** "2026-12-25T13:20" -> "25 Des 2026, 13:20"; tahun ikut tampil supaya tanggal yang salah baca kelihatan. */
const when = (at) => `${Number(at.slice(8, 10))} ${MONTHS[Number(at.slice(5, 7)) - 1].slice(0, 3)} ${at.slice(0, 4)}, ${at.slice(11)}`;

function paintCommit(enabled) {
  $("import-commit").textContent = `Impor ${imp.ready} transaksi`;
  $("import-commit").disabled = !enabled || imp.ready === 0;
}

function resetImport() {
  imp.token++;   // jawaban yang masih di jalan diabaikan
  Object.assign(imp, { csv: null, columns: null, order: null, chosen: null, ready: 0 });
  $("import-preview").hidden = true;
  $("import-columns").replaceChildren();
  $("import-result").replaceChildren();
  $("import-error").textContent = "";
  $("commit-error").textContent = "";
  paintCommit(false);
}

function choice(id, label, options, value, onChange) {
  const select = el("select", { id }, options.map(([v, text]) => el("option", { value: v, text })));
  select.value = value;
  select.addEventListener("change", () => onChange(select.value));
  return el("div", { class: "field" }, el("label", { for: id, text: label }), select);
}

function paintColumns(headers) {
  const options = [["", "— tidak ada —"], ...headers.map((h, i) => [String(i), h || `Kolom ${i + 1}`])];
  $("import-columns").replaceChildren(
    ...IMPORT_FIELDS.map(([field, label]) => choice(`col-${field}`, label, options, String(imp.columns[field] ?? ""), (v) => {
      imp.columns[field] = v === "" ? null : Number(v);
      preview();
    })),
    choice("date-order", "Urutan tanggal", ORDERS, imp.order, (v) => { imp.chosen = v; preview(); }));
}

function tile(label, value) {
  return el("div", { class: "cyc-tile" }, el("span", { class: "cyc-tile-lbl", text: label }),
    el("span", { class: "cyc-tile-main num", text: value }));
}

function sampleRow(item) {
  const income = item.type === "in";
  const extra = item.deduction
    ? `Nilai ${formatRp(item.amount)} ${income ? "− potongan" : "+ admin"} ${formatRp(item.deduction)}` +
      (item.deduction_note ? ` (${item.deduction_note})` : "")
    : "";
  return el("tr", {},
    el("td", { class: "desc" }, item.description, extra && el("span", { class: "sub", text: extra })),
    el("td", { class: "muted num", text: when(item.occurred_at) }),
    el("td", { class: "r amount" },
      el("span", { class: "label", text: income ? "Pemasukan" : "Pengeluaran" }),
      el("span", { class: `num ${income ? "up" : "down"}`, text: `${income ? "+" : "−"}${formatRp(item.total)}` })));
}

function table(heads, rows) {
  return el("table", { class: "table-blocks tx-table" },
    el("thead", {}, el("tr", {}, heads.map(([text, cls]) => el("th", { class: cls, text })))),
    el("tbody", {}, rows));
}

function paintResult(data) {
  const alert = (text) => el("p", { class: "error", role: "alert", text });
  const parts = [];
  if (data.problem) parts.push(alert(data.problem));
  parts.push(...data.warnings.map((w) => alert(`Peringatan: ${w}`)));
  if (!data.problem) {
    parts.push(el("div", { class: "cyc-tiles tx-tiles" }, tile("Siap diimpor", String(data.ready)),
      tile("Sudah tercatat", String(data.existing)), tile("Bermasalah", String(data.bad_count))));
  }
  if (data.ready) {
    parts.push(el("div", { class: "kv tx-total" },
      [["Masuk", data.totals.in], ["Keluar", data.totals.out], ["Sisa", data.totals.net]].flatMap(([k, v]) =>
        [el("span", { class: "k", text: `${k} (yang siap)` }), el("span", { class: "v num", text: formatRp(v) })])));
    parts.push(el("p", { class: "label", text: `Contoh ${data.sample.length} baris pertama yang siap` }),
      table([["Keterangan", ""], ["Waktu", ""], ["Total", "r"]], data.sample.map(sampleRow)));
  }
  if (data.bad.length) {
    const shown = data.bad.length < data.bad_count ? ` (menampilkan ${data.bad.length} dari ${data.bad_count})` : "";
    parts.push(el("p", { class: "label", text: `Baris bermasalah, tidak ikut diimpor${shown}` }),
      el("div", { class: "scroll" }, table([["Baris", ""], ["Alasan", ""]], data.bad.map((b) => el("tr", {},
        el("td", { class: "num", text: `Baris ${b.row}` }), el("td", { class: "desc", text: b.reason }))))));
  }
  $("import-result").replaceChildren(...parts);
}

async function preview() {
  const token = ++imp.token;
  $("import-error").textContent = "";
  $("commit-error").textContent = "";
  say($("import-msg"), "Memeriksa file…");
  paintCommit(false);
  const body = { csv: imp.csv };
  if (imp.columns) body.columns = imp.columns;
  if (imp.chosen) body.date_order = imp.chosen;
  try {
    const data = await api("/api/import/preview", { body });
    if (token !== imp.token) return;
    const first = !imp.columns;
    imp.columns = data.columns;
    imp.order = data.date_order;
    imp.ready = data.problem ? 0 : data.ready;
    if (first) paintColumns(data.headers);
    $("date-order").value = data.date_order;
    paintResult(data);
    $("import-preview").hidden = false;
    say($("import-msg"), "");
    paintCommit(true);
  } catch (e) {
    if (token !== imp.token) return;
    say($("import-msg"), "");
    imp.ready = 0;
    paintCommit(false);
    $("import-result").replaceChildren();   // pratinjau lama tidak cocok lagi dengan pilihan sekarang
    $("import-error").textContent = errorText(e);
  }
}

async function pickFile(input) {
  resetImport();
  say($("import-msg"), "");
  const file = input.files[0];
  if (!file) return;
  const fail = (message) => { $("import-error").textContent = message; };
  if (file.size > MAX_BODY) return fail(TOO_BIG);
  const token = imp.token;
  let bytes, text;
  try {
    bytes = await file.arrayBuffer();
  } catch {
    return fail("File tidak bisa dibaca.");
  }
  if (token !== imp.token) return;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);   // BOM ikut dibuang
  } catch {
    return fail("File ini bukan UTF-8, jadi hurufnya bisa rusak. Simpan ulang sebagai \"CSV UTF-8\", lalu pilih lagi.");
  }
  // tanda kutip dan baris baru di-escape di JSON, jadi isi kiriman bisa lebih besar dari filenya
  if (new TextEncoder().encode(JSON.stringify({ csv: text })).length > MAX_BODY - BODY_MARGIN) return fail(TOO_BIG);
  imp.csv = text;
  preview();
}

async function commit(ev) {
  ev.preventDefault();
  if ($("import-commit").disabled) return;
  const locked = [$("import-file"), ...$("import-columns").querySelectorAll("select")];
  $("commit-error").textContent = "";
  let done = null;
  await busy($("import-commit"), "Mengimpor…", async () => {
    for (const node of locked) node.disabled = true;
    try {
      done = await api("/api/import/commit", { body: { csv: imp.csv, columns: imp.columns, date_order: imp.order } });
    } catch (e) {
      $("commit-error").textContent = errorText(e);
    } finally {
      for (const node of locked) node.disabled = false;
    }
  });
  if (!done) return;
  resetImport();
  $("import-file").value = "";
  say($("import-msg"), `${done.added} transaksi ditambahkan. ${done.existing} sudah tercatat dan ` +
    `${done.bad_count} baris bermasalah dilewati.`);
}

// ---- password ---------------------------------------------------------------------------------
async function changePassword(ev) {
  ev.preventDefault();
  const form = ev.currentTarget;
  const msg = $("password-msg");
  clearErrors(form);
  say(msg, "");
  const { old, new: next, confirm: again } = form.elements;
  if (!old.value) return void (errorSlot(form, "old").textContent = "wajib diisi");
  if (!next.value) return void (errorSlot(form, "new").textContent = "wajib diisi");
  if (next.value !== again.value) return void (errorSlot(form, "confirm").textContent = "tidak sama dengan password baru");
  await busy(form.querySelector('button[type="submit"]'), "Mengganti…", async () => {
    try {
      await api("/api/password", { body: { old: old.value, new: next.value } });
      form.reset();
      say(msg, "Password diganti. Sesi lain sudah dikeluarkan.");
    } catch (e) {
      if (e.status === 400) errorSlot(form, "old").textContent = e.message;
      else if (!(e.status === 422 && showFieldError(form, e.message))) say(msg, `Gagal: ${errorText(e)}`, true);
    }
  });
}

// ---- wiring -----------------------------------------------------------------------------------
for (const [name, form] of Object.entries(forms)) form.addEventListener("submit", (ev) => save(ev, name));
for (const btn of document.querySelectorAll("[data-clear]")) btn.addEventListener("click", () => clearSecret(btn));
forms.ai.elements.ai_kind.addEventListener("change", paintKind);
$("test-telegram").addEventListener("click", () => test("telegram", "Mengirim…"));
$("test-ai").addEventListener("click", () => test("ai", "Membaca…"));
$("import-file").addEventListener("change", (ev) => pickFile(ev.currentTarget));
// dikosongkan saat dibuka, supaya memilih file yang sama (sesudah diperbaiki) tetap dibaca ulang
$("import-file").addEventListener("click", (ev) => { ev.currentTarget.value = ""; });
$("import-form").addEventListener("submit", commit);
$("password-form").addEventListener("submit", changePassword);

initShell();
paintKind();
loadSettings();
refreshStatus();
setInterval(() => { if (!document.hidden) refreshStatus(); }, 5000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshStatus(); });
