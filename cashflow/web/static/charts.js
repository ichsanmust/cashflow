// Chart batang (Masuk dan Keluar per bulan) atau garis (ditambah Sisa, per tahun), dengan nilai yang muncul saat disentuh.
import { rp, rpShort } from "/static/privacy.js";
import { el } from "/static/shell.js";

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

/** Batang dengan ujung atas membulat dan dasar rata. */
function barPath(x, base, w, h) {
  const r = Math.min(4, w / 2, h);
  return `M${x},${base}v${r - h}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}v${h - r}z`;
}

/** Garis sumbu dari bawah ke atas, berjarak bulat (1, 2, 2.5, 5) dan selalu memuat nol. Sisa bisa minus. */
function ticks(values, parts = 4) {
  const low = Math.min(0, ...values), high = Math.max(0, ...values);
  const raw = Math.max(4, high - low) / parts;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = pow * [1, 2, 2.5, 5, 10].find((m) => m * pow >= raw);
  const first = Math.floor(low / step);
  const last = low < 0 ? Math.ceil(high / step) : parts;
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step);
}

/** Batas dan garis sumbu. `room`: ruang kosong di luar nilai terjauh, 0.3 berarti nilai 10 bersumbu sampai 13. */
function axis(values, room) {
  const wide = values.map((v) => v * (1 + room));
  const marks = ticks(wide, room ? 6 : 4);
  const min = Math.min(0, ...wide), max = Math.max(0, ...wide);
  if (!room || min === max) return { marks, min: marks[0], max: marks[marks.length - 1] };
  return { marks: marks.filter((v) => v >= min && v <= max), min, max };
}

export function hideTips() {
  for (const tip of document.querySelectorAll(".chart-tip")) tip.hidden = true;
  for (const hit of document.querySelectorAll(".bar-hit.on")) hit.classList.remove("on");
}

function showTip(host, p, hit, center, type) {
  hideTips();
  hit.classList.add("on");
  const tip = host.parentElement.querySelector(".chart-tip");
  const row = (cls, label, value) => el("div", { class: "tip-row" },
    el("span", { class: `tip-key ${cls}` }), el("span", { class: "tip-main num", text: rp(value) }),
    el("span", { class: "tip-time", text: label }));
  tip.replaceChildren(el("div", { class: "tip-head" }, el("span", { class: "tip-who", text: p.title })),
    row("in", "Masuk", p.in), row("out", "Keluar", p.out), row(type === "line" ? "net" : "", "Sisa", p.net));
  tip.hidden = false;
  const width = host.clientWidth;
  // di samping titik yang dipilih supaya tidak tertutup
  const left = center < width / 2 ? center + 20 : center - 20 - tip.offsetWidth;
  tip.style.left = `${Math.max(4, Math.min(width - tip.offsetWidth - 4, left))}px`;
  tip.style.top = "8px";
}

function bars(root, points, x, y, base, band) {
  const bar = Math.max(3, Math.min(24, (band - 8) / 2));
  points.forEach((p, i) => {
    for (const [cls, left] of [["in", x(i) - bar - 1], ["out", x(i) + 1]]) {
      if (p[cls] > 0) root.append(svg("path", { d: barPath(left, base, bar, Math.max(2, base - y(p[cls]))), class: `col ${cls}` }));
    }
  });
}

/** Garis melengkung lewat semua titik. Lengkungnya tidak pernah melebihi nilai kedua titik di ujungnya. */
function curve(xs, ys) {
  const last = xs.length - 1;
  const slope = ys.slice(1).map((v, i) => (v - ys[i]) / (xs[i + 1] - xs[i]));
  // mendatar di puncak dan lembah; selain itu rata-rata harmonik kemiringan kiri dan kanannya
  const lean = ys.map((_, i) => {
    if (i === 0 || i === last) return slope[i ? last - 1 : 0] ?? 0;
    const [a, b] = [slope[i - 1], slope[i]];
    return a * b > 0 ? (2 * a * b) / (a + b) : 0;
  });
  let d = `M${xs[0]},${ys[0]}`;
  for (let i = 0; i < last; i++) {
    const third = (xs[i + 1] - xs[i]) / 3;
    d += `C${xs[i] + third},${ys[i] + lean[i] * third} ${xs[i + 1] - third},${ys[i + 1] - lean[i + 1] * third} ${xs[i + 1]},${ys[i + 1]}`;
  }
  return d;
}

