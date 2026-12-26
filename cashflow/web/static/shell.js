// Shared page shell: navigation, DOM helper, busy buttons, REST helper.
import { isHidden, onPrivacy, togglePrivacy } from "/static/privacy.js";

// alamat, nama, dan garis ikonnya di menu bawah
const TABS = [["/", "Resume", ["M5 20v-8", "M12 20V4", "M19 20v-5"]],
  ["/transactions", "Transaksi", ["M7 20V4", "M3.5 7.5L7 4l3.5 3.5", "M17 4v16", "M13.5 16.5L17 20l3.5-3.5"]],
  ["/settings", "Setting", ["M4 7h8", "M18 7h2", "M15 4.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z", "M4 17h2", "M12 17h8", "M9 14.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z"]]];
export const APP_NAME = "Cashflow";

// ---- DOM helper ---------------------------------------------------------------
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

// ---- busy buttons -----------------------------------------------------------------
/** Shows a spinner and `label` on `btn` and blocks clicks; returns done() that restores it.
 *  For a call that ends in a page change (login, logout), call done() only on failure. */
export function startBusy(btn, label) {
  if (!btn || btn.classList.contains("is-busy")) return null;
  const text = btn.textContent;
  const wasDisabled = btn.disabled;
  btn.classList.add("is-busy");
  btn.setAttribute("aria-busy", "true");
  btn.disabled = true;
  if (label) btn.textContent = label;
  return () => {
    if (!document.contains(btn)) return;
    btn.classList.remove("is-busy");
    btn.removeAttribute("aria-busy");
    btn.disabled = wasDisabled;
    if (label) btn.textContent = text;
  };
}

/** Runs fn while `btn` is busy (see startBusy). Use for every button that waits on the backend. */
export async function busy(btn, label, fn) {
  const done = startBusy(btn, label);
  if (!done) return undefined;
  try {
    return await fn();
  } finally {
    done();
  }
}

// ---- REST -------------------------------------------------------------------------
// Halaman yang ditinggalkan karena login habis, dan isian form yang belum disimpan. Hanya di tab ini.
const BACK = "cashflow-back", KEPT = "cashflow-form";
const store = {   // sessionStorage bisa ditolak browser; tanpanya form tetap jalan
  get(key) { try { return JSON.parse(sessionStorage.getItem(key)); } catch { return null; } },
  set(key, value) { try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* penuh atau dilarang */ } },
  drop(key) { try { sessionStorage.removeItem(key); } catch { /* sama */ } },
};
export const kept = { get: () => store.get(KEPT), set: (v) => store.set(KEPT, v), drop: () => store.drop(KEPT) };

function toLogin() {
  store.set(BACK, location.pathname + location.search);
  location.assign("/login");
}

/** Tujuan setelah login: halaman yang tadi ditinggalkan, hanya bila itu halaman app ini. */
export function backFromLogin() {
  const back = store.get(BACK);
  store.drop(BACK);
  if (kept.get()) return "/transactions";
  return typeof back === "string" && /^\/(transactions|settings)?(\?[\w=&-]*)?$/.test(back) ? back : "/";
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/** fetch wrapper: same-origin cookies, JSON in/out, 401 sends the browser to /login. */
export async function api(path, opts = {}) {
  const init = { signal: opts.signal, credentials: "same-origin", method: opts.method || (opts.body !== undefined ? "POST" : "GET"),
                 headers: { Accept: "application/json", ...(opts.headers || {}) } };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, init);
  return answer(res.status, await res.text(), opts.noRedirect);
}

