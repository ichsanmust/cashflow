// Setting: Telegram, koneksi AI, impor CSV, dan ganti password. Backup ke Google Sheets ada di sheets.js, kategori di categories.js, widget iPhone di widget.js.
// Token, chat ID, dan API key tidak pernah dikirim server: kolomnya selalu kosong, kosong = tidak diubah.
import { initCategories } from "/static/categories.js";
import { infoIcon } from "/static/info.js";
import { onPrivacy, rp } from "/static/privacy.js";
import { catchFiles, dropzone, progressBar } from "/static/dropzone.js";
import { clearErrors, errorSlot, initSheets, refreshSheets, say, showFieldError, when } from "/static/sheets.js";
import { api, busy, download, el, errorText, initShell, live, loadError, upload } from "/static/shell.js";
import { initWidget } from "/static/widget.js";

const $ = (id) => document.getElementById(id);
const view = { saved: null };
const form = $("settings-form");
const SECRETS = { telegram_bot_token: "Token", telegram_chat_id: "Chat ID" };
const INFO = {
  "tg-enabled": ["Bot aktif", "Saklar untuk membaca pesan Telegram. Kalau dimatikan, bot tidak membalas dan struk yang Anda kirim menunggu sampai bot dinyalakan lagi. Halaman web tetap jalan."],
  "tg-token": ["Token bot Telegram", "Kunci bot Telegram Anda. Didapat dari @BotFather, bentuknya angka:huruf. Setelah disimpan, nilainya tidak ditampilkan lagi."],
  "clear-token": ["Hapus token tersimpan", "Aktifkan lalu tekan Simpan untuk menghapus token yang tersimpan. Bot berhenti sampai token diisi lagi."],
  "tg-chat": ["Chat ID Telegram", "Nomor chat pribadi Anda. Bot hanya melayani chat ini. Kirim /start ke bot untuk melihat nomornya."],
  "clear-chat": ["Hapus chat ID tersimpan", "Aktifkan lalu tekan Simpan untuk menghapus chat ID yang tersimpan. Bot hanya membalas /start sampai diisi lagi."],
  "pw-old": ["Password lama", "Password yang sekarang dipakai untuk login ke halaman ini."],
  "pw-new": ["Password baru", "Password login yang baru, minimal 10 karakter. Setelah diganti, perangkat lain yang sedang login otomatis keluar."],
  "pw-confirm": ["Ulangi password baru", "Ketik ulang password baru untuk memastikan tidak salah ketik."],
};
const BOT_STATES = {
  off: ["Mati", "muted"], connecting: ["Menghubungkan…", ""], ok: ["Tersambung", "up"],
  bad_token: ["Token salah", "down"], conflict: ["Token dipakai app lain", "down"], error: ["Gangguan", "down"],
};

const labelRow = (id, label, info) =>
  el("div", { class: "label-row" }, el("label", { for: id, text: label }), infoIcon(label, info));

function addInfo() {
  for (const [id, [label, text]] of Object.entries(INFO)) {
    const old = document.querySelector(`label[for="${id}"]`);
    if (old.classList.contains("check")) old.append(infoIcon(label, text));
    else old.replaceWith(labelRow(id, label, text));
  }
}

function confirmDialog({ title, message, label, busyLabel, danger, onConfirm }) {
  const err = el("p", { class: "error", role: "alert" });
  const cancel = el("button", { class: "btn", type: "button", text: "Batal", onclick: () => box.close() });
  const ok = el("button", { class: `btn ${danger ? "danger" : "primary"}`, type: "button", text: label, onclick: () =>
    busy(ok, busyLabel, async () => {
      cancel.disabled = true;
      err.textContent = "";
      try {
        await onConfirm();
        box.close();
      } catch (e) {
        err.textContent = errorText(e);
      } finally {
        cancel.disabled = false;
      }
    }) });
  const box = openDialog("confirm-modal", title, [
    el("div", { class: "modal-body" },
      el("h4", { class: "modal-title", text: title }),
      el("p", { class: "modal-text", text: message }),
      err),
    el("div", { class: "modal-actions" }, cancel, ok)]);
  cancel.focus();
}

