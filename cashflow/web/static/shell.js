// Shared page shell: navigation, DOM helper, busy buttons, REST helper.
const TABS = [["/", "Resume"], ["/transactions", "Transaksi"], ["/settings", "Setting"]];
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
  if (opts.file) {   // isi file apa adanya
    init.method = "POST";
    init.headers["Content-Type"] = "application/octet-stream";
    init.body = opts.file;
  }
  const res = await fetch(path, init);
  if (res.status === 401 && !opts.noRedirect) {
    location.assign("/login");
    throw new ApiError(401, "not authenticated");
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = data && typeof data.detail === "string" ? data.detail : `HTTP ${res.status}`;
    throw new ApiError(res.status, detail);
  }
  return data;
}

export const MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
  "Juli", "Agustus", "September", "Oktober", "November", "Desember"];

/** Teks galat untuk pemilik; fetch yang gagal total tidak punya pesan yang layak ditampilkan. */
export const errorText = (e) => (e instanceof ApiError ? e.message : "Tidak bisa terhubung ke server.");

/** Sekarang menurut WIB, "YYYY-MM-DDTHH:MM", apa pun zona waktu perangkatnya. */
export const wibNow = () => new Date(Date.now() + 7 * 3600e3).toISOString().slice(0, 16);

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
    location.assign("/login");   // spinner stays until the login page loads
  }
}

// A click anywhere in a date field opens the calendar, not only the small icon. Typing still works.
document.addEventListener("click", (ev) => {
  const f = ev.target;
  if (!(f instanceof HTMLInputElement) || !/^(date|datetime-local)$/.test(f.type) || f.disabled || f.readOnly) return;
  try { f.showPicker(); } catch { /* old browser: the icon still opens it */ }
});

/** Renders the nav into <header id="nav">, plus the bottom menu on phones. */
export function initShell() {
  const host = document.getElementById("nav");
  const here = location.pathname.replace(/\/+$/, "") || "/";
  document.body.classList.add("page-" + (here === "/" ? "summary" : here.slice(1)));
  const tabs = (cls, label) => el("nav", { class: cls, "aria-label": label },
    TABS.map(([href, label]) => el("a", { class: `tab${href === here ? " on" : ""}`, href, text: label })));
  host.replaceWith(el("header", { class: "nav", id: "nav" },
    el("span", { class: "brand", text: APP_NAME }),
    tabs("tabs", "Menu utama"),
    el("div", { class: "nav-right" },
      el("button", { class: "linkbtn", type: "button", text: "Logout", onclick: logout }))));
  document.body.append(tabs("bottom-nav", "Menu bawah"));
}
