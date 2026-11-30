"""Trinh phat web cho Screen Cast Receiver."""

PLAYER_HTML = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PC NetShare Player</title>
<style>
  html, body { margin:0; padding:0; height:100%; background:#000; color:#e8e8e8;
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; overflow:hidden; }
  header { height:38px; display:flex; align-items:center; gap:8px; padding:0 10px;
    background:#16181d; border-bottom:1px solid #2a2d35; }
  #title { flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:13px; }
  #status { font-size:11px; color:#ff9c8a; }
  button { background:#2b2f39; color:#e8e8e8; border:1px solid #3a3f4b; border-radius:6px;
    padding:4px 10px; cursor:pointer; font-size:12px; white-space:nowrap; }
  button:hover { background:#3a3f4b; }
  #main { display:flex; height:calc(100vh - 38px); }
  video { flex:1; min-width:0; height:100%; background:#000; }
  #list { width:240px; overflow:auto; background:#111318; display:none; }
  #list.show { display:block; }
  #list div { padding:8px 10px; font-size:12px; cursor:pointer; border-bottom:1px solid #20232b;
    white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  #list div:hover { background:#222631; }
  #list div.active { color:#8ab4f8; background:#1d2333; }
</style>
</head>
<body>
<header>
  <button id="prev" type="button" title="Bài trước">&#9198;</button>
  <button id="next" type="button" title="Bài tiếp">&#9197;</button>
  <span id="title">PC NetShare Player</span>
  <span id="status"></span>
  <button id="unmute" type="button" title="Bật/tắt âm thanh">Bật âm thanh</button>
  <button id="toggle" type="button" title="Danh sách phát">&#9776;</button>
  <button id="close" type="button">Đóng</button>
</header>
<div id="main">
  <video id="v" controls autoplay muted playsinline></video>
  <div id="list"></div>
</div>
<script>
(function () {
  var q = new URLSearchParams(window.location.search);
  var list = [];
  try { list = JSON.parse(q.get('list') || '[]'); } catch (e) { list = []; }
  var index = parseInt(q.get('index') || '0', 10);
  if (isNaN(index) || index < 0) index = 0;

  var v = document.getElementById('v');
  var titleEl = document.getElementById('title');
  var statusEl = document.getElementById('status');
  var listEl = document.getElementById('list');
  var unmuteBtn = document.getElementById('unmute');
  var lastSession = '';

  function renderList() {
    listEl.innerHTML = '';
    list.forEach(function (item, i) {
      var row = document.createElement('div');
      row.textContent = (i + 1) + '. ' + (item.name || '');
      if (i === index) row.className = 'active';
      row.addEventListener('click', function () { play(i); });
      listEl.appendChild(row);
    });
  }

  // Autoplay có tiếng bị chặn -> phát ở chế độ muted, user bấm 1 lần để mở tiếng.
  function startVideo(url, name) {
    titleEl.textContent = name || 'Media';
    statusEl.textContent = '';
    v.src = url;
    v.muted = true;
    unmuteBtn.textContent = 'Bật âm thanh';
    function tryPlay() {
      var p = v.play();
      if (p && p.catch) p.catch(function () {
        statusEl.textContent = 'Nhấn nút Play trên thanh điều khiển';
      });
    }
    v.addEventListener('canplay', tryPlay, {once: true});
    v.load();
    tryPlay();
  }

  function play(i) {
    if (i < 0 || i >= list.length) return;
    index = i;
    startVideo(list[i].url, list[i].name || 'PC NetShare Player');
    renderList();
  }

  // Cửa sổ này là singleton: không mở lại mỗi lần cast. Nó hỏi backend xem có
  // bài mới (sessionId đổi) thì tự đổi src, và gửi heartbeat để backend biết
  // cửa sổ còn sống.
  async function refresh() {
    try {
      var r = await fetch('/api/cast/player/current?t=' + Date.now(), {cache: 'no-store'});
      var d = await r.json();
      if (d.sessionId && d.sessionId !== lastSession && d.uri) {
        lastSession = d.sessionId;
        startVideo(d.uri, d.title);
      } else if (!d.uri && lastSession) {
        lastSession = '';
        v.pause();
        statusEl.textContent = '';
      }
    } catch (e) {}
  }

  async function beat() {
    try {
      await fetch('/api/cast/player/heartbeat', {method: 'POST', cache: 'no-store'});
    } catch (e) {}
  }

  unmuteBtn.addEventListener('click', function () {
    v.muted = !v.muted;
    unmuteBtn.textContent = v.muted ? 'Bật âm thanh' : 'Tắt âm thanh';
    if (!v.muted) {
      var p = v.play();
      if (p && p.catch) p.catch(function () {});
    }
  });

  v.addEventListener('error', function () {
    statusEl.textContent = 'Không phát được định dạng này';
  });
  v.addEventListener('ended', function () {
    if (index + 1 < list.length) play(index + 1);
  });
  document.getElementById('prev').addEventListener('click', function () { play(index - 1); });
  document.getElementById('next').addEventListener('click', function () { play(index + 1); });
  document.getElementById('toggle').addEventListener('click', function () {
    listEl.classList.toggle('show');
  });
  document.getElementById('close').addEventListener('click', function () {
    window.close();
  });

  var initialSrc = q.get('src') || '';
  if (initialSrc) startVideo(initialSrc, q.get('title') || 'Media');
  refresh();
  beat();
  setInterval(refresh, 1000);
  setInterval(beat, 3000);
})();
</script>
</body>
</html>
"""