function openDialog(cls, label, content) {
  const box = el("dialog", { class: `modal ${cls}`, "aria-label": label }, content);
  // jangan ditutup (Esc) selagi menunggu server
  box.addEventListener("cancel", (ev) => { if (box.querySelector(".is-busy")) ev.preventDefault(); });
  box.addEventListener("close", () => { box.remove(); document.body.classList.remove("modal-open"); });
  document.body.append(box);
  document.body.classList.add("modal-open");
  box.showModal();
  return box;
}

// ---- setting ------------------------------------------------------------------------------
/** Kolom rahasia: petunjuk di dalam kolom, dan toggle hapus bila ada yang tersimpan. Baru dihapus saat Simpan. */
function paintSecret(key) {
  const s = view.saved, input = form.elements[key], clear = form.elements[`clear_${key}`];
  const set = s[`${key}_set`], broken = s[`${key}_unreadable`], tail = s[`${key}_hint`];
  if (clear.checked) input.value = "";
  input.disabled = clear.checked;
  input.placeholder = clear.checked ? "akan dihapus saat Simpan"
    : broken ? "tidak bisa dibaca lagi, isi ulang"
    : set ? `tersimpan${tail ? ` ${tail}` : ""}, isi untuk mengganti` : "belum diisi";
  clear.closest("label").hidden = !(set || broken);
}

function fill() {
  const s = view.saved;
  form.elements.bot_enabled.checked = s.bot_enabled;
  for (const key of Object.keys(SECRETS)) {
    form.elements[key].value = "";
    form.elements[`clear_${key}`].checked = false;
    paintSecret(key);
  }
  const broken = Object.keys(SECRETS).some((key) => s[`${key}_unreadable`]);
  const missing = Object.keys(SECRETS).filter((key) => !s[`${key}_set`]).map((key) => SECRETS[key].toLowerCase());
  $("telegram-sum").textContent = broken ? "token perlu diisi ulang"
    : missing.length ? `${missing.join(" dan ").replace("chat id", "chat ID")} belum diisi` : "terisi";
}

/** Yang berbeda dari yang tersimpan; objek kosong berarti tidak ada perubahan. */
function changes() {
  const f = form.elements, out = {};
  for (const key of Object.keys(SECRETS)) {
    if (f[`clear_${key}`].checked) out[key] = "";
    else if (f[key].value.trim()) out[key] = f[key].value.trim();
  }
  if (f.bot_enabled.checked !== view.saved.bot_enabled) out.bot_enabled = f.bot_enabled.checked;
  return out;
}

async function save(ev) {
  ev.preventDefault();
  if (!view.saved) return;
  const msg = $("settings-msg");
  clearErrors(form);
  say(msg, "");
  const body = changes();
  if (!Object.keys(body).length) return say(msg, "Tidak ada perubahan.");
  await busy($("settings-save"), "Menyimpan…", async () => {
    try {
      view.saved = await api("/api/settings", { body });
      fill();
      say($("test-telegram-msg"), "");   // hasil tes lama tidak berlaku lagi
      say(msg, "Tersimpan.");
      refreshStatus();
    } catch (e) {
      const known = e.status === 422 && errorSlot(form, e.message.split(": ")[0]);
      if (known) known.closest("details")?.setAttribute("open", "");   // kolom di grup terlipat tidak terlihat
      if (!(known && showFieldError(form, e.message))) say(msg, `Gagal menyimpan: ${errorText(e)}`, true);
    }
  });
}

async function loadSettings() {
  try {
    view.saved = await api("/api/settings");
    fill();
    $("settings-save").disabled = $("test-telegram").disabled = false;
    $("load-box").replaceChildren();
  } catch (e) {
    loadError($("load-box"), e, loadSettings);
  }
}

