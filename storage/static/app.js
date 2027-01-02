/* Media storage page: folders, uploads that continue after a break, previews. */
"use strict";
const $ = id => document.getElementById(id);
const CHUNK = 8 * 1024 * 1024, BIG_CHUNK = 32 * 1024 * 1024, AT_ONCE = 3, RETRIES = 8;
const IMG = /\.(jpe?g|png|gif|webp|avif|bmp|heic|heif)$/i, VID = /\.(mp4|m4v|mov|webm|mkv|3gp)$/i,
  AUD = /\.(mp3|m4a|aac|wav|ogg|flac)$/i, TXT = /\.(txt|csv|tsv|md|json|log|xml|srt|html?|css|js|py|ya?ml|ini)$/i;
const FOLDER = '<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M4 8h9l3 3h12v14H4z" fill="#f0a830"/></svg>';

let here = "", data = { folders: [], files: [] }, files = [], picking = false, inTrash = false, loads = 0;
const picked = new Set();

// ------------------------------------------------------------ helpers
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const size = n => { const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; while (n >= 1000 && i < 4) { n /= 1000; i++; } return (i && n < 100 ? n.toFixed(1) : Math.round(n)) + " " + u[i]; };
const join = (...p) => p.filter(Boolean).join("/");
const url = (kind, path) => kind + "/" + path.split("/").map(encodeURIComponent).join("/");
const wait = ms => new Promise(r => setTimeout(r, ms));
const count = (n, one) => n + " " + one + (n === 1 ? "" : "s");

