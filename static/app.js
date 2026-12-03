/* NightPDF front end - no framework, no build step. */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
};
const svg = (paths) => `<svg viewBox="0 0 24 24">${paths}</svg>`;
const ICON = {
  moon: '<path d="M20 15.5A8.5 8.5 0 0 1 8.5 4a8.5 8.5 0 1 0 11.5 11.5z"/>',
  drop: '<path d="M12 3.5s6 6.4 6 10.5a6 6 0 0 1-12 0c0-4.1 6-10.5 6-10.5z"/><path d="M4 4l16 16"/>',
  word: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="M8.5 12l1.3 5 1.7-4 1.7 4 1.3-5"/>',
  office: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="9" cy="9.5" r="1.7"/><path d="M21 16l-5-5-9 9"/>',
  images: '<rect x="6" y="3" width="15" height="13" rx="2"/><path d="M3 8v11a2 2 0 0 0 2 2h11"/><path d="M21 13l-4-4-6 6"/>',
  merge: '<path d="M7 4v5a5 5 0 0 0 5 5h0a5 5 0 0 1 5 5v1"/><path d="M17 4v5a5 5 0 0 1-5 5"/><path d="M14 17l3 3 3-3"/>',
  split: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8 7.5L20 18M8 16.5L20 6"/>',
  compress: '<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/>',
  rotate: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  unlock: '<rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V8a4 4 0 0 1 7.7-1.5"/>',
  text: '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>', up: '<path d="M12 19V5M6 11l6-6 6 6"/>', down: '<path d="M12 5v14M18 13l-6 6-6-6"/>',
};
const TOOLS = [
  { id: "dark", name: "Dark Mode", icon: "moon", accept: "pdf", multi: true, preview: true, feature: true,
    desc: "Hue-preserving dark mode with VS Code-style code highlighting. Text stays selectable.", run: "Convert to dark" },
  { id: "watermark", name: "Remove Watermark", icon: "drop", accept: "pdf", multi: true, preview: true,
    desc: "Strip stamped text, layers and transparent overlays without touching body text.", run: "Remove watermark", afterTag: "Clean" },
  { id: "pdf2word", name: "PDF to Word", icon: "word", accept: "pdf", multi: true, desc: "Editable .docx that keeps the layout.", run: "Convert to Word" },
  { id: "office2pdf", name: "Office to PDF", icon: "office", accept: "office", multi: true, needs: "office",
    desc: "Word, PowerPoint and Excel to PDF.", run: "Convert to PDF" },
  { id: "pdf2img", name: "PDF to JPG / PNG", icon: "image", accept: "pdf", multi: true, desc: "Every page as a crisp image.", run: "Convert to images" },
  { id: "img2pdf", name: "Images to PDF", icon: "images", accept: "image", multi: true, order: true, desc: "Combine photos and scans into one PDF.", run: "Create PDF" },
  { id: "merge", name: "Merge PDFs", icon: "merge", accept: "pdf", multi: true, order: true, min: 2, desc: "Join several PDFs in the order you want.", run: "Merge" },
  { id: "split", name: "Split PDF", icon: "split", accept: "pdf", desc: "Extract page ranges or every page.", run: "Split" },
  { id: "compress", name: "Compress", icon: "compress", accept: "pdf", multi: true, desc: "Shrink scans and image-heavy files.", run: "Compress" },
  { id: "rotate", name: "Rotate", icon: "rotate", accept: "pdf", multi: true, desc: "Turn all or selected pages.", run: "Rotate" },
  { id: "protect", name: "Protect", icon: "lock", accept: "pdf", multi: true, desc: "Add an AES-256 password.", run: "Protect" },
  { id: "unlock", name: "Unlock", icon: "unlock", accept: "pdf", multi: true, desc: "Remove a password you know.", run: "Unlock" },
  { id: "pdf2text", name: "PDF to Text", icon: "text", accept: "pdf", multi: true, desc: "Plain text, page by page.", run: "Extract text" },
];
const ACCEPT = { pdf: ".pdf,application/pdf", image: "image/*,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.gif",
  office: ".doc,.docx,.odt,.rtf,.ppt,.pptx,.odp,.xls,.xlsx,.ods,.txt" };