async function testTelegram() {
  const msg = $("test-telegram-msg");
  say(msg, "");
  // tes selalu memakai yang tersimpan, jadi isian yang belum disimpan jangan dianggap ikut dites
  if (Object.keys(changes()).length) return say(msg, "Ada perubahan yang belum disimpan. Simpan dulu, lalu tes.", true);
  await busy($("test-telegram"), "Mengirim…", async () => {
    try {
      const r = await api("/api/test/telegram", { body: {} });
      say(msg, `${r.ok ? "Berhasil" : "Gagal"}: ${r.detail}`, !r.ok);
    } catch (e) {
      say(msg, `Gagal: ${errorText(e)}`, true);
    }
  });
}

// ---- koneksi AI -----------------------------------------------------------------------------
const KINDS = {
  openai: { label: "OpenAI-compatible", url: "https://nano-gpt.com/api/v1", model: "google/gemma-4-31b-it" },
  anthropic: { label: "Anthropic (Claude)", url: "https://api.anthropic.com", model: "claude-haiku-5-5" },
};
const THINKING = { auto: "bawaan model", on: "aktif", off: "mati" };

function hostOf(url) {
  try { return new URL(url).host; } catch { return url; }
}

const aiKeyWarning = (c) => !c.key_ok && el("div", { class: "llm-sub down", text: "API key tidak terbaca, isi ulang lewat Ubah" });

function aiActiveCard(c) {
  return [
    el("div", { class: "llm-name", text: c.name }),
    el("div", { class: "llm-sub", text: c.model }),
    el("div", { class: "llm-sub", text: `${KINDS[c.kind].label}, ${hostOf(c.base_url)}, thinking ${THINKING[c.thinking]}` }),
    aiKeyWarning(c),
    el("div", { class: "actions" },
      el("button", { class: "btn", type: "button", text: "Tes baca gambar",
                     onclick: (ev) => testAi(c, ev.currentTarget, $("ai-active-msg")) })),
  ].filter(Boolean);
}

function aiTable(list) {
  const cell = (label, ...content) => el("td", { "data-label": label }, ...content);
  const btn = (text, c, onclick) => el("button", { class: "btn", type: "button", text, "aria-label": `${text} ${c.name}`, onclick });
  return el("table", { class: "llm-table" },
    el("thead", {}, el("tr", {}, ["Nama", "Model", "Tipe", "Thinking", "Aksi"].map((t) => el("th", { text: t })))),
    el("tbody", {}, list.map((c) => el("tr", {},
      cell("Nama", el("span", { class: "llm-name", text: c.name }),
        c.active && el("span", { class: "st-badge st-accepted", text: "Dipakai" }), aiKeyWarning(c)),
      cell("Model", c.model),
      cell("Tipe", KINDS[c.kind].label, el("div", { class: "llm-sub", text: hostOf(c.base_url) })),
      cell("Thinking", THINKING[c.thinking]),
      el("td", {}, el("div", { class: "llm-btns" },
        !c.active && btn("Pakai", c, () => useAi(c)),
        btn("Tes", c, (ev) => testAi(c, ev.currentTarget, $("ai-list-msg"))),
        btn("Ubah", c, () => editAi(c)),
        !c.active && btn("Hapus", c, () => deleteAi(c))))))));
}

function renderAi(list) {
  const active = list.find((c) => c.active);
  $("ai-sum").textContent = `${list.length} koneksi, ${active ? `${active.name} dipakai` : "belum ada yang dipakai"}`;
  $("ai-active").replaceChildren(...(active ? aiActiveCard(active)
    : [el("div", { class: "muted", text: "Belum ada koneksi yang dipakai, jadi struk tidak bisa dibaca. Isi di Kelola koneksi AI." })]));
  say($("ai-active-msg"), "");
  $("ai-list").replaceChildren(list.length ? aiTable(list) : el("div", { class: "muted", text: "Belum ada koneksi." }));
}