async function api(path, body, method) {
  const r = await fetch("api/" + path, body === undefined && !method ? {} :
    { method: method || "POST", headers: { "X-Store": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (r.status === 401) showLogin();
  if (!r.ok) throw Object.assign(new Error(d.error || "The server did not answer"), { status: r.status, data: d });
  return d;
}

// ------------------------------------------------------------ login
function showLogin() { $("app").hidden = true; $("login").hidden = false; if ($("viewer").open) $("viewer").close(); $("pw").focus(); }
$("login").onsubmit = async e => {
  e.preventDefault(); $("login-msg").textContent = "";
  try { await api("login", { password: $("pw").value }); $("pw").value = ""; start(); }
  catch (x) { $("login-msg").textContent = x.message; }
};
$("logout").onclick = async () => { await api("logout", {}).catch(() => {}); showLogin(); };
function start() { $("login").hidden = true; $("app").hidden = false; route(); }

// ------------------------------------------------------------ folder view
// The address keeps the folder (#a/b), so Back and Reload work.
function route() { here = decodeURIComponent(location.hash.slice(1)).replace(/^\/+|\/+$/g, ""); inTrash = false; setPicking(false); load(); }
window.onhashchange = route;
const go = path => { const h = "#" + path.split("/").map(encodeURIComponent).join("/"); if (location.hash === h || (!path && !location.hash)) route(); else location.hash = h; };

function crumbs() {
  const c = $("crumbs"); c.replaceChildren();
  const add = (name, path, last) => { const b = el("button", "", name); b.onclick = () => go(path); if (last) b.setAttribute("aria-current", "page"); c.append(b); };
  const p = here ? here.split("/") : [];
  add("All files", "", !p.length && !inTrash);
  if (inTrash) { c.append("›"); const b = el("button", "", "Trash"); b.setAttribute("aria-current", "page"); c.append(b); return; }
  p.forEach((n, i) => { c.append("›"); add(n, p.slice(0, i + 1).join("/"), i === p.length - 1); });
}
const showFree = n => { $("free").textContent = size(n) + " free"; };

async function load() {
  if (inTrash) return;
  const mine = ++loads; crumbs();
  try {
    const d = await api("list?path=" + encodeURIComponent(here));
    if (mine !== loads) return;
    data = d; showFree(d.free); draw();
  } catch (x) {
    if (mine !== loads || x.status === 401) return;
    if (x.status === 404 && here) return go("");
    $("note").textContent = x.message;
  }
}

function draw() {
  const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true });
  const how = { name: byName, new: (a, b) => b.at - a.at || byName(a, b), old: (a, b) => a.at - b.at || byName(a, b), size: (a, b) => b.size - a.size || byName(a, b) }[$("sort").value];
  files = [...data.files].sort(how);
  const folders = [...data.folders].sort(byName);
  $("note").textContent = folders.length || files.length ? "" : "This folder is empty. Drop photos, videos or whole folders here, or use the upload buttons.";
  $("grid").replaceChildren(...folders.map(f => tile(f, true)), ...files.map(f => tile(f)));
}

function tile(f, folder) {
  const path = join(here, f.name), t = el("button", "tile" + (folder ? " folder" : "")), pic = el("span", "pic"), cap = el("span", "cap");
  t.title = f.name;
  if (folder) pic.innerHTML = FOLDER;
  else if (f.thumb) { const i = el("img"); i.loading = "lazy"; i.alt = ""; i.src = url("thumb", f.ref) + "?v=" + f.at + "-" + f.size; pic.append(i); }
  else pic.textContent = (f.name.match(/\.([^.]{1,5})$/) || [, "file"])[1].toUpperCase();
  if (VID.test(f.name)) t.append(el("span", "play", "▶"));
  cap.append(el("span", "nm", f.name), el("span", "sz", folder ? "Folder" : size(f.size)));
  t.append(pic, cap);
  if (picking) t.setAttribute("aria-pressed", picked.has(f.ref));
  t.onclick = () => {
    if (!picking) return folder ? go(path) : view(files.indexOf(f));
    picked.has(f.ref) ? picked.delete(f.ref) : picked.add(f.ref);
    t.setAttribute("aria-pressed", picked.has(f.ref)); pickedText();
  };
  return t;
}
$("sort").onchange = () => { if (!inTrash) draw(); };
$("new-folder").onclick = async () => {
  const name = (prompt("Name of the new folder") || "").trim().replaceAll("/", "-");
  if (!name) return;
  try { await api("mkdir", { path: join(here, name) }); load(); } catch (x) { alert(x.message); }
};

// ------------------------------------------------------------ select and trash
function setPicking(on) { picking = on; picked.clear(); $("picked").hidden = !on; pickedText(); }
function pickedText() { $("picked-n").textContent = picked.size ? count(picked.size, "item") + " selected" : "Tap what you want to select"; $("pick-delete").disabled = !picked.size; }
$("select").onclick = () => { if (inTrash) return go(here); setPicking(!picking); draw(); };
$("pick-done").onclick = () => { setPicking(false); draw(); };
$("pick-all").onclick = () => { for (const f of [...data.folders, ...data.files]) picked.add(f.ref); pickedText(); draw(); };
$("pick-delete").onclick = async () => {
  try { await api("delete", { refs: [...picked] }); } catch (x) { alert(x.message); }
  setPicking(false); load();
};
$("trash").onclick = async () => {
  setPicking(false); inTrash = true; loads++; crumbs();
  let d; try { d = await api("trash"); } catch (x) { return; }
  showFree(d.free);
  $("note").textContent = d.items.length ? "Files in the trash still take up space until you delete them forever. " + (d.note || "") : "The trash is empty.";
  const rows = d.items.map(i => {
    const r = el("div", "row"), b = el("button", "", "Put back");
    r.append(el("span", "", i.path + (i.folder ? " (folder)" : "")), el("small", "", i.folder && !i.size ? "" : size(i.size)), b);
    b.onclick = async () => { try { await api("restore", { id: i.id }); } catch (x) { alert(x.message); } $("trash").click(); };
    return r;
  });
  if (d.items.length) {
    const total = d.items.reduce((n, i) => n + i.size, 0), b = el("button", "danger", "Delete all forever"), r = el("div", "row");
    b.onclick = async () => {
      if (!confirm(`Delete ${count(d.items.length, "item")} (${size(total)}) forever? This can't be undone.`)) return;
      try { await api("empty-trash", { ids: d.items.map(i => i.id) }); } catch (x) { alert(x.message); }
      $("trash").click();
    };
    r.append(el("span", "", count(d.items.length, "item") + ", " + size(total)), b); rows.unshift(r);
  }
  $("grid").replaceChildren(...rows);
};

// ------------------------------------------------------------ choosing what to upload
$("up-files").onclick = () => $("in-files").click();
$("up-folder").onclick = () => $("in-folder").click();
for (const id of ["in-files", "in-folder"]) $(id).onchange = e => {
  add([...e.target.files].map(f => ({ file: f, path: join(target(), f.webkitRelativePath || f.name) })));
  e.target.value = "";
};
const target = () => inTrash ? "" : here;

let depth = 0;
const hasFiles = e => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
addEventListener("dragenter", e => { if (hasFiles(e) && !$("app").hidden) { e.preventDefault(); depth++; $("drop").hidden = false; } });
addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
addEventListener("dragleave", () => { if (depth && !--depth) $("drop").hidden = true; });
addEventListener("drop", async e => {
  if (!hasFiles(e)) return;
  e.preventDefault(); depth = 0; $("drop").hidden = true;
  if ($("app").hidden) return;
  const base = target(), out = [];
  // Entries must be taken now: the browser empties the list as soon as this function waits
  const tops = [...e.dataTransfer.items].filter(i => i.kind === "file").map(i => i.webkitGetAsEntry?.() || i.getAsFile()).filter(Boolean);
  const walk = async (n, dir) => {
    if (n instanceof File) return void out.push({ file: n, path: join(dir, n.name) });
    if (n.isFile) return void out.push({ file: await new Promise((y, x) => n.file(y, x)), path: join(dir, n.name) });
    const reader = n.createReader();
    for (;;) {                                     // gives at most 100 entries at a time
      const some = await new Promise((y, x) => reader.readEntries(y, x));
      if (!some.length) return;
      for (const s of some) await walk(s, join(dir, n.name));
    }
  };
  try { for (const t of tops) await walk(t, base); }
  catch { alert("Some dropped files could not be read. The others are uploading."); }
  add(out);
});

// ------------------------------------------------------------ upload queue
const Q = { total: 0, sent: 0, files: 0, done: 0, skipped: 0, failed: [], now: new Map(), paused: false, t: 0, speed: 0, mark: 0 };
let waiting = [], running = 0, awake = null;

function add(list) {
  list = list.filter(i => !/^(\.DS_Store|Thumbs\.db|desktop\.ini|\._.*)$/.test(i.file.name));
  if (!list.length) return;
  if (!running && !waiting.length && !Q.failed.length) Object.assign(Q, { total: 0, sent: 0, files: 0, done: 0, skipped: 0, speed: 0, mark: 0, t: 0 });
  for (const i of list) { i.sent = 0; waiting.push(i); Q.total += i.file.size; Q.files++; }
  $("queue").hidden = false; pump();
}
function pump() {
  while (!Q.paused && running < AT_ONCE && waiting.length) { running++; one(waiting.shift()).finally(() => { running--; pump(); }); }
  if (running && !awake) navigator.wakeLock?.request("screen").then(l => { awake = l; l.onrelease = () => { awake = null; }; }).catch(() => {});
  if (!running && awake) awake.release();
  if (!running && !waiting.length && !inTrash) load();
  paint();
}
const moved = (i, n) => { Q.sent += n - i.sent; i.sent = n; paint(); };

async function one(i) {
  Q.now.set(i, 1);
  try {
    const f = i.file, at = Math.max(0, Math.floor(f.lastModified / 1000));
    let r, id, to, pos = 0, tries = 0;
    const begin = () => api("upload", { path: i.path, size: f.size, at });
    for (;;) {
      try {
        if (!id) { r = await begin(); if (r.done) break; id = r.id; to = r.url; pos = r.offset; moved(i, pos); }
        while (Q.paused) await wait(300);
        if (to) {                                   // straight to Google Drive; our server then says how far it is
          await sendGoogle(to, pos, f.slice(pos, pos + BIG_CHUNK), f.size, n => moved(i, pos + n));
          id = null; tries = 0; i.again = false; continue;
        }
        r = await send(id, pos, f.slice(pos, pos + CHUNK), n => moved(i, pos + n));
        tries = 0;
        if (r.done) break;
        pos = r.offset; moved(i, pos);
      } catch (x) {
        if (x.status === 409 && x.data?.offset != null) { pos = x.data.offset; moved(i, pos); if (++tries > RETRIES) throw x; await wait(500); continue; }
        if (x.status === 404 && id) { id = null; if (++tries > RETRIES) throw x; continue; }
        if (x.status === 401) { id = null; while ($("app").hidden) await wait(500); continue; }        // logged out: go on after the next login
        if (x.status && x.status < 500 || x.status === 507 || ++tries > RETRIES) throw x;
        // The connection broke: wait a little longer each time, then ask the server how much arrived
        i.again = true; paint();
        await wait(Math.min(30000, 1000 * 2 ** tries)); id = null;
      }
      i.again = false;
    }
    moved(i, f.size); Q.done++; if (r.already) Q.skipped++; else await makeThumb(f, r.ref);
    if (!inTrash && !r.already && Q.now.size + waiting.length <= 30) load();
  } catch (x) {
    i.error = x.status === 507 ? "no space left on the server" : x.name === "NotReadableError" || x.name === "NotFoundError" ? "the file can't be read any more" : x.message;
    Q.failed.push(i);
  } finally { Q.now.delete(i); }
}

// XMLHttpRequest, because fetch does not tell how much has been sent
const send = (id, pos, blob, onp) => new Promise((ok, no) => {
  const x = new XMLHttpRequest();
  x.open("PUT", `api/upload/${id}?offset=${pos}`);
  x.setRequestHeader("X-Store", "1"); x.responseType = "json"; x.timeout = 600000;
  x.upload.onprogress = e => onp(Math.min(e.loaded, blob.size));
  x.onload = () => { if (x.status === 401) showLogin(); x.status === 200 && x.response ? ok(x.response) : no(Object.assign(new Error(x.response?.error || "Upload failed"), { status: x.status, data: x.response })); };
  x.onerror = x.ontimeout = x.onabort = () => no(new Error("the connection broke"));
  x.send(blob);
});

const sendGoogle = (to, pos, blob, total, onp) => new Promise((ok, no) => {
  const x = new XMLHttpRequest();
  x.open("PUT", to); x.timeout = 1800000;
  x.setRequestHeader("Content-Range", `bytes ${pos}-${pos + blob.size - 1}/${total}`);
  x.upload.onprogress = e => onp(Math.min(e.loaded, blob.size));
  x.onload = () => [200, 201, 308].includes(x.status) ? ok() : no(new Error("Google Drive did not take the file"));
  x.onerror = x.ontimeout = x.onabort = () => no(new Error("the connection broke"));
  x.send(blob);
});

let painting = false;
function paint() { if (!painting) { painting = true; setTimeout(() => { painting = false; paintNow(); }, 200); } }
function paintNow() {
  const busy = running || waiting.length, now = Date.now();
  if (now - Q.t > 2000) { const s = (Q.sent - Q.mark) / ((now - Q.t) / 1000); if (Q.t && s >= 0) Q.speed = Q.speed ? Q.speed * .7 + s * .3 : s; Q.t = now; Q.mark = Q.sent; }
  const left = Q.total - Q.sent, sec = Q.speed > 0 ? left / Q.speed : 0;
  const time = sec > 5400 ? Math.round(sec / 3600) + " hours left" : sec > 90 ? Math.round(sec / 60) + " minutes left" : "about a minute left";
  const bad = Q.failed.length;
  $("q-title").textContent = busy ? `${Q.paused ? "Paused" : "Uploading"}: ${Q.done} of ${count(Q.files, "file")}` :
    bad ? `${count(bad, "file")} not uploaded` : `${count(Q.done, "file")} uploaded`;
  $("q-bar").value = Q.total ? Q.sent / Q.total : busy ? 0 : 1;
  $("q-sub").textContent = busy ? `${size(Q.sent)} of ${size(Q.total)}` + (Q.paused ? "" : [...Q.now.keys()].some(i => i.again) ? " · connection lost, trying again" : Q.speed ? ` · ${size(Q.speed)}/s · ${time}` : "") :
    Q.skipped ? `${count(Q.skipped, "file")} ${Q.skipped === 1 ? "was" : "were"} already here` : "";
  $("q-pause").hidden = !busy; $("q-pause").textContent = Q.paused ? "Continue" : "Pause";
  $("q-close").hidden = !!busy; $("q-retry").hidden = !!busy || !bad;
  $("q-errors").replaceChildren(...Q.failed.slice(0, 50).map(i => el("li", "", i.path + ": " + i.error)));
}
$("q-pause").onclick = () => { Q.paused = !Q.paused; pump(); paintNow(); };
$("q-close").onclick = () => { $("queue").hidden = true; Q.failed = []; };
$("q-retry").onclick = () => { const l = Q.failed; Q.failed = []; for (const i of l) { Q.sent -= i.sent; i.sent = 0; waiting.push(i); } pump(); };
addEventListener("beforeunload", e => { if (running || waiting.length) e.preventDefault(); });

// ------------------------------------------------------------ small pictures, made here so the server does no work
async function makeThumb(file, ref) {
  try {
    let src, w, h, done = () => {};
    if (IMG.test(file.name)) { src = await createImageBitmap(file); w = src.width; h = src.height; done = () => src.close(); }
    else if (VID.test(file.name)) {
      const v = el("video"), u = URL.createObjectURL(file); done = () => { v.removeAttribute("src"); v.load(); URL.revokeObjectURL(u); };
      v.muted = true; v.playsInline = true; v.preload = "auto"; v.src = u;
      const ev = n => Promise.race([new Promise((y, x) => { v.addEventListener(n, y, { once: true }); v.addEventListener("error", x, { once: true }); }), wait(8000).then(() => { throw new Error("slow"); })]);
      try { await ev("loadeddata"); v.currentTime = Math.min(1, (v.duration || 0) / 2); await ev("seeked"); } catch (x) { done(); throw x; }
      src = v; w = v.videoWidth; h = v.videoHeight;
    } else return;
    const k = Math.min(1, 400 / Math.min(w, h), 1200 / Math.max(w, h)), c = el("canvas");
    c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k));
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(src, 0, 0, c.width, c.height); done();
    const b = await new Promise(y => c.toBlob(y, "image/jpeg", .75));
    await fetch("api/thumb?ref=" + encodeURIComponent(ref), { method: "PUT", headers: { "X-Store": "1" }, body: b });
  } catch { /* a format this browser can't show: the tile has its type instead */ }
}