const KIND_LABEL = { pdf: "PDF", image: "image", office: "Office document" };

let caps = { themes: [], office: false, ttl_min: 60, max_mb: 100 };
const S = { tool: null, files: [], active: 0, page: 0, opts: {}, wm: {}, job: null, pending: null, pvToken: 0 };

/* ------------------------------------------------------------ helpers */
const fmtSize = (b) => b < 1024 ? b + " B" : b < 1048576 ? (b / 1024).toFixed(0) + " KB" : (b / 1048576).toFixed(1) + " MB";
function toast(msg, err = false) {
  const t = h("div", { class: "toast" + (err ? " err" : "") }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3500);
}
async function api(path, body, method = "POST") {
  const r = await fetch(path, method === "GET" ? {} : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || data.detail || r.statusText);
  return data;
}
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

/* ------------------------------------------------------------ home */
function renderGrid() {
  const g = $("#toolGrid");
  g.innerHTML = "";
  for (const t of TOOLS) {
    const off = t.needs === "office" && !caps.office;
    const card = h("button", { class: "tool glass" + (t.feature ? " feature" : "") + (off ? " disabled" : ""),
      onclick: () => off ? toast("Office conversion needs LibreOffice installed on the server.") : (location.hash = "#/tool/" + t.id) },
      h("span", { class: "tile", html: svg(ICON[t.icon]) }),
      h("div", {}, h("b", {}, t.name), h("p", {}, t.desc)));
    if (off) card.append(h("span", { class: "badge" }, "Needs LibreOffice"));
    if (t.feature) {
      card.append(h("div", { class: "mini", html:
        `<div class="light">int sum(vector&lt;int&gt; v) {\n  int s = 0;\n  for (int x : v)\n    s += x; // add\n  return s;\n}</div>` +
        `<div class="dark"><span class="t">int</span> <span class="f">sum</span>(vector&lt;<span class="t">int</span>&gt; <span class="v">v</span>) {\n  <span class="t">int</span> <span class="v">s</span> = <span class="n">0</span>;\n  <span class="k">for</span> (<span class="t">int</span> <span class="v">x</span> : <span class="v">v</span>)\n    <span class="v">s</span> += <span class="v">x</span>; <span class="c">// add</span>\n  <span class="k">return</span> <span class="v">s</span>;\n}</div>` }));
    }
    g.append(card);
  }
}
function bindDrop(label, onFiles) {
  const input = $("input", label);
  input.addEventListener("change", () => { if (input.files.length) onFiles([...input.files]); input.value = ""; });
  ["dragenter", "dragover"].forEach((e) => label.addEventListener(e, (ev) => { ev.preventDefault(); label.classList.add("over"); }));
  ["dragleave", "drop"].forEach((e) => label.addEventListener(e, (ev) => { ev.preventDefault(); label.classList.remove("over"); }));
  label.addEventListener("drop", (ev) => { if (ev.dataTransfer.files.length) onFiles([...ev.dataTransfer.files]); });
}

