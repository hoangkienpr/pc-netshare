"""Giao diện web (SPA) cho HTTP file server, hiển thị trên thiết bị khác."""

INDEX_HTML = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PC NetShare · HTTP Share</title>
<style>
:root{--bg:#0b1120;--panel:#0d1526;--line:#1e2d45;--txt:#e2e8f0;--muted:#8b9ab3;--accent:#22d3ee}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--txt);font:14px/1.45 'Segoe UI',system-ui,-apple-system,sans-serif;overflow:hidden}
#app{display:flex;height:100%}
#side{width:244px;flex:0 0 244px;background:linear-gradient(180deg,#0d1526,#0a0f1c);border-right:1px solid var(--line);display:flex;flex-direction:column}
.brand{padding:18px 18px 10px;font-size:16px;font-weight:700;letter-spacing:.3px}
.brand span{color:var(--accent)}
.brand small{display:block;color:#5b6a85;font-size:10px;letter-spacing:2px;font-weight:600;margin-top:2px}
.side-scroll{flex:1;overflow:auto;padding:0 10px 14px}
.side-title{font-size:11px;text-transform:uppercase;letter-spacing:1.2px;color:#5b6a85;margin:14px 8px 6px}
.nav-item{display:flex;gap:9px;align-items:center;width:100%;background:none;border:1px solid transparent;color:#c9d4e6;padding:8px;border-radius:9px;text-align:left;cursor:pointer;font-size:13px;font-family:inherit}
.nav-item:hover{background:#16203a;border-color:#233252}
.nav-item.active{background:#173225;border-color:#2f6b45;color:#baf7c8}
.nav-item .txt{display:flex;flex-direction:column;min-width:0}
.nav-item b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nav-item small{color:#72809a;font-size:11px;white-space:nowrap}
.side-foot{padding:10px 16px;border-top:1px solid var(--line);color:#5b6a85;font-size:11px}
.ilink{display:block;color:#8b9ab3;font-size:11px;text-decoration:none;padding:3px 0}
.ilink:hover{color:var(--accent)}
main{flex:1;display:flex;flex-direction:column;min-width:0}
header{display:flex;gap:8px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line);background:var(--panel);flex-wrap:wrap}
.tool{background:#16203a;border:1px solid #26324c;color:#c9d4e6;border-radius:9px;padding:8px 12px;cursor:pointer;font-size:13px;font-family:inherit}
.tool:hover{background:#1d2942;border-color:#33456a}
.tool.on{background:#1b3a2a;border-color:#2f6b45;color:#baf7c8}
#crumb{flex:1;display:flex;gap:2px;align-items:center;overflow:auto;background:#0a101d;border:1px solid var(--line);border-radius:9px;padding:5px 8px;min-height:36px;min-width:180px}
.crumb{background:none;border:none;color:#93a4c2;padding:2px 6px;border-radius:6px;cursor:pointer;font-size:13px;font-family:inherit;white-space:nowrap}
.crumb:hover{background:#1a2740;color:#fff}
.sep{color:#3d4c6a;font-size:11px}
#search{background:#0a101d;border:1px solid var(--line);color:var(--txt);border-radius:9px;padding:8px 12px;min-width:170px;outline:none}
#search:focus{border-color:#2f6b45}
#menu{display:none}
#tabs{display:flex;gap:4px;padding:6px 14px 0;border-bottom:1px solid var(--line);background:#0b1220;overflow:auto}
.tab{background:none;border:none;border-bottom:2px solid transparent;color:#8793ad;padding:9px 14px;cursor:pointer;font-size:13px;font-family:inherit;white-space:nowrap}
.tab.active{color:#7bff6a;border-bottom-color:#39ff14}
#content{flex:1;overflow:auto;padding:14px 16px 30px}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(122px,1fr));gap:10px}
.card{display:flex;flex-direction:column;align-items:center;gap:6px;padding:12px 8px 10px;border:1px solid transparent;border-radius:12px;cursor:default;user-select:none}
.card:hover{background:#111c30;border-color:#20304d}
.card.sel{background:#152a1f;border-color:#39ff14}
.thumb{width:72px;height:72px;display:flex;align-items:center;justify-content:center;font-size:38px;border-radius:10px;overflow:hidden;background:#0a1120}
.thumb img{width:100%;height:100%;object-fit:cover;border-radius:10px;display:block}
.nm{font-size:12.5px;text-align:center;word-break:break-word;max-height:35px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.sz{font-size:11px;color:#6f7d96}
#list{width:100%;border-collapse:collapse;display:none}
#list th{text-align:left;color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.6px;padding:9px 8px;border-bottom:1px solid var(--line);position:sticky;top:-14px;background:var(--bg)}
#list td{padding:9px 8px;border-bottom:1px solid #141f31;font-size:13px}
#list tr:hover td{background:#111c2f}
#list tr.sel td{background:#152a1f}
#list .nm-cell{display:flex;gap:8px;align-items:center;min-width:0}
#list .nm-cell span:last-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#ctx{position:fixed;z-index:50;min-width:200px;background:#101a2d;border:1px solid #24324d;border-radius:10px;padding:6px;display:none;box-shadow:0 16px 44px rgba(0,0,0,.6)}
#ctx button{display:block;width:100%;text-align:left;background:none;border:none;color:#d6deec;padding:8px 10px;border-radius:7px;cursor:pointer;font-size:13px;font-family:inherit}
#ctx button:hover{background:#1b2942}
#ctx button.danger{color:#ff9bab}
#ctx hr{border:none;border-top:1px solid #1e2d45;margin:6px 4px}
#toast{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);background:#132033;border:1px solid #2b3d5c;padding:10px 16px;border-radius:10px;display:none;z-index:60;max-width:90vw}
#toast.bad{border-color:#7a3040;color:#ffb3c0}
footer{padding:8px 16px;color:#526079;font-size:12px;border-top:1px solid var(--line);background:#0b1220}
.empty{padding:40px;text-align:center;color:#5b6a85;grid-column:1/-1}
@media (max-width:860px){
  #side{position:fixed;inset:0 auto 0 0;z-index:40;transform:translateX(-100%);transition:transform .18s ease}
  body.side-open #side{transform:none;box-shadow:0 0 40px #000}
  #menu{display:inline-block}
  #search{display:none}
  header{padding:8px 10px}
  #content{padding:10px}
  #grid{grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:6px}
}
</style>
</head>
<body>
<div id="app">
  <aside id="side">
    <div class="brand">PC <span>NetShare</span><small>HTTP FILE SHARE</small></div>
    <div class="side-scroll">
      <div class="side-title">PC này</div>
      <div id="drives"></div>
      <div class="side-title">Truy cập nhanh</div>
      <div id="quick"></div>
    </div>
    <div class="side-foot">Chia sẻ qua LAN<div id="ipList"></div></div>
  </aside>

  <main>
    <header>
      <button class="tool" id="menu" title="Menu">☰</button>
      <button class="tool" id="up" title="Lên thư mục cha">↑</button>
      <div id="crumb"></div>
      <input id="search" placeholder="Tìm trong thư mục…">
      <button class="tool on" id="gridBtn" title="Dạng lưới">▦</button>
      <button class="tool" id="listBtn" title="Dạng danh sách">☰</button>
      <button class="tool" id="refresh" title="Làm mới">⟳</button>
      <button class="tool" id="newFolder" title="Thư mục mới">＋ Thư mục</button>
      <button class="tool" id="upload" title="Tải file lên">⬆ Tải lên</button>
    </header>

    <div id="tabs">
      <button class="tab active" data-tab="all">Tất cả</button>
      <button class="tab" data-tab="video">🎬 Video</button>
      <button class="tab" data-tab="music">🎵 Nhạc</button>
      <button class="tab" data-tab="image">🖼 Ảnh</button>
    </div>

    <div id="content">
      <div id="grid"></div>
      <table id="list">
        <thead><tr><th>Tên</th><th>Kích thước</th><th>Loại</th><th>Sửa đổi</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>

    <footer id="footer">Đang tải…</footer>
  </main>
</div>

<div id="ctx"></div>
<div id="toast"></div>
<input type="file" id="uploader" multiple hidden>

<script>
const $ = s => document.querySelector(s);
const enc = encodeURIComponent;
const EXT = {
  video: ["mp4","mkv","avi","mov","webm","flv","wmv","m4v","mpg","mpeg","ts"],
  music: ["mp3","wav","flac","aac","ogg","m4a","wma","opus"],
  image: ["png","jpg","jpeg","gif","webp","bmp","tiff","ico","svg"]
};
const GLYPH = { dir: "📁", video: "🎬", music: "🎵", image: "🖼", file: "📄" };
const KIND_LABEL = { dir: "Thư mục", video: "Video", music: "Âm thanh", image: "Ảnh", file: "Tập tin" };

const state = {
  path: "",
  parent: "",
  items: [],
  shown: [],
  tab: "all",
  q: "",
  view: localStorage.getItem("pcns.view") || "grid"
};

function extOf(name) {
  const i = name.lastIndexOf(".");
  return i < 0 ? "" : name.slice(i + 1).toLowerCase();
}
function kindOf(name) {
  const e = extOf(name);
  if (EXT.video.includes(e)) return "video";
  if (EXT.music.includes(e)) return "music";
  if (EXT.image.includes(e)) return "image";
  return "file";
}
function fmtSize(n) {
  if (n === null || n === undefined) return "";
  n = Number(n);
  if (n < 1024) return n + " B";
  const units = ["KB", "MB", "GB", "TB"];
  let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < 3);
  return n.toFixed(1) + " " + units[i];
}
function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function fileUrl(it, download) {
  return "/api/file?path=" + enc(it.path) + (download ? "&dl=1" : "");
}

function toast(msg, bad) {
  const el = $("#toast");
  el.textContent = msg;
  el.className = bad ? "bad" : "";
  el.style.display = "block";
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.style.display = "none", 3200);
}

async function api(url, opts) {
  const res = await fetch(url, opts);
  const text = await res.text();
  if (!res.ok) {
    let msg = text;
    try { msg = JSON.parse(text).error || text; } catch (e) {}
    throw new Error(msg || ("HTTP " + res.status));
  }
  if (!text) return null;
  try { return JSON.parse(text); } catch (e) { return text; }
}

async function postJSON(url, data) {
  return api(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data)
  });
}

/* ---------------- sidebar ---------------- */
async function loadRoots() {
  try {
    const d = await api("/api/drives");
    $("#drives").innerHTML = d.drives.map(x =>
      `<button class="nav-item" data-path="${esc(x.path)}">
         <span>💾</span><span class="txt"><b>${esc(x.path)}</b>
         <small>${esc(fmtSize(x.free))} trống / ${esc(fmtSize(x.total))}</small></span>
       </button>`).join("") || `<div class="side-title">Không có ổ đĩa</div>`;
    $("#quick").innerHTML = d.quick.map(x =>
      `<button class="nav-item" data-path="${esc(x.path)}">
         <span>📂</span><span class="txt"><b>${esc(x.name)}</b></span>
       </button>`).join("");
    $("#ipList").innerHTML = (d.ips || []).map(x => {
      const icon = x.kind === "wifi" ? "📶" : x.kind === "lan" ? "🖧" : "💻";
      const label = x.kind === "wifi" ? "WiFi" : x.kind === "lan" ? "LAN" : "Khác";
      return `<a class="ilink" href="http://${esc(x.ip)}:${location.port}" title="${esc(x.name)}">${icon} ${label}: ${esc(x.ip)}</a>`;
    }).join("");
  } catch (e) {
    toast(e.message, true);
  }
}

$("#side").addEventListener("click", e => {
  const b = e.target.closest("[data-path]");
  if (!b) return;
  document.body.classList.remove("side-open");
  go(b.dataset.path);
});

/* ---------------- navigation ---------------- */
function go(path) {
  state.path = path;
  state.q = "";
  $("#search").value = "";
  load();
}

async function load() {
  try {
    const d = await api("/api/list?path=" + enc(state.path));
    state.path = d.path;
    state.parent = d.parent || "";
    state.items = d.items || [];
    render();
  } catch (e) {
    toast(e.message, true);
  }
}

function crumbHTML(path) {
  const out = [`<button class="crumb" data-go="">🏠 Gốc share</button>`];
  if (!path) return out.join("");
  const parts = path.split("\\").filter(Boolean);
  let acc = "";
  parts.forEach((part, i) => {
    acc = i === 0 ? part + "\\" : acc.replace(/\\$/, "") + "\\" + part;
    out.push(`<span class="sep">›</span><button class="crumb" data-go="${esc(acc)}">${esc(part)}</button>`);
  });
  return out.join("");
}

$("#crumb").addEventListener("click", e => {
  const b = e.target.closest("[data-go]");
  if (b) go(b.dataset.go);
});

function filtered() {
  const q = state.q.trim().toLowerCase();
  return state.items.filter(it => {
    if (state.tab !== "all" && !it.is_dir && it.kind !== state.tab) return false;
    if (q && !it.name.toLowerCase().includes(q)) return false;
    return true;
  });
}

function render() {
  $("#crumb").innerHTML = crumbHTML(state.path);
  $("#up").disabled = !state.parent;

  const counts = { all: state.items.length, video: 0, music: 0, image: 0 };
  state.items.forEach(it => { if (!it.is_dir && counts[it.kind] !== undefined) counts[it.kind]++; });
  document.querySelectorAll(".tab").forEach(tab => {
    const key = tab.dataset.tab;
    const base = { all: "Tất cả", video: "🎬 Video", music: "🎵 Nhạc", image: "🖼 Ảnh" }[key];
    tab.textContent = `${base} (${counts[key]})`;
    tab.classList.toggle("active", key === state.tab);
  });

  const items = filtered();
  state.shown = items;
  renderGrid(items);
  renderList(items);

  const isGrid = state.view === "grid";
  $("#grid").style.display = isGrid ? "grid" : "none";
  $("#list").style.display = isGrid ? "none" : "table";
  $("#gridBtn").classList.toggle("on", isGrid);
  $("#listBtn").classList.toggle("on", !isGrid);

  $("#footer").textContent = `${items.length} mục · ${state.path || "Thư mục gốc"}`;
}

function renderGrid(items) {
  const box = $("#grid");
  if (!items.length) {
    box.innerHTML = `<div class="empty">Thư mục trống.</div>`;
    return;
  }
  box.innerHTML = items.map((it, i) => {
    const glyph = it.is_dir ? GLYPH.dir : GLYPH[it.kind] || GLYPH.file;
    const thumb = it.thumb
      ? `<img loading="lazy" src="/api/thumb?path=${enc(it.path)}" alt="">`
      : `<span>${glyph}</span>`;
    return `<div class="card" data-i="${i}" title="${esc(it.name)}">
      <div class="thumb">${thumb}</div>
      <div class="nm">${esc(it.name)}</div>
      <div class="sz">${it.is_dir ? "Thư mục" : fmtSize(it.size)}</div>
    </div>`;
  }).join("");
}

function renderList(items) {
  const body = $("#list tbody");
  body.innerHTML = items.map((it, i) => {
    const glyph = it.is_dir ? GLYPH.dir : GLYPH[it.kind] || GLYPH.file;
    return `<tr data-i="${i}">
      <td><div class="nm-cell"><span>${glyph}</span><span>${esc(it.name)}</span></div></td>
      <td>${it.is_dir ? "" : fmtSize(it.size)}</td>
      <td>${KIND_LABEL[it.is_dir ? "dir" : it.kind] || "Tập tin"}</td>
      <td>${esc(it.mtime || "")}</td>
    </tr>`;
  }).join("");
}

/* ---------------- interactions ---------------- */
function selectElement(el) {
  document.querySelectorAll(".card.sel,#list tr.sel").forEach(x => x.classList.remove("sel"));
  if (el) el.classList.add("sel");
}

const touchMode = () => window.matchMedia("(pointer: coarse)").matches;

$("#content").addEventListener("click", e => {
  const el = e.target.closest("[data-i]");
  if (!el) { selectElement(null); return; }
  const it = state.shown[+el.dataset.i];
  if (touchMode()) { openItem(it); return; }
  selectElement(el);
});

$("#content").addEventListener("dblclick", e => {
  const el = e.target.closest("[data-i]");
  if (!el) return;
  openItem(state.shown[+el.dataset.i]);
});

function openItem(it) {
  if (!it) return;
  if (it.is_dir) go(it.path);
  else window.open(fileUrl(it, false), "_blank");
}

$("#up").addEventListener("click", () => { if (state.parent) go(state.parent); });
$("#refresh").addEventListener("click", load);
$("#menu").addEventListener("click", () => document.body.classList.toggle("side-open"));

$("#search").addEventListener("input", e => {
  state.q = e.target.value;
  render();
});

document.querySelectorAll(".tab").forEach(tab => {
  tab.addEventListener("click", () => {
    state.tab = tab.dataset.tab;
    render();
  });
});

function setView(v) {
  state.view = v;
  localStorage.setItem("pcns.view", v);
  render();
}
$("#gridBtn").addEventListener("click", () => setView("grid"));
$("#listBtn").addEventListener("click", () => setView("list"));

/* ---------------- actions ---------------- */
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Đã copy link");
  } catch (e) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast("Đã copy link"); }
    catch (err) { toast("Không copy được", true); }
    ta.remove();
  }
}

function downloadItem(it) {
  const a = document.createElement("a");
  a.href = fileUrl(it, true);
  a.download = it.name;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

async function newFolder() {
  const name = prompt("Tên thư mục mới:");
  if (!name) return;
  try {
    await postJSON("/api/mkdir", { path: state.path, name });
    toast("Đã tạo thư mục " + name);
    load();
  } catch (e) { toast(e.message, true); }
}

async function renameItem(it) {
  const name = prompt("Tên mới:", it.name);
  if (!name || name === it.name) return;
  try {
    await postJSON("/api/rename", { path: it.path, name });
    toast("Đã đổi tên");
    load();
  } catch (e) { toast(e.message, true); }
}

async function deleteItem(it) {
  if (!confirm(`Xóa vĩnh viễn "${it.name}"?`)) return;
  try {
    await postJSON("/api/delete", { path: it.path });
    toast("Đã xóa " + it.name);
    load();
  } catch (e) { toast(e.message, true); }
}

function showProps(it) {
  const link = location.origin + fileUrl(it, false);
  alert(
    `Tên: ${it.name}\n` +
    `Đường dẫn: ${it.path}\n` +
    `Loại: ${KIND_LABEL[it.is_dir ? "dir" : it.kind] || "Tập tin"}\n` +
    `Kích thước: ${it.is_dir ? "-" : fmtSize(it.size)}\n` +
    `Sửa đổi: ${it.mtime || ""}\n` +
    `Link: ${link}`
  );
}

async function uploadFiles(files) {
  if (!files.length) return;
  for (const file of files) {
    try {
      await api("/api/upload?path=" + enc(state.path) + "&name=" + enc(file.name),
                { method: "POST", body: file });
      toast("Đã tải lên " + file.name);
    } catch (e) {
      toast("Lỗi tải lên " + file.name + ": " + e.message, true);
    }
  }
  load();
}

$("#upload").addEventListener("click", () => $("#uploader").click());
$("#newFolder").addEventListener("click", newFolder);
$("#uploader").addEventListener("change", e => {
  const files = [...e.target.files];
  e.target.value = "";
  uploadFiles(files);
});

document.addEventListener("dragover", e => e.preventDefault());
document.addEventListener("drop", e => {
  e.preventDefault();
  if (e.dataTransfer && e.dataTransfer.files.length) uploadFiles([...e.dataTransfer.files]);
});

/* ---------------- context menu ---------------- */
const menu = $("#ctx");
function closeMenu() { menu.style.display = "none"; menu.innerHTML = ""; }

function addCtx(label, fn, danger) {
  const b = document.createElement("button");
  b.textContent = label;
  if (danger) b.className = "danger";
  b.addEventListener("click", () => { closeMenu(); fn(); });
  menu.appendChild(b);
}
function addSep() {
  const hr = document.createElement("hr");
  menu.appendChild(hr);
}

function openCtx(x, y, it) {
  menu.innerHTML = "";
  if (it) {
    addCtx(it.is_dir ? "Mở thư mục" : "Mở / Phát", () => openItem(it));
    if (!it.is_dir) addCtx("Tải về", () => downloadItem(it));
    addCtx("Copy link", () => copyText(location.origin + fileUrl(it, false)));
    addSep();
    addCtx("Đổi tên", () => renameItem(it));
    addCtx("Xóa", () => deleteItem(it), true);
    addSep();
    addCtx("Thuộc tính", () => showProps(it));
  } else {
    addCtx("Tải lên…", () => $("#uploader").click());
    addCtx("Thư mục mới", newFolder);
    addCtx("Làm mới", load);
    addSep();
    addCtx("Copy link thư mục này", () => copyText(location.origin + "/api/file?path=" + enc(state.path)));
  }
  menu.style.display = "block";
  const rect = menu.getBoundingClientRect();
  menu.style.left = Math.min(x, window.innerWidth - rect.width - 8) + "px";
  menu.style.top = Math.min(y, window.innerHeight - rect.height - 8) + "px";
}

document.addEventListener("contextmenu", e => {
  e.preventDefault();
  const el = e.target.closest("[data-i]");
  if (el) {
    const it = state.shown[+el.dataset.i];
    openCtx(e.clientX, e.clientY, it);
  } else {
    openCtx(e.clientX, e.clientY, null);
  }
});
document.addEventListener("click", e => { if (!e.target.closest("#ctx")) closeMenu(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeMenu(); });
window.addEventListener("scroll", closeMenu, true);

/* ---------------- boot ---------------- */
loadRoots();
load();
</script>
</body>
</html>
"""