// ------------------------------------------------------------ viewer
let at = -1, shown = 0;
const script = src => new Promise((y, n) => { const s = el("script"); s.src = src; s.onload = y; s.onerror = n; document.head.append(s); });
const need = {};
const lib = src => need[src] ||= script("static/vendor/" + src);

async function view(i) {
  at = i; const f = files[i], src = url("file", f.ref), b = $("v-body"), mine = ++shown;
  const stop = b.querySelector("video,audio"); if (stop) { stop.pause(); stop.removeAttribute("src"); stop.load(); }
  $("v-name").textContent = f.name; $("v-down").href = src + "?dl=1"; $("v-down").download = f.name;
  $("v-prev").hidden = i <= 0; $("v-next").hidden = i >= files.length - 1;
  if (!$("viewer").open) $("viewer").showModal();
  const put = (...n) => { if (mine === shown) { b.replaceChildren(...n); b.scrollTop = 0; } };
  const none = why => put(el("p", "none", why || "This browser can't show this file. Download it to open it."));
  const get = async max => { if (f.size > max) throw new Error("This file is too big to preview. Download it to open it."); const r = await fetch(src); if (!r.ok) throw new Error(); return r.arrayBuffer(); };
  put(el("p", "none", "Opening…"));
  try {
    if (IMG.test(f.name)) { const m = el("img"); m.alt = f.name; m.onerror = () => { m.onerror = () => none(); m.src = url("big", f.ref); }; m.src = src; put(m); }
    else if (VID.test(f.name) || AUD.test(f.name)) { const m = el(VID.test(f.name) ? "video" : "audio"); m.controls = true; m.autoplay = true; m.playsInline = true; m.onerror = () => none(); m.src = src; put(m); }
    else if (/\.pdf$/i.test(f.name)) await pdf(src, f, put, () => mine === shown);
    else if (/\.docx$/i.test(f.name)) { const d = await get(60e6); await lib("jszip.min.js"); await lib("docx-preview.min.js"); const p = el("div", "paper"); await docx.renderAsync(d, p); put(p); }
    else if (/\.xlsx$/i.test(f.name)) { const d = await get(20e6); await lib("exceljs.min.js"); put(await sheet(d)); }
    else if (TXT.test(f.name)) {
      const r = await fetch(src, { headers: { Range: "bytes=0-499999" } }); if (!r.ok && r.status !== 416) throw new Error();
      put(el("pre", "", r.status === 416 ? "" : await r.text() + (f.size > 500000 ? "\n\n… Download the file to see the rest." : "")));
    } else none("There is no preview for this kind of file. Download it to open it.");
  } catch (x) { none(x.message && x.message.startsWith("This file is") ? x.message : null); }
}

