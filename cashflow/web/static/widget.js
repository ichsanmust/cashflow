// Setting: bagian Widget iPhone. Token hanya ada di halaman ini sampai dimuat ulang; server hanya menyimpan sidiknya.
import { say, when } from "/static/sheets.js";
import { api, busy, errorText, live, loadError } from "/static/shell.js";

const $ = (id) => document.getElementById(id);
let state = null, token = "", script = "", turn = 0;
let confirmDialog = null;   // milik settings.js

function paint(next) {
  state = next;
  if (!state.active) token = "";
  $("widget-sum").textContent = state.active ? `Aktif sejak ${when(state.created_at)}` : "Belum aktif";
  $("widget-create").textContent = state.active ? "Ganti token" : "Buat token";
  $("widget-create").classList.toggle("primary", !state.active);
  $("widget-create").disabled = false;
  $("widget-revoke").hidden = !state.active;
  $("widget-token-box").hidden = !token;
  $("widget-token").textContent = token;
}

async function refresh() {
  const mine = ++turn;
  try {
    const next = await api("/api/widget/token");
    if (mine !== turn) return;
    if (state && next.created_at !== state.created_at) token = "";   // diganti atau dicabut di tempat lain
    paint(next);
    $("widget-load").replaceChildren();
  } catch (e) {
    if (mine !== turn || state) return;
    $("widget-sum").textContent = "Gagal memuat";
    loadError($("widget-load"), e, refresh);
  }
}

async function make() {
  const data = await api("/api/widget/token", { method: "POST" });
  turn++;
  token = data.token;
  paint(data);
}

function create(ev) {
  say($("widget-msg"), "");
  if (state.active) {
    confirmDialog({ title: "Ganti token?", message: "Widget yang memakai token lama berhenti sampai token baru dimasukkan.",
      label: "Ganti", busyLabel: "Mengganti…", onConfirm: make });
    return;
  }
  busy(ev.currentTarget, "Membuat…", make).then(() => paint(state), (e) => say($("widget-msg"), `Gagal: ${errorText(e)}`, true));
}

function revoke() {
  say($("widget-msg"), "");
  confirmDialog({ title: "Cabut token?", message: "Widget di iPhone tidak bisa mengambil data lagi.", label: "Cabut",
    busyLabel: "Mencabut…", danger: true, onConfirm: async () => {
      const next = await api("/api/widget/token", { method: "DELETE" });
      turn++;
      paint(next);
    } });
}

async function copy(text, msg, fallback) {
  try {
    await navigator.clipboard.writeText(text);
    say(msg, "Tersalin.");
  } catch {
    say(msg, fallback(), true);
  }
}

/** Diambil lebih dulu: Safari menolak menyalin kalau masih harus menunggu server setelah tombol ditekan. */
async function loadScript() {
  if (script) return;
  try {
    const res = await fetch("/static/widget-scriptable.js");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    script = (await res.text()).replace("__ALAMAT__", location.origin);
    $("widget-copy-script").disabled = false;
    say($("widget-script-msg"), "");
  } catch {
    say($("widget-script-msg"), "Skrip gagal dimuat. Tutup lalu buka lagi bagian ini.", true);
  }
}

export function initWidget(tools) {
  confirmDialog = tools.confirmDialog;
  $("widget-create").addEventListener("click", create);
  $("widget-revoke").addEventListener("click", revoke);
  $("widget-copy-script").addEventListener("click", () => copy(script, $("widget-script-msg"),
    () => "Tidak bisa menyalin. Buka Cashflow lewat alamat https."));
  $("widget-copy-token").addEventListener("click", () => copy(token, $("widget-token-msg"), () => {
    getSelection().selectAllChildren($("widget-token"));
    return "Tidak bisa menyalin otomatis. Salin teks yang terpilih.";
  }));
  $("widget-box").addEventListener("toggle", () => { if ($("widget-box").open) loadScript(); });
  live("sync", refresh);
  refresh();
}