function lines(root, points, x, y, shown) {
  for (const cls of shown) {
    root.append(svg("path", { class: `line ${cls}`, d: curve(points.map((_, i) => x(i)), points.map((p) => y(p[cls]))) }));
    for (const [i, p] of points.entries()) {
      // bentuk titiknya beda, supaya garisnya terbaca tanpa mengandalkan warna
      const cx = x(i), cy = y(p[cls]);
      root.append(cls === "in" ? svg("circle", { class: `dot ${cls}`, cx, cy, r: 4 })
        : cls === "out" ? svg("rect", { class: `dot ${cls}`, x: cx - 3.5, y: cy - 3.5, width: 7, height: 7 })
          : svg("path", { class: `dot ${cls}`, d: `M${cx},${cy - 5}l5,5l-5,5l-5,-5z` }));
    }
  }
}

/** Gambar `points` ({title, short, in, out, net}) di `host`. `shown`: garis yang tampil, hanya untuk type "line". */
export function drawChart(host, { type, label, points, shown = ["in", "out"] }) {
  hideTips();
  const width = host.clientWidth;
  if (!width) return;   // kartunya sedang tersembunyi
  const height = width < 500 ? 220 : 260;
  const left = 52, right = 8, top = 12, bottom = 24;
  const base = height - bottom;
  const scale = shown.length ? shown : ["in", "out"];   // semua garis dimatikan: sumbunya tetap
  const { marks, min, max } = axis(points.flatMap((p) => scale.map((cls) => p[cls])), type === "line" ? 0.3 : 0);
  const band = (width - left - right) / points.length;
  const x = (i) => left + band * (i + 0.5);
  const y = (v) => base - ((v - min) / (max - min)) * (base - top);
  const root = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": label });
  for (const v of marks) {
    const text = svg("text", { x: left - 6, y: y(v) + 4, class: "axis", "text-anchor": "end" });
    text.textContent = rpShort(v).replace(",0 ", " ");
    root.append(svg("line", { x1: left, x2: width - right, y1: y(v), y2: y(v), class: v === 0 && min < 0 ? "grid zero" : "grid" }), text);
  }
  const step = Math.ceil(32 / band);   // nama dilewati bila terlalu rapat; yang terakhir selalu ada
  points.forEach((p, i) => {
    const hit = svg("rect", { x: left + band * i, y: top, width: band, height: base - top, class: "bar-hit", tabindex: "0", role: "img",
      "aria-label": `${p.title}: masuk ${rp(p.in)}, keluar ${rp(p.out)}, sisa ${rp(p.net)}` });
    for (const ev of ["pointerenter", "pointerdown", "focus"]) hit.addEventListener(ev, () => showTip(host, p, hit, x(i), type));
    // di layar sentuh "leave" menyusul begitu jari diangkat, jadi nilainya dibiarkan tampil
    hit.addEventListener("pointerleave", (ev) => { if (ev.pointerType === "mouse") hideTips(); });
    hit.addEventListener("blur", hideTips);
    root.append(hit);
    if (type === "line" && (points.length - 1 - i) % step) return;
    const name = svg("text", { x: x(i), y: height - 7, class: "axis", "text-anchor": "middle" });
    name.textContent = p.short;
    root.append(name);
  });
  if (type === "bar") bars(root, points, x, y, base, band);
  else lines(root, points, x, y, shown);
  host.replaceChildren(root);
}

document.addEventListener("pointerdown", (ev) => { if (!ev.target.closest(".bar-hit")) hideTips(); });