/** Unduh file dari server sebagai `name`. Diambil lewat fetch supaya tombolnya bisa menunggu dan galatnya terbaca. */
export async function download(path, name) {
  const res = await fetch(path, { credentials: "same-origin" });
  if (!res.ok) answer(res.status, await res.text());
  const url = URL.createObjectURL(await res.blob());
  const link = el("a", { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function answer(status, text, noRedirect) {
  if (status === 401 && !noRedirect) {
    toLogin();
    throw new ApiError(401, "not authenticated");
  }
  let data = null;
  try {
    data = JSON.parse(text);
  } catch {
    data = null;
  }
  if (status < 200 || status > 299) throw new ApiError(status, data && typeof data.detail === "string" ? data.detail : `HTTP ${status}`);
  return data;
}

/** Kirim isi file apa adanya. onProgress(teks, 0..1 atau null): pengiriman dari browser, sisanya kabar dari server. */
export function upload(path, file, { headers = {}, signal, onProgress }) {
  const job = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
  let heard = false;
  const off = live("progress", (d) => {
    if (d.id !== job) return;
    heard = true;
    onProgress(d.text, d.total ? d.done / d.total : null);
  });
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();   // fetch tidak memberi tahu progress pengiriman
    xhr.open("POST", path);
    for (const [k, v] of Object.entries({ ...headers, "Content-Type": "application/octet-stream", "X-Progress-Id": job })) xhr.setRequestHeader(k, v);
    xhr.upload.addEventListener("progress", (ev) => { if (!heard && ev.lengthComputable) onProgress("Mengirim file", ev.loaded / ev.total); });
    xhr.upload.addEventListener("load", () => { if (!heard) onProgress("Memproses file", null); });
    xhr.addEventListener("load", () => {
      try {
        resolve(answer(xhr.status, xhr.responseText));
      } catch (e) {
        reject(e);
      }
    });
    for (const name of ["error", "abort"]) xhr.addEventListener(name, () => reject(new Error(name)));
    if (signal?.aborted) return reject(new Error("abort"));
    signal?.addEventListener("abort", () => xhr.abort());
    onProgress("Mengirim file", 0);
    xhr.send(file);
  }).finally(off);
}

// ---- kabar langsung (WebSocket) -----------------------------------------------------
const listeners = new Map();   // jenis kabar -> Set fungsi

/** Panggil fn(data) setiap ada kabar `type` dari server; mengembalikan fungsi untuk berhenti.
 *  "sync": tersambung (lagi) atau ada kabar yang terlewat, jadi datanya perlu diambil ulang. */
export function live(type, fn) {
  if (!listeners.has(type)) listeners.set(type, new Set());
  listeners.get(type).add(fn);
  return () => listeners.get(type).delete(fn);
}

const CLOSE_UNAUTHORIZED = 4401;
const SILENT_MS = 60000;   // server mengirim ping tiap 25 detik

function connectLive(badge) {
  let ws, delay = 1000, timer, heard = 0;
  const tell = (type, data) => { for (const fn of [...(listeners.get(type) || [])]) fn(data); };
  const paint = (on) => {
    badge.classList.toggle("on", on);
    badge.lastChild.textContent = on ? "Live" : "Menyambung…";
  };
  function open() {
    clearTimeout(timer);
    ws?.close();
    heard = Date.now();
    const mine = ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    ws.addEventListener("message", (ev) => {
      if (mine !== ws) return;
      heard = Date.now();
      const msg = JSON.parse(ev.data);
      if (msg.type === "ready") {
        delay = 1000;
        paint(true);
      }
      tell(msg.type === "ready" || msg.type === "resync" ? "sync" : msg.type, msg.data);
    });
    ws.addEventListener("close", (ev) => {
      if (mine !== ws) return;
      if (ev.code === CLOSE_UNAUTHORIZED) return toLogin();
      paint(false);
      timer = setTimeout(open, delay);
      delay = Math.min(delay * 2, 15000);
    });
  }
  const reopen = () => {
    paint(false);
    open();
  };
  // Sesudah layar terkunci atau pindah jaringan, sambungan bisa mati tanpa browser menyadarinya.
  const check = (limit) => { if (ws.readyState > WebSocket.OPEN || Date.now() - heard > limit) reopen(); };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(SILENT_MS / 2); });
  window.addEventListener("online", reopen);
  setInterval(() => { if (ws.readyState <= WebSocket.OPEN) check(SILENT_MS); }, 10000);
  open();
}