async function loadAi() {
  try {
    renderAi(await api("/api/ai"));
  } catch (e) {
    for (const id of ["ai-active", "ai-list"]) loadError($(id), e, loadAi);
  }
}

function useAi(c) {
  confirmDialog({ title: `Pakai ${c.name}?`, message: `Struk berikutnya dibaca dengan ${c.model}.`, label: "Pakai",
    busyLabel: "Mengganti…", onConfirm: async () => {
      renderAi(await api(`/api/ai/${c.id}/activate`, { body: {} }));
      say($("ai-list-msg"), `${c.name} sekarang dipakai.`);
    } });
}

function deleteAi(c) {
  confirmDialog({ title: `Hapus ${c.name}?`, message: "API key yang tersimpan ikut terhapus dan tidak bisa dikembalikan.",
    label: "Hapus", busyLabel: "Menghapus…", danger: true, onConfirm: async () => {
      renderAi(await api(`/api/ai/${c.id}`, { method: "DELETE" }));
      say($("ai-list-msg"), `${c.name} dihapus.`);
    } });
}

/** AI diminta membaca gambar contoh, jadi model yang tidak bisa melihat gambar ketahuan. */
async function testAi(c, btn, msg) {
  say(msg, `Menguji ${c.name}…`);
  await busy(btn, "Membaca…", async () => {
    try {
      const r = await api(`/api/ai/${c.id}/test`, { body: {} });
      say(msg, `${c.name} ${r.ok ? "berhasil" : "gagal"}: ${r.detail}`, !r.ok);
    } catch (e) {
      say(msg, `${c.name} gagal: ${errorText(e)}`, true);
    }
  });
}

function aiField(name, label, input, info, hint) {
  input.id = `ai-${name}`;
  input.name = name;
  return el("div", { class: "field" }, labelRow(input.id, label, info), input,
    hint && el("span", { class: "hint", text: hint }), el("p", { class: "error", "data-error": name, role: "alert" }));
}

const choices = (map, selected) =>
  Object.entries(map).map(([v, text]) => el("option", { value: v, text, selected: v === selected }));