/* ------------------------------------------------------------ routing */
function route() {
  const m = location.hash.match(/^#\/tool\/(\w+)/);
  if (m && TOOLS.find((t) => t.id === m[1])) openTool(m[1]);
  else { $("#workspace").hidden = true; $("#home").hidden = false; S.tool = null; }
}
window.addEventListener("hashchange", route);
document.querySelectorAll("[data-scroll]").forEach((a) => a.addEventListener("click", (e) => {
  e.preventDefault();
  if (location.hash.startsWith("#/tool")) location.hash = "#/";
  setTimeout(() => document.getElementById(a.dataset.scroll).scrollIntoView({ behavior: "smooth" }), 60);
}));

function defaultOpts(id) {
  const th = caps.themes[0] || { name: "", page_bg: "#181818", fg: "#D4D4D4" };
  return {
    dark: { theme: th.name, bg: th.page_bg, fg: th.fg, highlight: true, language: "auto", leave_photos: true, dim: 0,
            watermark: false, pages: "", raster: false },
    pdf2img: { format: "png", dpi: 150 }, img2pdf: { page: "fit" }, split: { ranges: "" }, compress: { level: "medium" },
    rotate: { angle: 90, pages: "" }, protect: { new_password: "", confirm: "" },
  }[id] || {};
}

function openTool(id) {
  const t = TOOLS.find((x) => x.id === id);
  if (S.tool !== id) {
    for (const f of S.files) fetch("/api/files/" + f.id, { method: "DELETE" }).catch(() => {});
    Object.assign(S, { tool: id, files: [], active: 0, page: 0, opts: defaultOpts(id), wm: {}, job: null });
  }
  $("#home").hidden = true; $("#workspace").hidden = false;
  window.scrollTo({ top: 0 });
  $("#wsIcon").innerHTML = svg(ICON[t.icon]);
  $("#wsName").textContent = t.name; $("#wsDesc").textContent = t.desc;
  $("#dropLabel").textContent = t.multi ? "Add files" : "Add a file";
  $("#dropHint").textContent = `${KIND_LABEL[t.accept]}${t.multi ? "s" : ""} · up to ${caps.max_mb} MB each`;
  $("input", $("#wsDrop")).accept = ACCEPT[t.accept];
  $("input", $("#wsDrop")).multiple = !!t.multi;
  $(".ws-body").classList.toggle("no-preview", !t.preview);
  $("#previewCol").hidden = !t.preview;
  $("#afterTag").textContent = t.afterTag || "Dark";
  resetRun();
  renderFiles(); renderOptions(); updateRun();
  if (S.pending) { const p = S.pending; S.pending = null; addFiles(p); }
  else if (t.preview) refreshPreview();
}

/* ------------------------------------------------------------ files */
function addFiles(list) {
  const t = TOOLS.find((x) => x.id === S.tool);
  if (!t.multi && (S.files.length || list.length > 1)) { S.files = []; list = list.slice(0, 1); }
  const fd = new FormData();
  for (const f of list) {
    if (f.size > caps.max_mb * 1048576) { toast(`${f.name} is larger than ${caps.max_mb} MB`, true); continue; }
    fd.append("upload", f, f.name);
  }
  if (!fd.has("upload")) return;
  showProgress(0, `Uploading ${list.length} file${list.length > 1 ? "s" : ""}...`);
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/upload");
  xhr.upload.onprogress = (e) => e.lengthComputable && showProgress(e.loaded / e.total, `Uploading... ${Math.round(100 * e.loaded / e.total)}%`);
  xhr.onload = () => {
    $("#progress").hidden = true;
    let data; try { data = JSON.parse(xhr.responseText); } catch { data = {}; }
    if (xhr.status !== 200) return toast(data.error || "Upload failed", true);
    for (const f of data) {
      if (f.kind !== t.accept) { toast(`${f.name} is not a ${KIND_LABEL[t.accept]}`, true); continue; }
      S.files.push({ ...f, password: "", unlocked: !f.encrypted });
    }
    if (S.active >= S.files.length) S.active = 0;
    renderFiles(); updateRun(); afterFilesChanged();
  };
  xhr.onerror = () => { $("#progress").hidden = true; toast("Upload failed - check your connection", true); };
  xhr.send(fd);
}
function afterFilesChanged() {
  const t = TOOLS.find((x) => x.id === S.tool);
  S.page = 0;
  if (S.tool === "watermark" || (S.tool === "dark" && S.opts.watermark)) scanWatermarks();
  if (t.preview) refreshPreview();
}
function renderFiles() {
  const ul = $("#fileList");
  ul.innerHTML = "";
  const t = TOOLS.find((x) => x.id === S.tool);
  S.files.forEach((f, i) => {
    const ext = f.kind === "pdf" ? "PDF" : f.name.split(".").pop().toUpperCase().slice(0, 4);
    const meta = [fmtSize(f.size), f.pages ? `${f.pages} page${f.pages > 1 ? "s" : ""}` : null, f.encrypted ? (f.unlocked ? "unlocked" : "locked") : null]
      .filter(Boolean).join(" · ");
    const acts = h("div", { class: "acts" });
    if (t.order) {
      acts.append(h("button", { title: "Move up", html: svg(ICON.up), onclick: (e) => { e.stopPropagation(); move(i, -1); } }));
      acts.append(h("button", { title: "Move down", html: svg(ICON.down), onclick: (e) => { e.stopPropagation(); move(i, 1); } }));
    }
    acts.append(h("button", { title: "Remove", html: svg(ICON.x), onclick: (e) => { e.stopPropagation(); removeFile(i); } }));
    const li = h("li", { class: "file" + (t.preview && i === S.active && S.files.length > 1 ? " active" : ""),
      onclick: () => { if (t.preview && S.active !== i) { S.active = i; S.page = 0; renderFiles(); afterFilesChanged(); } } },
      h("span", { class: "ext" + (f.kind === "image" ? " img" : f.kind === "office" ? " office" : "") }, ext),
      h("div", { class: "nm" }, h("b", { title: f.name }, f.name), h("span", {}, meta)), acts);
    if (f.encrypted && !f.unlocked) {
      const inp = h("input", { class: "input", type: "password", placeholder: "Password for this PDF", value: f.password,
        onclick: (e) => e.stopPropagation(), onkeydown: (e) => e.key === "Enter" && unlockFile(i, inp.value) });
      li.append(h("div", { class: "pw" }, inp, h("button", { class: "btn", onclick: (e) => { e.stopPropagation(); unlockFile(i, inp.value); } }, "Unlock")));
    }
    ul.append(li);
  });
}
async function unlockFile(i, pw) {
  const f = S.files[i];
  try {
    const r = await api("/api/password", { file_id: f.id, password: pw });
    Object.assign(f, { password: pw, unlocked: true, pages: r.pages });
    renderFiles(); updateRun(); if (i === S.active) afterFilesChanged();
  } catch (e) { toast(e.message, true); }
}
function move(i, d) {
  const j = i + d;
  if (j < 0 || j >= S.files.length) return;
  [S.files[i], S.files[j]] = [S.files[j], S.files[i]];
  renderFiles();
}
function removeFile(i) {
  const [f] = S.files.splice(i, 1);
  fetch("/api/files/" + f.id, { method: "DELETE" }).catch(() => {});
  if (S.active >= S.files.length) S.active = Math.max(0, S.files.length - 1);
  renderFiles(); updateRun(); afterFilesChanged();
}

/* ------------------------------------------------------------ options */
const sw = (on, ch) => { const i = h("input", { type: "checkbox" }); i.checked = on; i.addEventListener("change", () => ch(i.checked)); return h("label", { class: "switch" }, i, h("i")); };
const seg = (items, cur, ch) => {
  const box = h("div", { class: "seg" });
  for (const [v, label] of items) {
    const b = h("button", { class: String(v) === String(cur) ? "on" : "", type: "button" }, label);
    b.addEventListener("click", () => { box.querySelectorAll("button").forEach((x) => x.classList.remove("on")); b.classList.add("on"); ch(v); });
    box.append(b);
  }
  return box;
};
const row = (title, hint, control) => h("div", { class: "row" }, h("span", {}, title, hint ? h("small", {}, hint) : null), control);
const opt = (label, ...kids) => h("div", { class: "opt" }, h("label", {}, label), ...kids);
const set = (k, v, live = true) => { S.opts[k] = v; if (live) schedulePreview(); };

function swatchRow(values, key) {
  const box = h("div", { class: "swatches" });
  const paint = () => box.querySelectorAll(".sw").forEach((b) => b.classList.toggle("on", b.dataset.v === S.opts[key]));
  for (const v of values) box.append(h("button", { class: "sw", type: "button", title: v, "data-v": v, style: `background:${v}`,
    onclick: () => { set(key, v); paint(); } }));
  const custom = h("input", { type: "color", value: S.opts[key] });
  custom.addEventListener("input", () => { set(key, custom.value.toUpperCase()); paint(); });
  box.append(h("label", { class: "sw custom", title: "Custom colour" }, custom));
  setTimeout(paint);
  return box;
}

function renderOptions() {
  const o = $("#options");
  o.innerHTML = "";
  const id = S.tool;
  if (id === "dark") {
    const themes = h("div", { class: "themes" });
    for (const th of caps.themes) {
      const b = h("button", { class: "theme" + (th.name === S.opts.theme ? " on" : ""), type: "button",
        onclick: () => { Object.assign(S.opts, { theme: th.name, bg: th.page_bg, fg: th.fg }); renderOptions(); schedulePreview(); } },
        h("span", {}, th.name.replace(" (Devesh)", "")),
        h("div", { class: "dots", style: `background:${th.code_bg}` }, th.swatch.map((c) => h("i", { style: `background:${c}` }))));
      themes.append(b);
    }
    o.append(opt("Code theme", themes));
    o.append(opt("Page background", swatchRow(["#181818", "#1E1E1E", "#121212", "#000000", "#0D1117", "#21252B"], "bg")));
    o.append(opt("Text colour", swatchRow(["#D4D4D4", "#E6E6E6", "#BDBDBD", "#C9D1D9"], "fg")));
    const lang = h("select", { class: "input" }, [["auto", "Detect automatically"], ["c", "C"], ["cpp", "C++"], ["java", "Java"], ["python", "Python"],
      ["javascript", "JavaScript"], ["pseudocode", "Pseudocode"]].map(([v, l]) => h("option", { value: v, selected: v === S.opts.language }, l)));
    lang.addEventListener("change", () => set("language", lang.value));
    const wmBox = h("div", { id: "wmBox" });
    o.append(h("div", { class: "group" },
      row("Highlight code", "C, C++, Java, Python, JS, pseudocode", sw(S.opts.highlight, (v) => set("highlight", v))),
      row("Leave photos untouched", "Diagrams are still darkened", sw(S.opts.leave_photos, (v) => { set("leave_photos", v); renderOptions(); })),
      row("Remove watermark", "Stamped text and overlays", sw(S.opts.watermark, (v) => { set("watermark", v); if (v) scanWatermarks(); else wmBox.innerHTML = ""; })),
      row("Rasterise every page", "Fallback for broken files (bigger)", sw(S.opts.raster, (v) => set("raster", v)))));
    o.append(wmBox);
    if (S.opts.watermark) renderWm();
    if (S.opts.leave_photos) {
      const r = h("input", { type: "range", min: 0, max: 40, value: S.opts.dim });
      const lab = h("span", {}, S.opts.dim + "%");
      r.addEventListener("input", () => { lab.textContent = r.value + "%"; set("dim", +r.value); });
      o.append(opt("Dim photos", h("div", { class: "row" }, r, lab)));
    }
    o.append(opt("Code language", lang));
    o.append(pageRangeInput("pages", "All pages (e.g. 3-40)", false));
  } else if (id === "watermark") {
    o.append(h("div", { id: "wmBox" }));
    o.append(h("p", { class: "note" }, "Only remove watermarks from documents you own or have permission to edit. Copyright and licence notices are always kept."));
    renderWm();
  } else if (id === "pdf2img") {
    o.append(opt("Format", seg([["png", "PNG"], ["jpg", "JPG"]], S.opts.format, (v) => set("format", v, false))));
    o.append(opt("Quality", seg([[96, "Screen"], [150, "Standard"], [300, "Print"]], S.opts.dpi, (v) => set("dpi", v, false))));
  } else if (id === "img2pdf") {
    o.append(opt("Page size", seg([["fit", "Fit image"], ["a4", "A4 with margin"]], S.opts.page, (v) => set("page", v, false))));
    o.append(h("p", { class: "note" }, "Use the arrows to set the page order."));
  } else if (id === "merge") {
    o.append(h("p", { class: "note" }, "Files are merged top to bottom. Use the arrows to reorder."));
  } else if (id === "split") {
    o.append(pageRangeInput("ranges", "Every page separately, or e.g. 1-3, 4-10, 11-", false));
  } else if (id === "compress") {
    o.append(opt("Compression", seg([["low", "Light"], ["medium", "Balanced"], ["high", "Strong"]], S.opts.level, (v) => set("level", v, false))));
    o.append(h("p", { class: "note" }, "Mostly helps scans and image-heavy files. You never get a bigger file back."));
  } else if (id === "rotate") {
    o.append(opt("Angle", seg([[90, "90° right"], [180, "180°"], [270, "90° left"]], S.opts.angle, (v) => set("angle", v, false))));
    o.append(pageRangeInput("pages", "All pages, or e.g. 1, 4-6", false));
  } else if (id === "protect") {
    const a = h("input", { class: "input", type: "password", placeholder: "New password", autocomplete: "new-password" });
    const b = h("input", { class: "input", type: "password", placeholder: "Repeat password", autocomplete: "new-password" });
    a.addEventListener("input", () => { set("new_password", a.value, false); updateRun(); });
    b.addEventListener("input", () => { set("confirm", b.value, false); updateRun(); });
    o.append(opt("Password", h("div", { class: "options", style: "margin:0;gap:8px" }, a, b)));
  } else if (id === "unlock") {
    o.append(h("p", { class: "note" }, "Enter each file's password in the field that appears under it."));
  } else if (id === "pdf2word") {
    o.append(h("p", { class: "note" }, "Works best on text-based PDFs. Scanned pages come out as images."));
  }
}
function pageRangeInput(key, ph, live) {
  const i = h("input", { class: "input", placeholder: ph, value: S.opts[key] || "" });
  i.addEventListener("input", debounce(() => set(key, i.value.trim(), live), 500));
  return opt(key === "ranges" ? "Ranges" : "Pages", i);
}

/* ------------------------------------------------------------ watermark candidates */
async function scanWatermarks() {
  const f = S.files[S.active];
  if (!f || !f.unlocked) { renderWm(); return; }
  if (S.wm[f.id]) { renderWm(); return; }
  S.wm[f.id] = "loading"; renderWm();
  try {
    const list = await api("/api/watermark/scan", { file_id: f.id, password: f.password });
    S.wm[f.id] = list.map((c) => ({ ...c, on: c.auto }));
  } catch (e) { S.wm[f.id] = null; toast(e.message, true); }
  renderWm(); schedulePreview();
}
function renderWm() {
  const box = $("#wmBox");
  if (!box) return;
  box.innerHTML = "";
  const f = S.files[S.active];
  if (!f) return;
  const list = S.wm[f.id];
  if (list === "loading") return box.append(h("p", { class: "note" }, "Looking for watermarks..."));
  if (!list) return;
  if (!list.length) return box.append(h("p", { class: "note warn" }, "No removable watermark found in this file."));
  const checks = h("div", { class: "checks" });
  for (const c of list) {
    const cb = h("input", { type: "checkbox" });
    cb.checked = c.on;
    cb.addEventListener("change", () => { c.on = cb.checked; schedulePreview(); });
    const kind = { header: "repeated line", image: "image", layer: "layer", artifact: "marked", text: "stamp" }[c.kind];
    checks.append(h("label", { class: "check" }, cb, h("span", { class: "lbl", title: c.label }, c.label), h("em", {}, `${kind} · ${c.pages}p`)));
  }
  box.append(opt("Detected - tick what to remove", checks));
}
const wmIds = () => {
  const list = S.wm[S.files[S.active]?.id];
  return Array.isArray(list) ? list.filter((c) => c.on).map((c) => c.id) : "auto";
};

/* ------------------------------------------------------------ preview */
function payloadOptions() {
  if (S.tool === "dark") {
    const o = { ...S.opts };
    o.watermarks = o.watermark ? wmIds() : null;
    if (Array.isArray(o.watermarks) && !o.watermarks.length) o.watermarks = null;
    delete o.watermark;
    return o;
  }
  if (S.tool === "watermark") return { ids: wmIds() };
  const o = { ...S.opts }; delete o.confirm; return o;
}
const schedulePreview = debounce(() => refreshPreview(), 350);
async function refreshPreview() {
  const t = TOOLS.find((x) => x.id === S.tool);
  if (!t || !t.preview) return;
  const cmp = $("#compare");
  const f = S.files[S.active];
  if (!f || !f.unlocked) {
    cmp.classList.add("empty");
    $("#cmpEmpty").textContent = f ? "Unlock the PDF to preview it" : "Add a PDF to see a live before/after preview";
    $("#pgLabel").textContent = "-"; $("#previewNote").textContent = "";
    $("#prevPg").disabled = $("#nextPg").disabled = true;
    return;
  }
  const token = ++S.pvToken;
  cmp.classList.add("loading");
  try {
    const r = await api("/api/preview", { file_id: f.id, page: S.page, tool: S.tool, options: payloadOptions(), password: f.password });
    if (token !== S.pvToken) return;
    $("#imgBefore").src = "data:image/png;base64," + r.before;
    $("#imgAfter").src = "data:image/png;base64," + r.after;
    cmp.classList.remove("empty");
    S.page = r.page;
    $("#pgLabel").textContent = `Page ${r.page + 1} of ${r.pages}`;
    $("#prevPg").disabled = r.page <= 0; $("#nextPg").disabled = r.page >= r.pages - 1;
    const rep = r.report || {};
    const bits = [];
    if (rep.code_blocks) bits.push(`${rep.code_blocks} code block${rep.code_blocks > 1 ? "s" : ""} (${Object.keys(rep.languages || {}).join(", ")})`);
    if (rep.inline) bits.push(`${rep.inline} inline code`);
    $("#previewNote").textContent = bits.length ? "This page: " + bits.join(" · ") : "Drag the handle to compare";
  } catch (e) {
    if (token === S.pvToken) toast(e.message, true);
  } finally {
    if (token === S.pvToken) cmp.classList.remove("loading");
  }
}
$("#prevPg").addEventListener("click", () => { S.page = Math.max(0, S.page - 1); refreshPreview(); });
$("#nextPg").addEventListener("click", () => { S.page += 1; refreshPreview(); });
(function compareSlider() {
  const cmp = $("#compare");
  let drag = false;
  const setX = (clientX) => {
    const r = cmp.getBoundingClientRect();
    const p = Math.min(100, Math.max(0, (100 * (clientX - r.left)) / r.width));
    $("#cmpBefore").style.clipPath = `inset(0 ${100 - p}% 0 0)`;
    $("#cmpHandle").style.left = p + "%";
  };
  cmp.addEventListener("pointerdown", (e) => { drag = true; cmp.setPointerCapture(e.pointerId); setX(e.clientX); });
  cmp.addEventListener("pointermove", (e) => drag && setX(e.clientX));
  cmp.addEventListener("pointerup", () => (drag = false));
  cmp.addEventListener("keydown", (e) => {
    const cur = parseFloat($("#cmpHandle").style.left || "50");
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      const r = cmp.getBoundingClientRect();
      setX(r.left + (r.width * (cur + (e.key === "ArrowLeft" ? -5 : 5))) / 100);
    }
  });
  cmp.tabIndex = 0;
})();

