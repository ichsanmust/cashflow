// Setting: bagian Kategori. Isian nama ada di luar tabel dan ubah nama di dialog, jadi kabar baru tidak menimpanya.
import { amountText } from "/static/money.js";
import { say } from "/static/sheets.js";
import { api, busy, el, errorText, live, loadError } from "/static/shell.js";

const $ = (id) => document.getElementById(id);
let items = null;   // daftar yang sedang tampil
let token = 0;      // bertambah setiap ada jawaban baru: jawaban GET yang lebih lama dibuang
let dialogs = null;   // { openDialog, confirmDialog } milik settings.js

/** Permintaan ke /api/categories; perubahan dijawab dengan daftar terbaru. */
async function change(path, opts) {
  const data = await api(path, opts);
  token++;
  paint(data.items);
}

export async function refreshCategories() {
  const mine = ++token;
  try {
    const data = await api("/api/categories");
    if (mine === token) paint(data.items);
  } catch (e) {
    if (mine !== token || items) return;   // daftar lama tetap tampil
    $("cat-sum").textContent = "gagal dimuat";
    loadError($("cat-list"), e, refreshCategories);
  }
}

/** Gagal mengubah: pesannya ditampilkan, lalu daftar diambil lagi karena bisa sudah berubah di tempat lain. */
function failed(e) {
  say($("cat-msg"), errorText(e), true);
  refreshCategories();
}

function toggle(c, btn) {
  say($("cat-msg"), "");
  busy(btn, "Menyimpan…", async () => {
    try {
      await change(`/api/categories/${c.id}`, { method: "PUT", body: { active: !c.active } });
    } catch (e) {
      failed(e);
    }
  });
}

function remove(c) {
  say($("cat-msg"), "");
  dialogs.confirmDialog({ title: `Hapus ${c.name}?`, message: "Kategori ini belum dipakai transaksi. Penghapusan tidak bisa dibatalkan.",
    label: "Hapus", busyLabel: "Menghapus…", danger: true, onConfirm: async () => {
      try {
        await change(`/api/categories/${c.id}`, { method: "DELETE" });
      } catch (e) {
        refreshCategories();
        throw e;   // pesannya tampil di dialog
      }
    } });
}

function rename(c) {
  say($("cat-msg"), "");
  const input = el("input", { id: "cat-rename", type: "text", autocomplete: "off", value: c.name });
  const err = el("p", { class: "error", role: "alert" });
  const cancel = el("button", { class: "btn", type: "button", text: "Batal", onclick: () => box.close() });
  const ok = el("button", { class: "btn primary", type: "submit", text: "Simpan" });
  const form = el("form", { novalidate: true },
    el("div", { class: "modal-body" },
      el("h4", { class: "modal-title", text: "Ubah nama kategori" }),
      el("div", { class: "field" }, el("label", { for: "cat-rename", text: "Nama" }), input),
      err),
    el("div", { class: "modal-actions" }, cancel, ok));
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    err.textContent = "";
    busy(ok, "Menyimpan…", async () => {
      cancel.disabled = true;
      try {
        await change(`/api/categories/${c.id}`, { method: "PUT", body: { name: input.value } });
        box.close();
      } catch (e) {
        err.textContent = errorText(e);
      } finally {
        cancel.disabled = false;
      }
    });
  });
  const box = dialogs.openDialog("tx-modal", "Ubah nama kategori", form);
  input.focus();
}

function row(c) {
  const btn = (text, onclick) => el("button", { class: "btn", type: "button", text, "aria-label": `${text} ${c.name}`, onclick });
  return el("tr", {},
    el("th", { scope: "row" }, el("span", { class: "cat-name", text: c.name }),
      !c.active && el("span", { class: "st-badge", text: "Nonaktif" })),
    el("td", { class: "r num cat-count", text: amountText(c.count) }),
    el("td", { class: "cat-btns" }, el("div", {},
      btn("Ubah nama", () => rename(c)),
      btn(c.active ? "Nonaktifkan" : "Aktifkan", (ev) => toggle(c, ev.currentTarget)),
      c.count === 0 && btn("Hapus", () => remove(c)))));
}

function paint(next) {
  if (items && JSON.stringify(next) === JSON.stringify(items) && $("cat-list").querySelector("table")) return;
  items = next;
  $("cat-sum").textContent = `${items.filter((c) => c.active).length} aktif`;
  $("cat-list").replaceChildren(el("table", { class: "cat-table" },
    el("thead", {}, el("tr", {}, el("th", { text: "Nama" }), el("th", { class: "r", text: "Transaksi" }),
      el("th", { "aria-label": "Aksi" }))),
    el("tbody", {}, items.map(row))));
}

function add(ev) {
  ev.preventDefault();
  const input = $("cat-name"), err = $("cat-add-error");
  err.textContent = "";
  say($("cat-msg"), "");
  if (!input.value.trim()) {
    err.textContent = "Isi nama kategorinya dulu.";
    return;
  }
  busy($("cat-add"), "Menambah…", async () => {
    const sent = input.value;
    try {
      await change("/api/categories", { body: { name: sent } });
      if (input.value === sent) input.value = "";
    } catch (e) {
      err.textContent = errorText(e);
    }
  });
}

export function initCategories(tools) {
  dialogs = tools;
  $("category-form").addEventListener("submit", add);
  for (const type of ["transactions", "sync"]) live(type, refreshCategories);
  refreshCategories();
}