async function pdf(src, f, put, current) {
  const lib = await import("./vendor/pdf.min.mjs");
  lib.GlobalWorkerOptions.workerSrc = new URL("static/vendor/pdf.worker.min.mjs", document.baseURI).href;
  const doc = await lib.getDocument({ url: new URL(src, document.baseURI).href, disableAutoFetch: true, isEvalSupported: false }).promise;
  if (!current()) return doc.destroy();
  const box = el("div", "pages"), first = (await doc.getPage(1)).getViewport({ scale: 1 }); put(box);
  const wide = Math.min(box.clientWidth, 1000) * Math.min(devicePixelRatio, 2);
  const see = new IntersectionObserver(es => es.forEach(async e => {        // draw a page only when it comes near
    if (!e.isIntersecting) return;
    see.unobserve(e.target);
    const p = await doc.getPage(+e.target.dataset.n), v = p.getViewport({ scale: wide / p.getViewport({ scale: 1 }).width });
    e.target.width = v.width; e.target.height = v.height; p.render({ canvas: e.target, viewport: v });
  }), { root: $("v-body"), rootMargin: "800px" });
  for (let n = 1; n <= doc.numPages; n++) { const c = el("canvas"); c.dataset.n = n; c.width = first.width; c.height = first.height; box.append(c); see.observe(c); }
}