export const MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
  "Juli", "Agustus", "September", "Oktober", "November", "Desember"];

/** Teks galat untuk pemilik; fetch yang gagal total tidak punya pesan yang layak ditampilkan. */
export const errorText = (e) => (e instanceof ApiError ? e.message : "Tidak bisa terhubung ke server.");

/** Sekarang menurut WIB, "YYYY-MM-DDTHH:MM", apa pun zona waktu perangkatnya. */
export const wibNow = () => new Date(Date.now() + 7 * 3600e3).toISOString().slice(0, 16);

/** Lingkaran berputar dengan teks, selama tabel atau chart menunggu data. */
export const loading = (text = "Memuat…") => el("div", { class: "table-loading" },
  el("span", { class: "spinner", "aria-hidden": "true" }), el("span", { text }));

/** Isi `box` dengan pesan gagal muat dan tombol coba lagi. */
export function loadError(box, e, retry) {
  box.replaceChildren(el("div", { class: "load-error", role: "alert" },
    el("span", { text: `Gagal memuat. ${errorText(e)}` }),
    el("button", { class: "btn", type: "button", text: "Coba lagi", onclick: retry })));
}

// ---- nav ----------------------------------------------------------------------------
async function logout(ev) {
  if (!startBusy(ev && ev.currentTarget, "Keluar…")) return;
  try {
    await api("/api/logout", { body: {}, noRedirect: true });
  } finally {
    kept.drop();
    location.assign("/login");   // spinner stays until the login page loads
  }
}

// A click anywhere in a date field opens the calendar, not only the small icon. Typing still works.
document.addEventListener("click", (ev) => {
  const f = ev.target;
  if (!(f instanceof HTMLInputElement) || !/^(date|datetime-local)$/.test(f.type) || f.disabled || f.readOnly) return;
  try { f.showPicker(); } catch { /* old browser: the icon still opens it */ }
});

/** Ikon garis 24x24 dari daftar [class, d]. */
function lineIcon(paths) {
  const NS = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(NS, "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  for (const [cls, d] of paths) {
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", d);
    path.setAttribute("class", cls);
    icon.append(path);
  }
  return icon;
}

/** Tombol mata: garis coretnya muncul (lewat CSS) selama angka disembunyikan. */
function privacyButton() {
  const icon = lineIcon([["", "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"],
    ["", "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"], ["slash", "M4 4l16 16"]]);
  const btn = el("button", { class: "linkbtn eye", type: "button", "aria-label": "Sembunyikan angka", onclick: togglePrivacy }, icon);
  const paint = () => {
    btn.setAttribute("aria-pressed", String(isHidden()));
    btn.title = isHidden() ? "Tampilkan angka" : "Sembunyikan angka";
  };
  onPrivacy(paint);
  paint();
  return btn;
}

/** Renders the nav into <header id="nav">, plus the bottom menu on phones. */
export function initShell() {
  const host = document.getElementById("nav");
  const here = location.pathname.replace(/\/+$/, "") || "/";
  document.body.classList.add("page-" + (here === "/" ? "summary" : here.slice(1)));
  const tabs = (cls, label, icons) => el("nav", { class: cls, "aria-label": label },
    TABS.map(([href, name, paths]) => el("a", { class: `tab${href === here ? " on" : ""}`, href, "aria-current": href === here && "page" },
      icons && lineIcon(paths.map((d) => ["", d])), name)));
  const badge = el("span", { class: "live", title: "Data diperbarui otomatis" }, el("i"), el("span", { text: "Menyambung…" }));
  host.replaceWith(el("header", { class: "nav", id: "nav" },
    el("span", { class: "brand", text: APP_NAME }),
    tabs("tabs", "Menu utama"),
    el("div", { class: "nav-right" }, badge, privacyButton(),
      el("button", { class: "linkbtn", type: "button", text: "Logout", onclick: logout }))));
  document.body.append(tabs("bottom-nav", "Menu bawah", true));
  connectLive(badge);
}