/** Form tambah (c kosong) atau ubah koneksi. API key tersimpan tidak pernah ditampilkan. */
function editAi(c) {
  const text = (value, attrs) => el("input", { type: "text", autocomplete: "off", spellcheck: "false", value: value || "", ...attrs });
  const kind = el("select", {}, choices(Object.fromEntries(Object.entries(KINDS).map(([k, v]) => [k, v.label])), c?.kind || "openai"));
  const url = text(c?.base_url, { inputmode: "url", maxlength: 200 });
  const model = text(c?.model, { maxlength: 100 });
  const examples = () => { url.placeholder = KINDS[kind.value].url; model.placeholder = KINDS[kind.value].model; };
  kind.addEventListener("change", examples);
  examples();
  const msg = el("p", { class: "error", role: "alert" });
  const cancel = el("button", { class: "btn", type: "button", text: "Batal", onclick: () => box.close() });
  const ok = el("button", { class: "btn primary", type: "submit", text: "Simpan" });
  const title = c ? "Ubah koneksi AI" : "Tambah koneksi AI";
  const f = el("form", { novalidate: true },
    el("div", { class: "modal-body" },
      el("h4", { class: "modal-title", text: title }),
      aiField("name", "Nama koneksi", text(c?.name, { maxlength: 60, placeholder: "NanoGPT - Gemma" }),
        "Nama bebas untuk membedakan koneksi di daftar. Tidak memengaruhi cara kerja AI."),
      aiField("kind", "Tipe API", kind,
        "Format yang dipakai penyedia. Pilih Anthropic untuk API Claude langsung; penyedia lain seperti NanoGPT atau DeepInfra memakai OpenAI-compatible."),
      aiField("base_url", "URL", url,
        "Alamat API dari dokumentasi penyedia. Contoh untuk tipe yang dipilih tampil di kolom yang kosong."),
      aiField("model", "Model", model,
        "Nama model persis seperti di daftar model penyedia, termasuk huruf besar-kecil dan garis miring.", "harus bisa membaca gambar"),
      aiField("thinking", "Thinking", el("select", {}, choices(
        { auto: "Bawaan model (tidak dikirim)", on: "Aktif", off: "Mati" }, c?.thinking || "auto")),
        "Apakah model berpikir dulu sebelum menjawab. Bawaan model berarti pilihan ini tidak dikirim dan penyedia yang menentukan.",
        "Aktif lebih lambat dan lebih mahal. Kalau tes ditolak penyedia, pilih bawaan model."),
      aiField("api_key", "API key", el("input", { type: "password", autocomplete: "new-password", spellcheck: "false",
        placeholder: c ? "tersimpan, isi untuk mengganti" : "" }),
        "Kunci rahasia dari akun Anda di penyedia AI; pemakaian ditagih ke akun itu. Setelah disimpan, nilainya tidak ditampilkan lagi.",
        "disimpan terenkripsi"),
      msg),
    el("div", { class: "modal-actions" }, cancel, ok));
  f.addEventListener("submit", (ev) => {
    ev.preventDefault();
    clearErrors(f);
    msg.textContent = "";
    const body = Object.fromEntries(new FormData(f));
    busy(ok, "Menyimpan…", async () => {
      cancel.disabled = true;
      try {
        renderAi(await api(c ? `/api/ai/${c.id}` : "/api/ai", { method: c ? "PUT" : "POST", body }));
        box.close();
        say($("ai-list-msg"), `${body.name.trim()} tersimpan.`);
      } catch (e) {
        if (!(e.status === 422 && showFieldError(f, e.message))) msg.textContent = `Gagal menyimpan: ${errorText(e)}`;
      } finally {
        cancel.disabled = false;
      }
    });
  });
  const box = openDialog("tx-modal", title, f);
  f.elements.name.focus();
}

// ---- status bot -------------------------------------------------------------------------------
let statusToken = 0;

function paintStatus({ state, detail }) {
  statusToken++;   // jawaban API yang masih di jalan sudah kalah baru
  const [label, cls] = BOT_STATES[state] || ["Tidak diketahui", "muted"];
  $("bot-state").className = `v ${cls}`;
  $("bot-state").textContent = label;
  $("bot-detail").hidden = !detail;
  $("bot-detail").textContent = detail || "";
}

async function refreshStatus() {
  const token = ++statusToken;
  let status;
  try {
    status = await api("/api/bot/status");
  } catch (e) {
    status = { detail: errorText(e) };
  }
  if (token === statusToken) paintStatus(status);
}

// ---- impor ------------------------------------------------------------------------------------
const IMPORT_FIELDS = [["time", "Waktu"], ["type", "Tipe"], ["category", "Kategori (opsional)"],
  ["description", "Keterangan"],
  ["amount", "Nilai"], ["deduction", "Potongan / admin (opsional)"], ["deduction_note", "Keterangan potongan (opsional)"]];
const ORDERS = [["dmy", "hari/bulan (25/12/2026)"], ["mdy", "bulan/hari (12/25/2026)"]];
// chosen: urutan tanggal yang dipilih pemilik; selama kosong, server menebak dari kolom waktu yang dipakai
const imp = { file: null, columns: null, order: null, chosen: null, sheet: null, ready: 0, sending: null };
const MAX_IMPORT = 4 * 1024 * 1024;   // sama dengan batas server
const importZone = dropzone({
  id: "import-file", label: "File dari spreadsheet", accept: ".csv,.xlsx,text/csv",
  hint: "Excel (.xlsx) atau CSV, maksimal 4 MB. File tidak disimpan.",
  onFile: pickFile,
  onCancel: () => resetImport(),
});
const commitBar = progressBar("Impor");

