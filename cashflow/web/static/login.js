import { api, backFromLogin, startBusy } from "/static/shell.js";

const MESSAGES = {
  401: "Username atau password salah.",
  429: "Terlalu banyak percobaan gagal. Login dikunci sementara, coba lagi dalam 5 menit.",
};
const form = document.getElementById("login-form");
const error = document.getElementById("login-error");
const submit = document.getElementById("login-submit");

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const username = form.username.value.trim();
  const password = form.password.value;
  if (!username || !password) {
    error.textContent = "Isi username dan password.";
    return;
  }
  error.textContent = "";
  const done = startBusy(submit, "Masuk…");
  if (!done) return;
  try {
    await api("/api/login", { body: { username, password }, noRedirect: true });
    location.assign(backFromLogin());   // spinner stays until the page loads
  } catch (e) {
    done();
    error.textContent = MESSAGES[e.status] || `Login gagal: ${e.message}`;
    form.password.value = "";
    form.password.focus();
  }
});