/* ------------------------------------------------------------ run */
function updateRun() {
  const t = TOOLS.find((x) => x.id === S.tool);
  const btn = $("#runBtn");
  btn.textContent = t.run + (S.files.length > 1 && t.id !== "merge" && t.id !== "img2pdf" ? ` (${S.files.length} files)` : "");
  let ok = S.files.length >= (t.min || 1) && !S.job;
  if (t.id !== "unlock" && S.files.some((f) => !f.unlocked)) ok = false;
  if (t.id === "protect") ok = ok && S.opts.new_password && S.opts.new_password === S.opts.confirm;
  btn.disabled = !ok;
}
function showProgress(p, msg) {
  $("#progress").hidden = false;
  $("#progBar").style.width = Math.round(p * 100) + "%";
  $("#progMsg").textContent = msg;
}
function resetRun() {
  S.job = null;
  $("#progress").hidden = true; $("#result").hidden = true; $("#runBtn").hidden = false;
}
$("#runBtn").addEventListener("click", async () => {
  const t = TOOLS.find((x) => x.id === S.tool);
  const passwords = Object.fromEntries(S.files.map((f) => [f.id, f.password || ""]));
  try {
    S.job = "starting"; updateRun();
    showProgress(0.02, "Starting...");
    const { job_id } = await api("/api/jobs", { tool: t.id, file_ids: S.files.map((f) => f.id), options: payloadOptions(), passwords });
    S.job = job_id;
    poll(job_id);
  } catch (e) { S.job = null; $("#progress").hidden = true; updateRun(); toast(e.message, true); }
});
async function poll(jid) {
  try {
    const s = await api("/api/jobs/" + jid, null, "GET");
    if (S.job !== jid) return;
    if (s.status === "running") { showProgress(Math.max(0.03, s.progress), s.message || "Working..."); setTimeout(() => poll(jid), 600); return; }
    if (s.status === "error") throw new Error(s.error);
    $("#progress").hidden = true; $("#runBtn").hidden = true; $("#result").hidden = false;
    $("#resName").textContent = s.name;
    let meta = fmtSize(s.size);
    const reps = Object.values(s.report || {});
    if (S.tool === "compress" && reps.length) {
      const b = reps.reduce((a, r) => a + r.before, 0), a = reps.reduce((x, r) => x + r.after, 0);
      meta += b > a ? ` · ${Math.round(100 - (100 * a) / b)}% smaller` : " · already well compressed";
    }
    if (S.tool === "dark" && reps.length) {
      const cb = reps.reduce((a, r) => a + r.code_blocks, 0);
      meta += ` · ${reps.reduce((a, r) => a + r.pages, 0)} pages` + (cb ? ` · ${cb} code blocks highlighted` : "");
    }
    $("#resMeta").textContent = meta;
    $("#resDl").href = `/api/jobs/${jid}/download`;
    $("#resDl").setAttribute("download", s.name);
    toast("Done - your file is ready");
  } catch (e) {
    S.job = null; $("#progress").hidden = true; updateRun(); toast(e.message, true);
  }
}
$("#resAgain").addEventListener("click", () => { resetRun(); updateRun(); });
$("#backBtn").addEventListener("click", () => (location.hash = "#/"));

/* ------------------------------------------------------------ boot */
bindDrop($("#heroDrop"), (files) => { S.pending = files; if (S.tool === "dark") { const p = S.pending; S.pending = null; addFiles(p); } location.hash = "#/tool/dark"; });
bindDrop($("#wsDrop"), (files) => addFiles(files));
(async () => {
  try { caps = await api("/api/capabilities", null, "GET"); } catch { toast("Server not reachable", true); }
  $("#ttl").textContent = caps.ttl_min;
  renderGrid();
  route();
})();