function paintCommit(enabled) {
  $("import-commit").textContent = `Impor ${imp.ready} transaksi`;
  $("import-commit").disabled = !enabled || imp.ready === 0;
}

function resetImport() {
  imp.sending?.abort();
  Object.assign(imp, { file: null, columns: null, order: null, chosen: null, sheet: null, ready: 0, sending: null });
  importZone.idle();
  $("import-preview").hidden = true;
  $("import-columns").replaceChildren();
  $("import-result").replaceChildren();
  $("import-msg").textContent = "";
  $("commit-error").textContent = "";
  paintCommit(false);
}

/** Kirim file beserta pilihan pemilik; server tidak menyimpannya, jadi dikirim lagi setiap kali. */
const sendImport = (step, options, bar, signal) => upload(`/api/import/${step}`, imp.file,
  { signal, headers: { "X-Import-Options": JSON.stringify(options) }, onProgress: (text, ratio) => { if (!signal?.aborted) bar(text, ratio); } });

function choice(id, label, options, value, onChange) {
  const select = el("select", { id }, options.map(([v, text]) => el("option", { value: v, text })));
  select.value = value;
  select.addEventListener("change", () => onChange(select.value));
  return el("div", { class: "field" }, el("label", { for: id, text: label }), select);
}

function paintColumns({ headers, sheets, sheet }) {
  const options = [["", "— tidak ada —"], ...headers.map((h, i) => [String(i), h || `Kolom ${i + 1}`])];
  $("import-columns").replaceChildren(
    ...(sheets.length > 1 ? [choice("import-sheet", "Sheet", sheets.map((name, i) => [String(i), name]), String(sheet), (v) => {
      Object.assign(imp, { sheet: Number(v), columns: null, chosen: null });   // kolom sheet lain ditebak lagi
      for (const other of $("import-columns").querySelectorAll("select:not(#import-sheet)")) other.disabled = true;
      preview();
    })] : []),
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
    ? `Nilai ${rp(item.amount)} ${income ? "− potongan" : "+ admin"} ${rp(item.deduction)}` +
      (item.deduction_note ? ` (${item.deduction_note})` : "")
    : "";
  return el("tr", {},
    el("td", { class: "desc" }, item.description, extra && el("span", { class: "sub", text: extra })),
    el("td", { class: item.category ? "cat" : "cat muted", text: item.category || "Tanpa kategori" }),
    el("td", { class: "muted num", text: when(item.occurred_at) }),
    el("td", { class: "r amount" },
      el("span", { class: "label", text: income ? "Pemasukan" : "Pengeluaran" }),
      el("span", { class: income ? "num up" : "num", text: `${income ? "+" : "−"}${rp(item.total)}` })));
}

function table(heads, rows) {
  return el("table", { class: "table-blocks tx-table" },
    el("thead", {}, el("tr", {}, heads.map(([text, cls]) => el("th", { class: cls, text })))),
    el("tbody", {}, rows));
}

let painted = null;   // pratinjau yang sedang tampil, untuk digambar ulang saat angka disembunyikan
onPrivacy(() => { if ($("import-result").childElementCount) paintResult(painted); });

function paintResult(data) {
  painted = data;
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
        [el("span", { class: "k", text: `${k} (yang siap)` }), el("span", { class: "v num", text: rp(v) })])));
    parts.push(el("p", { class: "label", text: `Contoh ${data.sample.length} baris pertama yang siap` }),
      table([["Keterangan", ""], ["Kategori", ""], ["Waktu", ""], ["Total", "r"]], data.sample.map(sampleRow)));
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
  imp.sending?.abort();
  const mine = imp.sending = new AbortController();
  $("commit-error").textContent = "";
  $("import-msg").textContent = "";
  paintCommit(false);
  importZone.start(imp.file);
  const options = {};
  if (imp.sheet !== null) options.sheet = imp.sheet;
  if (imp.columns) options.columns = imp.columns;
  if (imp.chosen) options.date_order = imp.chosen;
  try {
    const data = await sendImport("preview", options, importZone.progress, mine.signal);
    if (mine !== imp.sending) return;
    const first = !imp.columns;
    imp.columns = data.columns;
    imp.order = data.date_order;
    imp.sheet = data.sheet;
    imp.ready = data.problem ? 0 : data.ready;
    if (first) paintColumns(data);
    $("date-order").value = data.date_order;
    paintResult(data);
    $("import-preview").hidden = false;
    importZone.done(data.problem ? "Pilih kolomnya di bawah." : "Sudah diperiksa. Belum ada yang disimpan.");
    paintCommit(true);
  } catch (e) {
    if (mine !== imp.sending) return;
    imp.ready = 0;
    paintCommit(false);
    $("import-result").replaceChildren();   // pratinjau lama tidak cocok lagi dengan pilihan sekarang
    importZone.fail(errorText(e));
  }
}

