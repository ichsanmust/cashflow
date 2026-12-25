// Area file: pilih, seret, atau tempel (Ctrl/Cmd+V), dengan progress. File hanya ada di memori halaman.
import { el } from "/static/shell.js";

const ICONS = {
  upload: "M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3",
  file: "M14 3H7a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7zM14 3v4h4M9 13h6M9 17h4",
};
const THUMB = 96;

function icon(name) {
  const NS = "http://www.w3.org/2000/svg";
  const root = document.createElementNS(NS, "svg"), path = document.createElementNS(NS, "path");
  root.setAttribute("viewBox", "0 0 24 24");
  root.setAttribute("aria-hidden", "true");
  path.setAttribute("d", ICONS[name]);
  root.append(path);
  return root;
}

/** Batang progress. ratio null: lamanya tidak diketahui, jadi batangnya bergerak terus. */
export function progressBar(label) {
  const fill = el("i");
  const bar = el("div", { class: "prog-bar", role: "progressbar", "aria-label": label, "aria-valuemin": "0", "aria-valuemax": "100" }, fill);
  const text = el("span", { "aria-live": "polite" }), side = el("span", { class: "num", "aria-hidden": "true" });
  const node = el("div", { class: "prog", hidden: true }, el("div", { class: "prog-line" }, text, side), bar);
  let started = 0, timer = null, percent = null;
  const paintSide = () => {
    const s = Math.floor((Date.now() - started) / 1000);
    side.textContent = percent !== null ? `${percent}%` : s >= 2 ? `${s} dtk` : "";
  };
  return {
    node,
    set(message, ratio) {
      if (text.textContent !== message) {
        text.textContent = message;
        started = Date.now();
      }
      percent = ratio === null ? null : Math.round(Math.min(1, ratio) * 100);
      node.hidden = false;
      bar.classList.toggle("wait", percent === null);
      if (percent === null) bar.removeAttribute("aria-valuenow");
      else bar.setAttribute("aria-valuenow", String(percent));
      fill.style.width = percent === null ? "" : `${percent}%`;
      paintSide();
      timer ??= setInterval(paintSide, 1000);
    },
    stop() {
      clearInterval(timer);
      timer = null;
      node.hidden = true;
      text.textContent = "";
    },
  };
}

const size = (n) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1).replace(".", ",")} MB`);

/** Gambar kecil di canvas: tidak perlu alamat blob, yang ditolak aturan keamanan halaman. */
async function thumbnail(file) {
  const im = await createImageBitmap(file);
  const side = Math.min(im.width, im.height);
  const canvas = el("canvas", { width: String(THUMB), height: String(THUMB), "aria-hidden": "true" });
  canvas.getContext("2d").drawImage(im, (im.width - side) / 2, 0, side, side, 0, 0, THUMB, THUMB);
  im.close();
  return canvas;
}

/** onFile(file) dipanggil untuk setiap file baru; onCancel saat Batalkan ditekan. */
export function dropzone({ id, label, accept, hint, onFile, onCancel }) {
  const input = el("input", { id, type: "file", accept, class: "drop-input", "aria-describedby": `${id}-hint` });
  const thumb = el("div", { class: "drop-thumb" });
  const title = el("b", { class: "drop-title" }), sub = el("span", { class: "drop-sub", id: `${id}-hint` });
  const progress = progressBar(label);
  const cancel = onCancel && el("button", { class: "linkbtn drop-cancel", type: "button", text: "Batalkan", hidden: true, onclick: onCancel });
  const box = el("div", { class: "drop" }, input, thumb, el("div", { class: "drop-text" }, title, sub, progress.node), cancel);
  const err = el("p", { class: "error", role: "alert" });
  let turn = 0;

  const state = (name) => {
    box.dataset.state = name;
    if (cancel) cancel.hidden = name !== "busy";
    if (name !== "busy") progress.stop();
  };
  const zone = {
    node: el("div", { class: "field drop-field" }, el("label", { for: id, text: label }), box, err),
    input,
    idle() {
      turn++;
      state("idle");
      thumb.replaceChildren(icon("upload"));
      title.replaceChildren(el("span", { class: "with-mouse", text: "Seret file ke sini, tempel, atau klik untuk memilih" }),
        el("span", { class: "with-touch", text: "Ketuk untuk memilih foto atau file" }));
      sub.textContent = hint;
      err.textContent = "";
    },
    start(file) {
      const mine = ++turn;
      state("busy");
      err.textContent = "";
      title.textContent = file.name || "File yang ditempel";
      sub.textContent = size(file.size);
      thumb.replaceChildren(icon("file"));
      if (file.type.startsWith("image/")) {
        thumbnail(file).then((canvas) => { if (mine === turn) thumb.replaceChildren(canvas); }, () => {});
      }
    },
    progress: progress.set,
    done(text) {
      state("done");
      err.textContent = "";
      sub.textContent = text;
    },
    fail(text) {
      zone.idle();
      err.textContent = text;
    },
    take(files) {
      if (files.length > 1) err.textContent = "Satu file saja setiap kali.";   // pekerjaan yang sedang jalan tidak diganggu
      else onFile(files[0]);
    },
    ready: () => !input.disabled && input.isConnected &&
      (input.checkVisibility ? input.checkVisibility() : input.offsetParent !== null),
    over: (on) => box.classList.toggle("over", on),
  };
  input.addEventListener("click", () => { input.value = ""; });   // file yang sama bisa dipilih lagi
  input.addEventListener("change", () => { if (input.files.length) zone.take(input.files); });
  zone.idle();
  return zone;
}

/** File yang diseret atau ditempel di mana pun di halaman masuk ke zone(). Bila belum ada, open() membuatnya. */
export function catchFiles({ zone, open }) {
  const target = () => {
    const z = zone();
    if (z?.ready()) return z;
    return !z && open && !document.querySelector("dialog[open]") ? "open" : null;
  };
  let lit = null, timer;
  const light = (t) => {
    clearTimeout(timer);
    if (lit !== t) {
      lit?.over?.(false);
      t?.over?.(true);
      document.body.classList.toggle("dropping", t === "open");
      lit = t;
    }
    if (t) timer = setTimeout(() => light(null), 500);   // dragover berhenti begitu file keluar dari halaman
  };
  const give = (t, files) => (t === "open" ? open() : t).take(files);

  document.addEventListener("dragover", (ev) => {
    if (!ev.dataTransfer?.types.includes("Files")) return;
    ev.preventDefault();   // tanpa ini browser membuka filenya dan meninggalkan halaman
    const t = target();
    ev.dataTransfer.dropEffect = t ? "copy" : "none";
    light(t);
  });
  document.addEventListener("drop", (ev) => {
    if (!ev.dataTransfer?.types.includes("Files")) return;
    ev.preventDefault();
    light(null);
    const t = target();
    if (t && ev.dataTransfer.files.length) give(t, ev.dataTransfer.files);
  });
  document.addEventListener("paste", (ev) => {
    const files = ev.clipboardData?.files;
    if (!files?.length) return;
    const typing = ev.target instanceof Element && ev.target.matches("input:not([type=file]), textarea");
    if (typing && ev.clipboardData.types.includes("text/plain")) return;   // teks yang kebetulan membawa gambar
    const t = target();
    if (!t) return;
    ev.preventDefault();
    give(t, files);
  });
}
