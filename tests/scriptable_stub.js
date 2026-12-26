// Scriptable tiruan untuk test_widget_script.py: menjalankan skrip widget di node dan mencatat isi widgetnya.
const fs = require("fs");
const [, , file, inputText] = process.argv;
const input = JSON.parse(inputText);
const out = { widget: null, presented: false, requests: [], prompts: 0, files: input.files || {}, keychain: input.keychain || {} };

class Node_ {
  constructor(kind) { this.kind = kind; this.items = []; }
  add(n) { this.items.push(n); return n; }
  addStack() { return this.add(new Node_("stack")); }
  addText(text) { const n = this.add(new Node_("text")); n.text = text; return n; }
  addImage(image) { const n = this.add(new Node_("image")); n.image = image; return n; }
  addSpacer(size) { this.add({ kind: "spacer", size }); }
  layoutVertically() { this.vertical = true; }
  centerAlignContent() {}
  setPadding(...p) { this.padding = p; }
  async presentMedium() { out.presented = true; }
}
const RealDate = Date, now = input.now;
const globals = {
  Date: class extends RealDate { constructor(...a) { super(...(a.length ? a : [now])); } static now() { return now; } },
  ListWidget: class extends Node_ { constructor() { super("widget"); } },
  Color: class { constructor(hex) { this.hex = hex; } toJSON() { return this.hex; } },
  Size: class { constructor(w, h) { this.w = w; this.h = h; } },
  Font: { systemFont: (s) => ({ size: s }), semiboldSystemFont: (s) => ({ size: s, bold: true }) },
  SFSymbol: { named: (name) => ({ image: name }) },
  URLScheme: { forRunningScript: () => "scriptable:///run/Cashflow" },
  FileManager: { local: () => ({ documentsDirectory: () => "/d", joinPath: (a, b) => `${a}/${b}`,
    fileExists: (p) => p in out.files,
    readString: (p) => (p in out.files ? out.files[p] : null),   // Scriptable asli tidak melempar error
    writeString: (p, t) => { out.files[p] = t; } }) },
  Keychain: { contains: (k) => k in out.keychain, get: (k) => out.keychain[k], set: (k, v) => { out.keychain[k] = v; } },
  Request: class {
    constructor(url) { this.url = url; }
    async loadString() {
      out.requests.push({ url: this.url, headers: this.headers });
      if (input.status === 0) throw new Error("offline");
      const ok = !input.goodToken || this.headers.Authorization === `Bearer ${input.goodToken}`;
      this.response = { statusCode: ok ? input.status : 401 };
      return JSON.stringify(input.data);
    }
  },
  Alert: class {
    addSecureTextField() {} addAction() {} addCancelAction() {}
    async presentAlert() { out.prompts++; return input.typed?.length ? 0 : -1; }
    textFieldValue() { return input.typed.shift(); }
  },
  Script: { setWidget: (w) => { out.widget = w; }, complete: () => { out.completed = true; } },
  config: { runsInWidget: input.inWidget !== false },
  args: { queryParameters: input.query || {} },
};
const AsyncFunction = (async () => {}).constructor;
new AsyncFunction(...Object.keys(globals), fs.readFileSync(file, "utf8").replace("__ALAMAT__", "https://app.test"))(...Object.values(globals))
  .then(() => console.log(JSON.stringify(out)), (e) => { console.error(e); process.exit(1); });