async function pickFile(file) {
  resetImport();
  if (file.size > MAX_IMPORT) return importZone.fail("File terlalu besar, maksimal 4 MB.");
  const mine = imp.sending = new AbortController();
  let bytes;
  try {
    bytes = await file.arrayBuffer();   // disalin: file yang diubah setelah dipilih tidak bisa dikirim lagi oleh browser
  } catch {
    if (mine === imp.sending) importZone.fail("File tidak bisa dibaca.");
    return;
  }
  if (mine !== imp.sending) return;
  imp.file = new File([bytes], file.name);
  preview();
}

async function commit(ev) {
  ev.preventDefault();
  if ($("import-commit").disabled) return;
  const locked = [importZone.input, ...$("import-columns").querySelectorAll("select")];
  $("commit-error").textContent = "";
  let done = null;
  await busy($("import-commit"), "Mengimpor…", async () => {
    for (const node of locked) node.disabled = true;
    try {
      done = await sendImport("commit", { sheet: imp.sheet, columns: imp.columns, date_order: imp.order }, commitBar.set);
    } catch (e) {
      $("commit-error").textContent = errorText(e);
    } finally {
      commitBar.stop();
      for (const node of locked) node.disabled = false;
    }
  });
  if (!done) return;
  resetImport();
  say($("import-msg"), `${done.added} transaksi ditambahkan. ${done.existing} sudah tercatat dan ` +
    `${done.bad_count} baris bermasalah dilewati.`);
}

async function downloadTemplate() {
  const err = $("template-error");
  err.textContent = "";
  await busy($("import-template"), "Mengunduh…", async () => {
    try {
      await download("/api/import/template", "template-impor-cashflow.xlsx");
    } catch (e) {
      err.textContent = `Gagal mengunduh template. ${errorText(e)}`;
    }
  });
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
addInfo();
form.addEventListener("submit", save);
for (const key of Object.keys(SECRETS)) form.elements[`clear_${key}`].addEventListener("change", () => view.saved && paintSecret(key));
$("test-telegram").addEventListener("click", testTelegram);
$("ai-add").addEventListener("click", () => editAi(null));
$("import-template").addEventListener("click", downloadTemplate);
$("import-zone").append(importZone.node);
$("commit-bar").append(commitBar.node);
catchFiles({ zone: () => importZone });
$("import-form").addEventListener("submit", commit);
$("password-form").addEventListener("submit", changePassword);

initSheets();
initCategories({ openDialog, confirmDialog });
initWidget({ confirmDialog });
live("bot", paintStatus);
live("sync", refreshStatus);
for (const type of ["sheets", "transactions", "sync"]) live(type, refreshSheets);
initShell();
loadSettings();
loadAi();
refreshStatus();
refreshSheets();