async function sheet(buf) {
  const wb = new ExcelJS.Workbook(); await wb.xlsx.load(buf);
  const p = el("div", "paper");
  wb.eachSheet(ws => {
    p.append(el("h3", "", ws.name)); const t = el("table"), cols = Math.min(ws.columnCount, 60), rows = Math.min(ws.rowCount, 1000);
    for (let r = 1; r <= rows; r++) { const tr = el("tr"); for (let c = 1; c <= cols; c++) { let s = ""; try { s = ws.getRow(r).getCell(c).text; } catch { /* an empty formula */ } tr.append(el("td", "", s)); } t.append(tr); }
    p.append(t); if (ws.rowCount > rows) p.append(el("p", "", "Download the file to see all rows."));
  });
  return p;
}

const step = n => { if (files[at + n]) view(at + n); };
$("v-prev").onclick = () => step(-1); $("v-next").onclick = () => step(1); $("v-close").onclick = () => $("viewer").close();
$("viewer").addEventListener("close", () => { shown++; $("v-body").replaceChildren(); });
$("viewer").addEventListener("keydown", e => { if (/VIDEO|AUDIO/.test(e.target.tagName)) return; if (e.key === "ArrowLeft") step(-1); if (e.key === "ArrowRight") step(1); });
$("v-del").onclick = async () => { try { await api("delete", { refs: [files[at].ref] }); } catch (x) { return alert(x.message); } $("viewer").close(); load(); };
let tx = null;
$("v-body").addEventListener("touchstart", e => { tx = e.touches.length === 1 && e.target.tagName === "IMG" ? e.touches[0].clientX : null; }, { passive: true });
$("v-body").addEventListener("touchend", e => { if (tx === null) return; const d = e.changedTouches[0].clientX - tx; if (Math.abs(d) > 60 && (visualViewport?.scale || 1) < 1.05) step(d < 0 ? 1 : -1); tx = null; });

api("state").then(s => s.ok ? start() : showLogin()).catch(showLogin);
