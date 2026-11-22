class PortalUi {
  static String getHtml(String localIp) => '''
  <!DOCTYPE html>
  <html>
  <head>
    <title>PC NetShare — File Explorer</title>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
      * { box-sizing: border-box; }
      body { font-family: "Segoe UI", Roboto, -apple-system, sans-serif; background: #f3f4f6; color: #1f2937; margin: 0; padding: 0; font-size: 13px; }
      body.with-player { padding-bottom: 72px; }
      body.with-player .explorer { height: calc(100vh - 118px); }
      body.with-player .other-view { height: calc(100vh - 118px); }
      button { font-family: inherit; }

      .top-nav { background: #ffffff; border-bottom: 1px solid #e5e7eb; padding: 6px 12px; display: flex; align-items: center; gap: 6px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); overflow-x: auto; height: 46px; }
      .tab-btn { background: transparent; border: none; padding: 6px 12px; border-radius: 6px; font-size: 13px; cursor: pointer; color: #4b5563; white-space: nowrap; }
      .tab-btn.active { background: #2563eb; color: white; }
      .tab-btn:hover:not(.active) { background: #e5e7eb; }

      .explorer { height: calc(100vh - 46px); display: flex; flex-direction: column; background: #fff; }
      .toolbar { padding: 6px 10px; border-bottom: 1px solid #e5e7eb; display: flex; flex-direction: column; gap: 6px; background: #fafafa; }
      .toolbar-row { display: flex; align-items: center; gap: 6px; min-width: 0; }
      .tool-btn { background: #fff; border: 1px solid #d1d5db; border-radius: 5px; padding: 5px 9px; font-size: 12px; cursor: pointer; color: #374151; white-space: nowrap; }
      .tool-btn:hover:not(:disabled) { background: #eef2ff; border-color: #93c5fd; }
      .tool-btn:disabled { opacity: .4; cursor: default; }
      .tool-btn.icon { width: 30px; height: 28px; padding: 0; font-size: 15px; }
      .primary { background: #2563eb; color: #fff; border-color: #2563eb; }
      .primary:hover:not(:disabled) { background: #1d4ed8; }
      .danger-text { color: #dc2626; }
      .tool-sep { width: 1px; height: 22px; background: #d1d5db; margin: 0 2px; }

      .address-bar { flex: 1; display: flex; align-items: center; gap: 2px; background: #fff; border: 1px solid #d1d5db; border-radius: 5px; padding: 3px 6px; min-width: 0; height: 28px; overflow: hidden; }
      .crumb { background: none; border: none; padding: 2px 5px; border-radius: 4px; cursor: pointer; color: #1d4ed8; font-size: 12px; white-space: nowrap; }
      .crumb:hover { background: #dbeafe; }
      .crumb-sep { color: #9ca3af; }
      .address-input { flex: 1; border: none; outline: none; font-size: 12px; min-width: 80px; }

      .main-layout { flex: 1; display: flex; min-height: 0; }
      .sidebar { width: 240px; min-width: 240px; background: #f9fafb; border-right: 1px solid #e5e7eb; overflow-y: auto; padding: 8px 4px; }
      .side-title { font-size: 11px; font-weight: 700; color: #6b7280; padding: 8px 10px 4px; text-transform: uppercase; letter-spacing: .5px; }
      .tree-node { display: flex; align-items: center; gap: 4px; padding: 5px 8px; border-radius: 5px; cursor: pointer; color: #374151; white-space: nowrap; }
      .tree-node:hover { background: #e5e7eb; }
      .tree-node.active { background: #dbeafe; color: #1d4ed8; font-weight: 600; }
      .tree-node.drop-target { outline: 2px dashed #2563eb; }
      .tree-arrow { width: 14px; flex-shrink: 0; text-align: center; color: #6b7280; }
      .tree-icon { flex-shrink: 0; }

      .content-wrap { flex: 1; min-width: 0; display: flex; flex-direction: column; background: #fff; }
      .list-head { display: grid; grid-template-columns: 30px minmax(200px,2fr) 170px 120px 90px; border-bottom: 1px solid #d1d5db; background: #f9fafb; font-weight: 600; color: #4b5563; font-size: 12px; }
      .list-head > div { padding: 7px 8px; cursor: pointer; border-right: 1px solid #e5e7eb; user-select: none; }
      .list-head > div:hover { background: #eef2ff; }
      .file-area { flex: 1; overflow: auto; padding: 10px; position: relative; }
      .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 8px; }
      .card { border: 1px solid transparent; border-radius: 6px; padding: 10px 6px; cursor: default; display: flex; flex-direction: column; align-items: center; text-align: center; user-select: none; position: relative; }
      .card:hover { background: #eff6ff; border-color: #bfdbfe; }
      .card.selected, .file-row.selected { background: #dbeafe; border-color: #3b82f6; }
      .card.drop-target, .file-row.drop-target { outline: 2px dashed #2563eb; }
      .card .icon { font-size: 34px; margin-bottom: 6px; }
      .card .item-name { font-size: 12px; width: 100%; word-break: break-word; line-height: 1.3; max-height: 2.6em; overflow: hidden; }
      .card .meta { font-size: 11px; color: #9ca3af; margin-top: 4px; }
      .card-checkbox { position: absolute; top: 4px; left: 4px; width: 14px; height: 14px; cursor: pointer; }
      .thumb-box { height: 94px; width: 100%; display: flex; align-items: center; justify-content: center; margin-bottom: 6px; background: #f8fafc; border-radius: 5px; overflow: hidden; }
      .thumb { width: 100%; height: 94px; object-fit: cover; border-radius: 5px; }
      .thumb-box .icon { font-size: 40px; margin: 0; }

      .file-list { display: flex; flex-direction: column; }
      .file-row { display: grid; grid-template-columns: 30px minmax(200px,2fr) 170px 120px 90px; align-items: center; border-bottom: 1px solid #f3f4f6; padding: 4px 0; cursor: default; user-select: none; }
      .file-row:hover { background: #f8fafc; }
      .file-row > div { padding: 2px 8px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .row-name { display: flex; align-items: center; gap: 7px; }
      .row-check { width: 14px; height: 14px; cursor: pointer; }
      .muted { color: #6b7280; }

      .status-bar { height: 26px; border-top: 1px solid #e5e7eb; background: #f9fafb; display: flex; align-items: center; justify-content: space-between; padding: 0 12px; color: #6b7280; font-size: 11px; flex-shrink: 0; }

      .context-menu { position: fixed; z-index: 1000; background: #fff; border: 1px solid #d1d5db; border-radius: 7px; box-shadow: 0 8px 24px rgba(0,0,0,.18); padding: 5px; min-width: 195px; display: none; }
      .context-menu button { display: block; width: 100%; text-align: left; background: none; border: none; padding: 7px 10px; border-radius: 4px; font-size: 12px; cursor: pointer; color: #374151; }
      .context-menu button:hover:not(:disabled) { background: #dbeafe; color: #1d4ed8; }
      .context-menu button:disabled { opacity: .4; cursor: default; }
      .context-menu button.danger { color: #dc2626; }
      .context-menu button.danger:hover { background: #fef2f2; }
      .menu-sep { height: 1px; background: #e5e7eb; margin: 4px 2px; }

      .overlay { position: fixed; inset: 0; background: rgba(0,0,0,.6); z-index: 1100; display: none; align-items: center; justify-content: center; padding: 24px; }
      .dialog { background: #fff; border-radius: 9px; width: min(1080px,96vw); height: min(820px,92vh); display: flex; flex-direction: column; overflow: hidden; }
      .dialog.small { width: min(440px,94vw); height: auto; }
      .dialog-head { padding: 10px 14px; border-bottom: 1px solid #e5e7eb; display: flex; align-items: center; justify-content: space-between; font-weight: 600; }
      .dialog-head button { background: #f3f4f6; border: none; border-radius: 5px; width: 28px; height: 28px; cursor: pointer; }
      .dialog-body { flex: 1; overflow: auto; padding: 14px; }
      .dialog-body.dark { background: #111827; display: flex; align-items: center; justify-content: center; }
      .dialog-body img, .dialog-body video { max-width: 100%; max-height: 100%; object-fit: contain; }
      .dialog-body iframe { width: 100%; height: 100%; border: none; }
      .dialog-body audio { width: 100%; }
      .dialog-body pre { color: #e5e7eb; font-size: 12px; white-space: pre-wrap; word-break: break-word; }
      .prop-row { display: flex; justify-content: space-between; gap: 16px; padding: 7px 0; border-bottom: 1px solid #f3f4f6; }
      .prop-key { color: #6b7280; }
      .prop-val { font-family: Consolas, monospace; word-break: break-all; text-align: right; }
      .rename-input { width: 100%; font-size: 12px; padding: 2px 4px; border: 1px solid #2563eb; border-radius: 3px; }
      .toast { position: fixed; bottom: 88px; left: 50%; transform: translateX(-50%); background: #111827; color: #fff; padding: 9px 16px; border-radius: 7px; font-size: 12px; z-index: 1200; display: none; }

      .player-bar { position: fixed; left: 0; right: 0; bottom: 0; height: 72px; background: #1f2937; color: #e5e7eb; display: flex; align-items: center; gap: 12px; padding: 8px 16px; z-index: 900; box-shadow: 0 -2px 12px rgba(0,0,0,.25); transform: translateY(105%); transition: transform .2s ease; }
      .player-bar.visible { transform: translateY(0); }
      .player-cover { width: 52px; height: 52px; border-radius: 6px; object-fit: cover; background: #374151; flex-shrink: 0; }
      .player-info { width: 190px; min-width: 0; flex-shrink: 0; }
      .player-title { font-size: 13px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .player-sub { font-size: 11px; color: #9ca3af; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 3px; }
      .player-controls { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }
      .player-controls button { background: transparent; border: none; color: #e5e7eb; font-size: 18px; width: 34px; height: 34px; border-radius: 50%; cursor: pointer; }
      .player-controls button:hover { background: #374151; }
      .player-controls #btn-play { background: #2563eb; font-size: 16px; }
      .player-controls #btn-play:hover { background: #1d4ed8; }
      .player-seek { flex: 1; display: flex; align-items: center; gap: 8px; min-width: 120px; }
      .player-seek span { font-size: 11px; color: #9ca3af; width: 36px; text-align: center; font-variant-numeric: tabular-nums; }
      .player-seek input, .player-volume input { flex: 1; accent-color: #60a5fa; cursor: pointer; }
      .player-volume { display: flex; align-items: center; gap: 5px; width: 120px; flex-shrink: 0; }
      .player-volume button { background: none; border: none; color: #e5e7eb; cursor: pointer; font-size: 15px; }
      .player-close { background: none; border: none; color: #9ca3af; cursor: pointer; font-size: 16px; padding: 4px; }
      .player-close:hover { color: #fff; }
      #btn-sidebar { display: none; }

      @media (max-width: 700px) {
        body.with-player { padding-bottom: 78px; }
        body.with-player .explorer, body.with-player .other-view { height: calc(100vh - 122px); }
        .explorer, .other-view { height: calc(100vh - 90px); }
        .top-nav { height: 44px; padding: 4px 8px; }
        .tab-btn { padding: 6px 9px; font-size: 12px; }
        .toolbar { padding: 5px 6px; gap: 5px; }
        .toolbar-row { flex-wrap: wrap; gap: 4px; }
        .address-bar { min-width: 100%; order: -1; }
        .crumb { font-size: 11px; padding: 2px 4px; }
        .tool-btn { padding: 6px 7px; font-size: 12px; }
        .btn-label { display: none; }
        .sidebar { position: fixed; left: 0; top: 98px; bottom: 72px; width: 230px; z-index: 800; transform: translateX(-105%); transition: transform .2s ease; box-shadow: 4px 0 16px rgba(0,0,0,.2); }
        .sidebar.open { transform: translateX(0); }
        #btn-sidebar { display: inline-flex; }
        .grid { grid-template-columns: repeat(auto-fill, minmax(94px, 1fr)); gap: 6px; }
        .thumb-box, .thumb { height: 72px; }
        .card { padding: 7px 3px; }
        .card .item-name { font-size: 11px; }
        .list-head, .file-row { grid-template-columns: 26px minmax(110px,1fr) 78px; }
        .list-head > div:nth-child(4), .list-head > div:nth-child(5),
        .file-row > div:nth-child(4), .file-row > div:nth-child(5) { display: none; }
        .status-bar { font-size: 10px; }
        .player-bar { height: 78px; gap: 8px; padding: 5px 8px; flex-wrap: wrap; align-content: center; }
        .player-cover { width: 44px; height: 44px; }
        .player-info { width: auto; flex: 1; }
        .player-volume, .player-close { display: none; }
        .player-seek { order: 3; flex-basis: 100%; }
        .player-controls { gap: 0; }
        .player-controls button { width: 30px; height: 30px; font-size: 15px; }
        .dialog { width: 96vw; height: 88vh; }
      }

      .panel { max-width: 760px; margin: 16px auto; background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 16px; }
      .panel h2 { margin-top: 0; font-size: 17px; }
      .chat-wrap { max-width: 760px; margin: 0 auto; height: 100%; display: flex; flex-direction: column; background: #14161d; color: #e8e8ef; }
      .chat-header { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-bottom: 1px solid #262a35; }
      .chat-header h2 { margin: 0; font-size: 16px; flex: 1; }
      .chat-header .hint { font-size: 11px; color: #8a90a0; }
      .badge { display: inline-block; min-width: 18px; padding: 1px 5px; border-radius: 9px; background: #ef4444; color: #fff; font-size: 10px; text-align: center; margin-left: 4px; }
      #chat-list { flex: 1; overflow-y: auto; padding: 12px 14px; background: #14161d; }
      .bubble-row { display: flex; align-items: flex-start; gap: 8px; margin-bottom: 12px; }
      .bubble-row.mine { justify-content: flex-end; }
      .avatar { width: 28px; height: 28px; flex: 0 0 28px; border-radius: 50%; background: #3a3f4b; color: #fff; display: flex; align-items: center; justify-content: center; font-size: 11px; }
      .bubble-row.mine .avatar { background: #0b84f3; order: 2; }
      .bubble { max-width: 70%; background: #2a2a3d; border-radius: 16px 16px 16px 4px; padding: 10px 13px; }
      .bubble-row.mine .bubble { background: #0b84f3; border-radius: 16px 16px 4px 16px; }
      .bubble-text { white-space: pre-wrap; word-break: break-word; font-size: 14px; }
      .reply-quote { background: rgba(0,0,0,0.22); border-radius: 6px; padding: 6px 8px; margin-bottom: 6px; font-size: 11px; color: #cbd5e1; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .msg-actions { display: flex; align-items: center; gap: 14px; margin-top: 7px; }
      .msg-actions button { background: transparent; border: none; color: #cbd5e1; font-size: 11px; padding: 0; cursor: pointer; display: flex; align-items: center; gap: 3px; }
      .msg-actions button.liked { color: #ff7aa2; }
      .msg-meta { font-size: 10px; color: #8a90a0; margin: 4px 6px 0; }
      .attach { margin-top: 8px; }
      .attach img, .attach video { max-width: 100%; max-height: 220px; border-radius: 8px; display: block; }
      .attach a { color: #cfe0ff; font-size: 12px; }
      .reply-bar { display: none; align-items: center; gap: 8px; padding: 7px 14px; background: rgba(11,132,243,0.15); color: #8ab4f8; font-size: 12px; }
      .reply-bar.show { display: flex; }
      .reply-bar span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .chat-input-row { display: flex; gap: 8px; padding: 10px 14px; background: #1b1e27; border-top: 1px solid #262a35; }
      .chat-input-row input { flex: 1; padding: 9px 12px; border: 1px solid #3a3f4b; border-radius: 6px; background: #242833; color: #fff; }
      .clipboard-panel { display: none; padding: 10px 14px; background: #1b1e27; border-bottom: 1px solid #262a35; }
      .clipboard-panel.show { display: block; }
      .clipboard-panel textarea { width: 100%; height: 64px; background: #242833; color: #fff; border: 1px solid #3a3f4b; border-radius: 6px; padding: 8px; font-size: 12px; }
      .sys-row { display: flex; justify-content: space-between; gap: 16px; padding: 9px 4px; border-bottom: 1px solid #f3f4f6; }
      .sys-key { color: #6b7280; }
      .other-view { display: none; height: calc(100vh - 46px); overflow: auto; background: #f9fafb; }
    </style>
  </head>
  <body>
    <div class="top-nav">
      <button class="tab-btn active" onclick="switchTab('file', '', this)">📁 File Explorer</button>
      <button class="tab-btn" onclick="switchTab('media', 'image', this)">🖼️ Ảnh</button>
      <button class="tab-btn" onclick="switchTab('media', 'audio', this)">🎵 Nhạc</button>
      <button class="tab-btn" onclick="switchTab('media', 'video', this)">🎬 Video</button>
      <button class="tab-btn" onclick="switchTab('chat', '', this)">💬 Tin nhắn<span id="msg-unread" class="badge" style="display:none">0</span></button>
      <button class="tab-btn" onclick="switchTab('system', '', this)">⚙️ Hệ thống</button>
    </div>

    <div class="explorer" id="explorer">
      <div class="toolbar">
        <div class="toolbar-row">
          <button class="tool-btn icon" id="btn-sidebar" onclick="toggleSidebar()" title="Thư mục">☰</button>
          <button class="tool-btn icon" id="btn-back" onclick="goBack()" title="Back (Backspace)">←</button>
          <button class="tool-btn icon" id="btn-forward" onclick="goForward()" title="Forward">→</button>
          <button class="tool-btn icon" onclick="goUp()" title="Up (Alt+↑)">↑</button>
          <button class="tool-btn icon" onclick="loadPath(currentPath)" title="Refresh (F5)">⟳</button>
          <div class="address-bar" onclick="focusAddress()">
            <span id="breadcrumb" style="display:flex;align-items:center;flex:1;min-width:0;"></span>
            <input class="address-input" id="address-input" style="display:none;" onkeydown="addressKey(event)" onblur="blurAddress()">
          </div>
          <button class="tool-btn" onclick="doNewFolder()" title="New folder (Ctrl+Shift+N)">📁 <span class="btn-label">Mới</span></button>
        </div>
        <div class="toolbar-row">
          <button class="tool-btn" onclick="doCut()" title="Ctrl+X">✂️ <span class="btn-label">Cắt</span></button>
          <button class="tool-btn" onclick="doCopy()" title="Ctrl+C">📋 <span class="btn-label">Copy</span></button>
          <button class="tool-btn" onclick="doPaste()" title="Ctrl+V">📥 <span class="btn-label">Dán</span></button>
          <div class="tool-sep"></div>
          <button class="tool-btn" onclick="selectAll()" title="Ctrl+A">☑ <span class="btn-label">Chọn tất cả</span></button>
          <button class="tool-btn" onclick="clearSelection()">☐ <span class="btn-label">Bỏ chọn</span></button>
          <div class="tool-sep"></div>
          <button class="tool-btn" onclick="doRename()" title="F2">✏️ <span class="btn-label">Đổi tên</span></button>
          <button class="tool-btn danger-text" onclick="doDelete()" title="Delete">🗑 <span class="btn-label">Xoá</span></button>
          <button class="tool-btn" onclick="doDownload()">⬇ <span class="btn-label">Tải xuống</span></button>
          <button class="tool-btn" onclick="doProperties()">ℹ️ <span class="btn-label">Thuộc tính</span></button>
          <div class="tool-sep"></div>
          <button class="tool-btn icon" id="btn-grid" onclick="setView('grid')" title="Grid view">▦</button>
          <button class="tool-btn icon" id="btn-list" onclick="setView('list')" title="Details view">☰</button>
          <span id="filter-badge" class="tool-btn" style="display:none;color:#2563eb;"></span>
        </div>
      </div>

      <div class="main-layout">
        <div class="sidebar" id="sidebar">
          <div class="side-title">Truy cập nhanh</div>
          <div class="tree-node active" onclick="navigate('C:/')"><span class="tree-arrow">💻</span><span>This PC</span></div>
          <div class="side-title">Ổ đĩa & thư mục</div>
          <div id="drive-list"></div>
        </div>
        <div class="content-wrap">
          <div class="list-head" id="list-head" style="display:none;">
            <div></div>
            <div onclick="sortBy('name')">Tên <span id="sort-name"></span></div>
            <div onclick="sortBy('modified')">Ngày chỉnh sửa <span id="sort-modified"></span></div>
            <div onclick="sortBy('type')">Loại <span id="sort-type"></span></div>
            <div onclick="sortBy('size')">Kích thước <span id="sort-size"></span></div>
          </div>
          <div class="file-area" id="file-area">
            <div class="grid" id="file-grid"></div>
            <div class="file-list" id="file-list" style="display:none;"></div>
          </div>
        </div>
      </div>
      <div class="status-bar">
        <span id="status-left">0 mục</span>
        <span id="status-right"></span>
      </div>
    </div>

    <div class="other-view" id="view-chat">
      <div class="chat-wrap">
        <div class="chat-header">
          <h2>Tin nhắn</h2>
          <span class="hint">A = điện thoại • B = PC</span>
          <button class="tool-btn" onclick="toggleClipboard()">📋 Clipboard</button>
        </div>
        <div class="clipboard-panel" id="clipboard-panel">
          <textarea id="clipboard-text" placeholder="Nội dung clipboard đồng bộ giữa PC và điện thoại…"></textarea>
          <div style="display:flex;gap:8px;margin-top:8px">
            <button class="tool-btn" onclick="clipboardGet()">Lấy từ PC</button>
            <button class="tool-btn primary" onclick="clipboardPut()">Gửi lên PC</button>
            <button class="tool-btn" onclick="clipboardCopy()">Copy</button>
          </div>
        </div>
        <div class="reply-bar" id="reply-bar">
          <span id="reply-label"></span>
          <button class="tool-btn" onclick="cancelReply()">✕</button>
        </div>
        <div id="chat-list"></div>
        <input type="file" id="chat-file" style="display:none" onchange="sendAttachment(this)">
        <div class="chat-input-row">
          <button class="tool-btn" title="Đính kèm file" onclick="byId('chat-file').click()">📎</button>
          <input type="text" id="chat-input" placeholder="Tin nhắn..." onkeydown="if(event.key==='Enter'){sendMessage();}">
          <button class="tool-btn primary" onclick="sendMessage()">Gửi</button>
        </div>
      </div>
    </div>

    <div class="other-view" id="view-system">
      <div class="panel">
        <h2>⚙️ Thông tin hệ thống thật</h2>
        <div id="system-list"></div>
      </div>
    </div>

    <div class="context-menu" id="context-menu"></div>

    <div class="overlay" id="preview-overlay">
      <div class="dialog">
        <div class="dialog-head"><span id="preview-title">Xem trước</span><button onclick="closePreview()">✕</button></div>
        <div class="dialog-body dark" id="preview-body"></div>
      </div>
    </div>

    <div class="overlay" id="props-overlay">
      <div class="dialog small">
        <div class="dialog-head"><span id="props-title">Thuộc tính</span><button onclick="closeProps()">✕</button></div>
        <div class="dialog-body" id="props-body"></div>
      </div>
    </div>

    <div class="toast" id="toast"></div>

    <div class="player-bar" id="player-bar">
      <img class="player-cover" id="player-cover" alt="">
      <div class="player-info">
        <div class="player-title" id="player-title">Đang phát</div>
        <div class="player-sub" id="player-sub">PC NetShare Player</div>
      </div>
      <div class="player-controls">
        <button id="btn-prev" onclick="playerPrev()" title="Bài trước">⏮</button>
        <button id="btn-play" onclick="playerToggle()" title="Play/Pause">▶</button>
        <button id="btn-next" onclick="playerNext()" title="Bài tiếp">⏭</button>
      </div>
      <div class="player-seek">
        <span id="player-current">0:00</span>
        <input type="range" id="player-range" min="0" max="100" value="0" oninput="playerSeek(this.value)">
        <span id="player-duration">0:00</span>
      </div>
      <div class="player-volume">
        <button id="btn-mute" onclick="playerMute()" title="Mute">🔊</button>
        <input type="range" id="volume-range" min="0" max="1" step="0.05" value="0.8" oninput="playerVolume(this.value)">
      </div>
      <button class="player-close" onclick="playerStop()" title="Đóng trình phát">✕</button>
    </div>

    <script>
      var currentPath = 'C:/';
      var parentPath = '';
      var allItems = [];
      var visibleItems = [];
      var itemByPath = {};
      var selected = new Set();
      var lastIndex = null;
      var fileClipboard = { paths: [], mode: 'copy' };
      var navHistory = [];
      var navIndex = -1;
      var viewMode = 'grid';
      var sortKey = 'name';
      var sortAsc = true;
      var activeTab = 'file';
      var mediaFilter = '';
      var libraryMode = false;
      var drives = [];
      var expanded = new Set();
      var treeCache = {};
      var dragPaths = [];
      var audioPlayer = null;
      var playlist = [];
      var playIndex = -1;

      function byId(id) { return document.getElementById(id); }
      function bs() { return String.fromCharCode(92); }
      function normalize(p) { return (p || 'C:/').split(bs()).join('/'); }
      function hideContextMenu() { byId('context-menu').style.display = 'none'; }

      function switchTab(tab, media, btn) {
        activeTab = tab;
        hideContextMenu();
        var isExplorer = tab === 'file' || tab === 'media';
        byId('explorer').style.display = isExplorer ? 'flex' : 'none';
        byId('view-chat').style.display = tab === 'chat' ? 'block' : 'none';
        byId('view-system').style.display = tab === 'system' ? 'block' : 'none';
        var btns = document.querySelectorAll('.tab-btn');
        for (var i = 0; i < btns.length; i++) { btns[i].classList.remove('active'); }
        if (btn) { btn.classList.add('active'); }

        mediaFilter = tab === 'media' ? (media || 'image') : '';
        var badge = byId('filter-badge');
        badge.style.display = mediaFilter ? '' : 'none';
        badge.textContent = mediaFilter ? ('Lọc: ' + mediaFilter) : '';

        if (isExplorer) {
          if (tab === 'media') { loadMediaLibrary(mediaFilter); }
          else { libraryMode = false; navigate(currentPath, false); }
        }
        if (tab === 'chat') {
          apiPost('/api/messages/read', {}).then(function() { updateUnread(0); });
          loadMessages();
        }
        if (tab === 'system') { loadSystem(); }
      }

      function loadDrives() {
        fetch('/api/drives').then(function(r) { return r.json(); }).then(function(d) {
          drives = d.items || [];
          renderTree();
        });
      }

      function loadMediaLibrary(type) {
        libraryMode = true;
        mediaFilter = type;
        var badge = byId('filter-badge');
        badge.style.display = '';
        badge.textContent = 'Lọc: ' + type;
        var crumbBox = byId('breadcrumb');
        crumbBox.innerHTML = '';
        var label = document.createElement('span');
        label.className = 'muted';
        label.textContent = 'Thư viện ' + type + ' (đang quét ổ đĩa...)';
        crumbBox.appendChild(label);
        byId('status-left').textContent = 'Đang quét thư viện ' + type + '...';
        fetch('/api/media?type=' + encodeURIComponent(type))
          .then(function(r) { return r.json(); })
          .then(function(d) {
            if (!libraryMode || activeTab !== 'media') { return; }
            allItems = d.items || [];
            if (type === 'audio') {
              var current = (playIndex >= 0 && playlist[playIndex]) ? playlist[playIndex] : null;
              playlist = allItems.slice();
              playIndex = -1;
              if (current) {
                for (var j = 0; j < playlist.length; j++) {
                  if (playlist[j].path === current.path) { playIndex = j; break; }
                }
              }
            }
            selected.clear();
            lastIndex = null;
            applyAndRender();
            crumbBox.innerHTML = '';
            var done = document.createElement('span');
            done.className = 'muted';
            done.textContent = 'Thư viện ' + type + ' - ' + allItems.length + ' tệp';
            crumbBox.appendChild(done);
          })
          .catch(function(e) {
            toast('Không tải được thư viện: ' + e);
            crumbBox.innerHTML = '';
            var err = document.createElement('span');
            err.className = 'muted';
            err.textContent = 'Lỗi tải thư viện ' + type;
            crumbBox.appendChild(err);
          });
      }

      function exitLibrary() {
        if (!libraryMode) { return; }
        libraryMode = false;
        mediaFilter = '';
        activeTab = 'file';
        byId('filter-badge').style.display = 'none';
        var btns = document.querySelectorAll('.tab-btn');
        for (var i = 0; i < btns.length; i++) { btns[i].classList.remove('active'); }
        if (btns[0]) { btns[0].classList.add('active'); }
      }

      function renderTree() {
        var box = byId('drive-list');
        box.innerHTML = '';
        drives.forEach(function(p) { appendTreeNode(box, normalize(p), 0); });
      }

      function appendTreeNode(box, path, depth) {
        box.appendChild(makeTreeNode(path, depth));
        if (expanded.has(path) && treeCache[path]) {
          treeCache[path].forEach(function(child) {
            appendTreeNode(box, normalize(child.path), depth + 1);
          });
        }
      }

      function makeTreeNode(path, depth) {
        var name = path.split('/').filter(Boolean).pop() || path;
        var row = document.createElement('div');
        row.className = 'tree-node';
        if (normalize(currentPath) === path) { row.classList.add('active'); }
        row.style.paddingLeft = (6 + depth * 14) + 'px';
        row.dataset.path = path;

        var arrow = document.createElement('span');
        arrow.className = 'tree-arrow';
        var open = expanded.has(path);
        arrow.textContent = open ? '▾' : '▸';
        arrow.onclick = function(e) {
          e.stopPropagation();
          if (open) { expanded.delete(path); renderTree(); }
          else {
            expanded.add(path);
            loadTreeChildren(path).then(function() { renderTree(); });
          }
        };

        var icon = document.createElement('span');
        icon.className = 'tree-icon';
        icon.textContent = depth === 0 ? '💽' : '📁';

        var label = document.createElement('span');
        label.textContent = name;

        row.appendChild(arrow);
        row.appendChild(icon);
        row.appendChild(label);
        row.onclick = function() { navigate(path); };
        row.ondragover = function(e) { e.preventDefault(); row.classList.add('drop-target'); };
        row.ondragleave = function() { row.classList.remove('drop-target'); };
        row.ondrop = function(e) { e.preventDefault(); row.classList.remove('drop-target'); dropOn(e, path); };
        return row;
      }

      function loadTreeChildren(path) {
        if (treeCache[path]) { return Promise.resolve(); }
        return fetch('/api/files?path=' + encodeURIComponent(path))
          .then(function(r) { return r.json(); })
          .then(function(d) {
            treeCache[path] = (d.items || []).filter(function(i) { return i.isDirectory; });
          })
          .catch(function() { treeCache[path] = []; });
      }

      function navigate(path, remember) {
        path = normalize(path || 'C:/');
        libraryMode = false;
        var side = byId('sidebar');
        if (side) { side.classList.remove('open'); }
        fetch('/api/files?path=' + encodeURIComponent(path))
          .then(function(r) { return r.json(); })
          .then(function(data) {
            if (data.error) { toast('Lỗi: ' + data.error); return; }
            currentPath = data.currentPath;
            parentPath = data.parentPath;
            allItems = data.items || [];
            selected.clear();
            lastIndex = null;
            if (remember !== false) {
              navHistory = navHistory.slice(0, navIndex + 1);
              navHistory.push(currentPath);
              navIndex = navHistory.length - 1;
            }
            byId('address-input').value = currentPath;
            applyAndRender();
            renderBreadcrumb();
            renderTree();
            updateNavButtons();
          })
          .catch(function(e) { toast('Không tải được thư mục: ' + e); });
      }

      function loadPath(path) {
        if (libraryMode) { loadMediaLibrary(mediaFilter || 'image'); return; }
        navigate(path, true);
      }
      function goBack() {
        if (libraryMode) { exitLibrary(); navigate(currentPath, false); return; }
        if (navIndex > 0) { navIndex--; navigate(navHistory[navIndex], false); }
      }
      function goForward() {
        if (libraryMode) { exitLibrary(); navigate(currentPath, false); return; }
        if (navIndex < navHistory.length - 1) { navIndex++; navigate(navHistory[navIndex], false); }
      }
      function goUp() {
        if (libraryMode) { exitLibrary(); navigate(currentPath, false); return; }
        if (parentPath && normalize(parentPath) !== normalize(currentPath)) { navigate(parentPath); }
      }
      function updateNavButtons() {
        byId('btn-back').disabled = navIndex <= 0;
        byId('btn-forward').disabled = navIndex >= navHistory.length - 1;
      }

      function renderBreadcrumb() {
        var box = byId('breadcrumb');
        box.innerHTML = '';
        var parts = normalize(currentPath).split('/').filter(Boolean);
        var acc = '';
        parts.forEach(function(part, i) {
          acc = acc ? (acc + '/' + part) : part;
          var b = document.createElement('button');
          b.className = 'crumb';
          b.textContent = part;
          b.onclick = function(e) { e.stopPropagation(); navigate(acc); };
          box.appendChild(b);
          if (i < parts.length - 1) {
            var s = document.createElement('span');
            s.className = 'crumb-sep';
            s.textContent = '›';
            box.appendChild(s);
          }
        });
      }

      function focusAddress() {
        byId('breadcrumb').style.display = 'none';
        var input = byId('address-input');
        input.style.display = '';
        input.value = currentPath;
        input.focus();
        input.select();
      }
      function blurAddress() {
        byId('address-input').style.display = 'none';
        byId('breadcrumb').style.display = 'flex';
      }
      function addressKey(e) {
        if (e.key === 'Enter') { e.preventDefault(); var p = byId('address-input').value.trim(); blurAddress(); if (p) { navigate(p); } }
        else if (e.key === 'Escape') { blurAddress(); }
      }

      function matchesMedia(name, type) {
        var ext = name.split('.').pop().toLowerCase();
        if (type === 'image') return ['jpg','jpeg','png','gif','webp','bmp','svg'].indexOf(ext) >= 0;
        if (type === 'audio') return ['mp3','wav','flac','m4a','aac','ogg'].indexOf(ext) >= 0;
        if (type === 'video') return ['mp4','mkv','avi','mov','webm','wmv'].indexOf(ext) >= 0;
        return false;
      }

      function typeOf(item) {
        if (item.isDirectory) return 'Thư mục';
        var ext = item.name.split('.').pop().toLowerCase();
        if (['jpg','jpeg','png','gif','webp','bmp','svg'].indexOf(ext) >= 0) return 'Ảnh ' + ext.toUpperCase();
        if (['mp4','mkv','avi','mov','webm'].indexOf(ext) >= 0) return 'Video ' + ext.toUpperCase();
        if (['mp3','wav','flac','m4a','ogg'].indexOf(ext) >= 0) return 'Âm thanh ' + ext.toUpperCase();
        if (['zip','rar','7z','tar'].indexOf(ext) >= 0) return 'Tệp nén ' + ext.toUpperCase();
        return ext ? ('Tệp ' + ext.toUpperCase()) : 'Tệp';
      }

      function applyAndRender() {
        var items = allItems.slice();
        if (mediaFilter) { items = items.filter(function(i) { return !i.isDirectory && matchesMedia(i.name, mediaFilter); }); }
        var key = sortKey;
        items.sort(function(a, b) {
          if (a.isDirectory !== b.isDirectory) { return a.isDirectory ? -1 : 1; }
          var av = key === 'size' ? a.size : (key === 'modified' ? a.modified : (key === 'type' ? typeOf(a) : a.name));
          var bv = key === 'size' ? b.size : (key === 'modified' ? b.modified : (key === 'type' ? typeOf(b) : b.name));
          var r;
          if (typeof av === 'number') { r = av - bv; }
          else { r = String(av).localeCompare(String(bv)); }
          return sortAsc ? r : -r;
        });
        visibleItems = items;
        itemByPath = {};
        visibleItems.forEach(function(i) { itemByPath[i.path] = i; });
        renderGrid();
        renderList();
        refreshSelectionUI();
        updateStatus();
        ['name','modified','type','size'].forEach(function(k) {
          byId('sort-' + k).textContent = sortKey === k ? (sortAsc ? '▲' : '▼') : '';
        });
      }

      function sortBy(key) {
        if (sortKey === key) { sortAsc = !sortAsc; }
        else { sortKey = key; sortAsc = true; }
        applyAndRender();
      }

      function setView(mode) {
        viewMode = mode;
        byId('file-grid').style.display = mode === 'grid' ? '' : 'none';
        byId('file-list').style.display = mode === 'list' ? '' : 'none';
        byId('list-head').style.display = mode === 'list' ? '' : 'none';
        byId('btn-grid').classList.toggle('primary', mode === 'grid');
        byId('btn-list').classList.toggle('primary', mode === 'list');
      }

      function attachItemEvents(el, item, index) {
        el.dataset.path = item.path;
        el.dataset.name = item.name;
        el.onclick = function(e) {
          if (e.target.className && e.target.className.indexOf('card-checkbox') >= 0) { return; }
          selectItem(item.path, index, e);
        };
        el.ondblclick = function() { openItem(item); };
        el.oncontextmenu = function(e) {
          e.preventDefault();
          if (!selected.has(item.path)) { selected.clear(); selected.add(item.path); lastIndex = index; refreshSelectionUI(); }
          showContextMenu(e.clientX, e.clientY, item);
        };
        el.draggable = true;
        el.ondragstart = function(e) {
          if (!selected.has(item.path)) { selected.clear(); selected.add(item.path); refreshSelectionUI(); }
          dragPaths = Array.from(selected);
          e.dataTransfer.setData('text/plain', JSON.stringify({ paths: dragPaths, mode: e.ctrlKey ? 'copy' : 'move' }));
          e.dataTransfer.effectAllowed = e.ctrlKey ? 'copy' : 'move';
        };
        if (item.isDirectory) {
          el.ondragover = function(e) { e.preventDefault(); el.classList.add('drop-target'); };
          el.ondragleave = function() { el.classList.remove('drop-target'); };
          el.ondrop = function(e) { e.preventDefault(); el.classList.remove('drop-target'); dropOn(e, item.path); };
        }
      }

      function renderGrid() {
        var grid = byId('file-grid');
        grid.innerHTML = '';
        visibleItems.forEach(function(item, idx) {
          var card = document.createElement('div');
          card.className = 'card';
          attachItemEvents(card, item, idx);

          var check = document.createElement('input');
          check.type = 'checkbox';
          check.className = 'card-checkbox';
          check.checked = selected.has(item.path);
          check.onclick = function(e) { e.stopPropagation(); toggleSelect(item.path, idx); };
          card.appendChild(check);

          var thumbBox = document.createElement('div');
          thumbBox.className = 'thumb-box';
          if (item.isDirectory || !isThumbnailable(item.name)) {
            var ico = document.createElement('div');
            ico.className = 'icon';
            ico.textContent = item.isDirectory ? '📁' : getFileIcon(item.name);
            thumbBox.appendChild(ico);
          } else {
            var img = document.createElement('img');
            img.className = 'thumb';
            img.loading = 'lazy';
            img.alt = item.name;
            img.onerror = function() {
              img.remove();
              var fallback = document.createElement('div');
              fallback.className = 'icon';
              fallback.textContent = getFileIcon(item.name);
              thumbBox.appendChild(fallback);
            };
            img.src = '/api/thumb?path=' + encodeURIComponent(item.path) + '&size=240';
            thumbBox.appendChild(img);
          }
          card.appendChild(thumbBox);

          var name = document.createElement('div');
          name.className = 'item-name';
          name.textContent = item.name;
          card.appendChild(name);

          var meta = document.createElement('div');
          meta.className = 'meta';
          meta.textContent = item.isDirectory ? '' : formatSize(item.size);
          card.appendChild(meta);
          grid.appendChild(card);
        });
      }

      function renderList() {
        var box = byId('file-list');
        box.innerHTML = '';
        visibleItems.forEach(function(item, idx) {
          var row = document.createElement('div');
          row.className = 'file-row';
          attachItemEvents(row, item, idx);

          var checkCell = document.createElement('div');
          var check = document.createElement('input');
          check.type = 'checkbox';
          check.className = 'row-check';
          check.checked = selected.has(item.path);
          check.onclick = function(e) { e.stopPropagation(); toggleSelect(item.path, idx); };
          checkCell.appendChild(check);
          row.appendChild(checkCell);

          var nameCell = document.createElement('div');
          nameCell.className = 'row-name';
          var ico = document.createElement('span');
          ico.textContent = item.isDirectory ? '📁' : getFileIcon(item.name);
          var nm = document.createElement('span');
          nm.className = 'item-name';
          nm.textContent = item.name;
          nameCell.appendChild(ico);
          nameCell.appendChild(nm);
          row.appendChild(nameCell);

          var modCell = document.createElement('div');
          modCell.className = 'muted';
          modCell.textContent = item.modified || '';
          row.appendChild(modCell);

          var typeCell = document.createElement('div');
          typeCell.className = 'muted';
          typeCell.textContent = typeOf(item);
          row.appendChild(typeCell);

          var sizeCell = document.createElement('div');
          sizeCell.className = 'muted';
          sizeCell.textContent = item.isDirectory ? '' : formatSize(item.size);
          row.appendChild(sizeCell);

          box.appendChild(row);
        });
      }

      function selectItem(path, index, e) {
        if (e.ctrlKey || e.metaKey) { toggleSelect(path, index); }
        else if (e.shiftKey && lastIndex !== null) {
          var from = Math.min(lastIndex, index);
          var to = Math.max(lastIndex, index);
          for (var i = from; i <= to; i++) { selected.add(visibleItems[i].path); }
          refreshSelectionUI();
        } else {
          selected.clear();
          selected.add(path);
          refreshSelectionUI();
        }
        lastIndex = index;
      }

      function toggleSelect(path, index) {
        if (selected.has(path)) { selected.delete(path); }
        else { selected.add(path); lastIndex = index; }
        refreshSelectionUI();
      }

      function selectAll() {
        visibleItems.forEach(function(i) { selected.add(i.path); });
        refreshSelectionUI();
      }

      function clearSelection() { selected.clear(); lastIndex = null; refreshSelectionUI(); }

      function refreshSelectionUI() {
        var nodes = document.querySelectorAll('.card, .file-row');
        for (var i = 0; i < nodes.length; i++) {
          var isSel = selected.has(nodes[i].dataset.path);
          if (isSel) { nodes[i].classList.add('selected'); }
          else { nodes[i].classList.remove('selected'); }
          var chk = nodes[i].querySelector('input[type=checkbox]');
          if (chk) { chk.checked = isSel; }
        }
        updateStatus();
        renderTree();
      }

      function updateStatus() {
        var total = 0;
        visibleItems.forEach(function(i) { if (!i.isDirectory) { total += i.size; } });
        var selSize = 0;
        selected.forEach(function(p) { var it = itemByPath[p]; if (it && !it.isDirectory) { selSize += it.size; } });
        byId('status-left').textContent = visibleItems.length + ' mục' + (selected.size ? ('  |  Đã chọn ' + selected.size) : '');
        byId('status-right').textContent = formatSize(total) + (selected.size ? ('  |  Chọn: ' + formatSize(selSize)) : '');
      }

      function openItem(item) {
        if (item.isDirectory) { navigate(item.path); }
        else if (isAudioName(item.name)) { playTrack(item); }
        else { previewFile(item.path); }
      }

      function initPlayer() {
        if (audioPlayer) { return; }
        audioPlayer = new Audio();
        audioPlayer.preload = 'metadata';
        audioPlayer.volume = 0.8;
        audioPlayer.addEventListener('timeupdate', updatePlayerUI);
        audioPlayer.addEventListener('loadedmetadata', updatePlayerUI);
        audioPlayer.addEventListener('durationchange', updatePlayerUI);
        audioPlayer.addEventListener('play', function() { byId('btn-play').textContent = '⏸'; });
        audioPlayer.addEventListener('pause', function() { byId('btn-play').textContent = '▶'; });
        audioPlayer.addEventListener('ended', playerNext);
      }

      function formatTime(seconds) {
        if (!isFinite(seconds) || seconds < 0) { return '0:00'; }
        var m = Math.floor(seconds / 60);
        var s = Math.floor(seconds % 60);
        return m + ':' + (s < 10 ? '0' : '') + s;
      }

      function playTrack(item) {
        initPlayer();
        var idx = -1;
        for (var i = 0; i < playlist.length; i++) {
          if (playlist[i].path === item.path) { idx = i; break; }
        }
        if (idx < 0) { playlist.push(item); idx = playlist.length - 1; }
        playIndex = idx;
        audioPlayer.src = '/api/preview?path=' + encodeURIComponent(item.path);
        audioPlayer.play().catch(function() {
          toast('Nhấn Play trên thanh điều khiển để nghe.');
        });
        byId('player-bar').classList.add('visible');
        document.body.classList.add('with-player');
        updatePlayerUI();
      }

      function playerToggle() {
        if (!audioPlayer || !audioPlayer.src) { return; }
        if (audioPlayer.paused) { audioPlayer.play().catch(function() {}); }
        else { audioPlayer.pause(); }
      }

      function playerPrev() {
        if (!playlist.length) { return; }
        playIndex = (playIndex - 1 + playlist.length) % playlist.length;
        playTrack(playlist[playIndex]);
      }

      function playerNext() {
        if (!playlist.length) { return; }
        playIndex = (playIndex + 1) % playlist.length;
        playTrack(playlist[playIndex]);
      }

      function playerSeek(value) {
        if (!audioPlayer || !isFinite(audioPlayer.duration)) { return; }
        audioPlayer.currentTime = audioPlayer.duration * (parseFloat(value) / 100);
      }

      function playerVolume(value) {
        if (!audioPlayer) { return; }
        audioPlayer.volume = parseFloat(value);
        audioPlayer.muted = false;
        byId('btn-mute').textContent = '🔊';
      }

      function playerMute() {
        if (!audioPlayer) { return; }
        audioPlayer.muted = !audioPlayer.muted;
        byId('btn-mute').textContent = audioPlayer.muted ? '🔇' : '🔊';
      }

      function playerStop() {
        if (audioPlayer) {
          audioPlayer.pause();
          audioPlayer.removeAttribute('src');
          audioPlayer.load();
        }
        byId('player-bar').classList.remove('visible');
        document.body.classList.remove('with-player');
      }

      function updatePlayerUI() {
        if (!audioPlayer || playIndex < 0 || !playlist[playIndex]) { return; }
        var item = playlist[playIndex];
        byId('player-title').textContent = item.name;
        byId('player-sub').textContent = 'PC NetShare • ' + (item.modified || '');
        var cover = byId('player-cover');
        var thumbUrl = '/api/thumb?path=' + encodeURIComponent(item.path) + '&size=80';
        if (cover.getAttribute('src') !== thumbUrl) {
          cover.style.visibility = 'hidden';
          cover.onerror = function() { cover.style.visibility = 'hidden'; };
          cover.onload = function() { cover.style.visibility = 'visible'; };
          cover.src = thumbUrl;
        }
        byId('player-current').textContent = formatTime(audioPlayer.currentTime);
        byId('player-duration').textContent = formatTime(audioPlayer.duration);
        var pct = isFinite(audioPlayer.duration) && audioPlayer.duration > 0
          ? (audioPlayer.currentTime / audioPlayer.duration * 100) : 0;
        byId('player-range').value = pct;
      }

      function toggleSidebar() { byId('sidebar').classList.toggle('open'); }

      function toast(msg) {
        var t = byId('toast');
        t.textContent = msg;
        t.style.display = 'block';
        if (toast._timer) { clearTimeout(toast._timer); }
        toast._timer = setTimeout(function() { t.style.display = 'none'; }, 2800);
      }

      function showContextMenu(x, y, item) {
        var menu = byId('context-menu');
        menu.innerHTML = '';
        var onlyOne = selected.size === 1;
        var actions = [
          { label: '👁 Xem', run: doPreview, enabled: onlyOne },
          { label: '📂 Mở', run: function() { var p = Array.from(selected)[0]; if (p && itemByPath[p]) { openItem(itemByPath[p]); } }, enabled: onlyOne },
          { label: '⬇ Tải xuống', run: doDownload, enabled: onlyOne },
          { sep: true },
          { label: '✂️ Cắt', run: doCut },
          { label: '📋 Sao chép', run: doCopy },
          { label: '📥 Dán', run: doPaste, enabled: fileClipboard.paths.length > 0 },
          { sep: true },
          { label: '✏️ Đổi tên', run: doRename, enabled: onlyOne },
          { label: '🗑 Xoá', run: doDelete, danger: true },
          { label: '📁 Thư mục mới', run: doNewFolder },
          { sep: true },
          { label: '☑ Chọn tất cả', run: selectAll },
          { label: 'ℹ️ Thuộc tính', run: doProperties, enabled: onlyOne }
        ];
        actions.forEach(function(a) {
          if (a.sep) { var hr = document.createElement('div'); hr.className = 'menu-sep'; menu.appendChild(hr); return; }
          var b = document.createElement('button');
          b.textContent = a.label;
          if (a.danger) { b.className = 'danger'; }
          if (a.enabled === false) { b.disabled = true; }
          b.onclick = function(e) { e.stopPropagation(); hideContextMenu(); if (!b.disabled) { a.run(); } };
          menu.appendChild(b);
        });
        menu.style.left = Math.min(x, window.innerWidth - 210) + 'px';
        menu.style.top = Math.min(y, window.innerHeight - 370) + 'px';
        menu.style.display = 'block';
      }

      document.addEventListener('click', function(e) {
        hideContextMenu();
        if (e.target.id === 'file-area' || e.target.id === 'file-grid' || e.target.id === 'file-list') {
          clearSelection();
        }
      });

      function apiPost(url, payload) {
        return fetch(url, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(payload)
        }).then(function(r) { return r.json(); });
      }

      function doCopy() {
        if (!selected.size) { toast('Chọn ít nhất 1 mục trước.'); return; }
        fileClipboard = { paths: Array.from(selected), mode: 'copy' };
        toast('Đã copy ' + selected.size + ' mục. Vào thư mục đích rồi bấm Dán.');
      }

      function doCut() {
        if (!selected.size) { toast('Chọn ít nhất 1 mục trước.'); return; }
        fileClipboard = { paths: Array.from(selected), mode: 'move' };
        toast('Đã đánh dấu ' + selected.size + ' mục để di chuyển. Vào thư mục đích rồi bấm Dán.');
      }

      function doPaste() {
        if (!fileClipboard.paths.length) { toast('Chưa có nội dung để dán.'); return; }
        var mode = fileClipboard.mode;
        var endpoint = mode === 'move' ? '/api/files/move' : '/api/files/copy';
        apiPost(endpoint, { sources: fileClipboard.paths, destination: currentPath })
          .then(function(d) {
            if (d.success) {
              toast('Đã ' + (mode === 'move' ? 'di chuyển' : 'sao chép') + ' xong.');
              fileClipboard.paths = [];
              clearSelection();
              navigate(currentPath, false);
            } else { toast('Lỗi: ' + (d.error || JSON.stringify(d.results))); }
          })
          .catch(function(e) { toast('Lỗi: ' + e); });
      }

      function dropOn(e, destination) {
        var raw = e.dataTransfer.getData('text/plain');
        if (!raw) { return; }
        try {
          var payload = JSON.parse(raw);
          var mode = e.ctrlKey || e.altKey ? (payload.mode === 'move' ? 'copy' : 'move') : payload.mode;
          var endpoint = mode === 'move' ? '/api/files/move' : '/api/files/copy';
          apiPost(endpoint, { sources: payload.paths, destination: destination }).then(function(d) {
            if (d.success) { toast('Đã thả vào ' + destination); navigate(currentPath, false); }
            else { toast('Lỗi: ' + (d.error || JSON.stringify(d.results))); }
          });
        } catch (err) { toast('Dữ liệu kéo thả không hợp lệ'); }
      }

      function doDelete() {
        if (!selected.size) { toast('Chọn ít nhất 1 mục trước.'); return; }
        if (!window.confirm('Xoá vĩnh viễn ' + selected.size + ' mục đã chọn?')) { return; }
        apiPost('/api/files/delete', { paths: Array.from(selected) })
          .then(function(d) {
            if (d.success) { toast('Đã xoá ' + selected.size + ' mục.'); clearSelection(); navigate(currentPath, false); }
            else { toast('Lỗi: ' + (d.error || JSON.stringify(d.results))); navigate(currentPath, false); }
          })
          .catch(function(e) { toast('Lỗi: ' + e); });
      }

      function doRename() {
        if (selected.size !== 1) { toast('Chọn đúng 1 mục để đổi tên.'); return; }
        var path = Array.from(selected)[0];
        var node = document.querySelector('[data-path="' + CSS.escape(path) + '"]');
        var nameEl = node ? node.querySelector('.item-name') : null;
        if (!nameEl) { toast('Không tìm thấy mục.'); return; }
        var oldName = nameEl.textContent;
        var input = document.createElement('input');
        input.className = 'rename-input';
        input.value = oldName;
        nameEl.textContent = '';
        nameEl.appendChild(input);
        input.focus();
        input.select();
        var done = false;
        function commit() {
          if (done) { return; }
          done = true;
          var value = input.value.trim();
          if (!value || value === oldName) { navigate(currentPath, false); return; }
          apiPost('/api/files/rename', { path: path, name: value })
            .then(function(d) {
              if (d.success) { toast('Đã đổi tên.'); clearSelection(); navigate(currentPath, false); }
              else { toast('Lỗi: ' + (d.error || 'không rõ')); navigate(currentPath, false); }
            });
        }
        input.onkeydown = function(e) {
          if (e.key === 'Enter') { e.preventDefault(); commit(); }
          else if (e.key === 'Escape') { e.preventDefault(); done = true; navigate(currentPath, false); }
        };
        input.onblur = commit;
      }

      function doNewFolder() {
        var name = window.prompt('Tên thư mục mới:', 'New Folder');
        if (!name) { return; }
        apiPost('/api/files/mkdir', { path: currentPath, name: name })
          .then(function(d) {
            if (d.success) { toast('Đã tạo thư mục.'); navigate(currentPath, false); }
            else { toast('Lỗi: ' + (d.error || 'không rõ')); }
          })
          .catch(function(e) { toast('Lỗi: ' + e); });
      }

      function doDownload() {
        if (selected.size !== 1) { toast('Chọn đúng 1 file để tải.'); return; }
        window.location.href = '/download?path=' + encodeURIComponent(Array.from(selected)[0]);
      }

      function doProperties() {
        if (selected.size !== 1) { toast('Chọn đúng 1 mục.'); return; }
        var item = itemByPath[Array.from(selected)[0]];
        if (!item) { return; }
        byId('props-title').textContent = 'Thuộc tính - ' + item.name;
        var rows = [
          ['Tên', item.name],
          ['Đường dẫn', item.path],
          ['Loại', typeOf(item)],
          ['Kích thước', item.isDirectory ? '—' : formatSize(item.size) + ' (' + item.size + ' bytes)'],
          ['Ngày chỉnh sửa', item.modified || '—']
        ];
        var box = byId('props-body');
        box.innerHTML = '';
        rows.forEach(function(pair) {
          var row = document.createElement('div');
          row.className = 'prop-row';
          var k = document.createElement('span'); k.className = 'prop-key'; k.textContent = pair[0];
          var v = document.createElement('span'); v.className = 'prop-val'; v.textContent = pair[1];
          row.appendChild(k); row.appendChild(v); box.appendChild(row);
        });
        byId('props-overlay').style.display = 'flex';
      }
      function closeProps() { byId('props-overlay').style.display = 'none'; }

      function previewFile(path) {
        var name = path.split(bs()).pop();
        if (name.indexOf('/') >= 0) { name = name.split('/').pop(); }
        var ext = name.split('.').pop().toLowerCase();
        var url = '/api/preview?path=' + encodeURIComponent(path);
        var body = byId('preview-body');
        byId('preview-title').textContent = name;
        body.innerHTML = '';
        byId('preview-overlay').style.display = 'flex';
        if (['png','jpg','jpeg','gif','webp','bmp','svg'].indexOf(ext) >= 0) {
          var img = document.createElement('img'); img.src = url; body.appendChild(img);
        } else if (['mp4','webm','mkv','avi','mov'].indexOf(ext) >= 0) {
          var video = document.createElement('video');
          video.src = url;
          video.controls = true;
          video.autoplay = true;
          video.playsInline = true;
          video.preload = 'auto';
          body.appendChild(video);
          startPlayback(video, name);
        } else if (['mp3','wav','flac','m4a','ogg'].indexOf(ext) >= 0) {
          var audio = document.createElement('audio');
          audio.src = url;
          audio.controls = true;
          audio.autoplay = true;
          audio.preload = 'auto';
          body.appendChild(audio);
          startPlayback(audio, name);
        } else if (ext === 'pdf') {
          var frame = document.createElement('iframe'); frame.src = url; body.appendChild(frame);
        } else {
          fetch(url).then(function(r) { return r.text(); }).then(function(text) {
            var pre = document.createElement('pre'); pre.textContent = text.slice(0, 200000); body.appendChild(pre);
          });
        }
      }

      function startPlayback(media, name) {
        function attempt(muted) {
          var result;
          try {
            media.muted = muted;
            result = media.play();
          } catch (e) { result = Promise.reject(e); }
          if (result && typeof result.then === 'function') {
            result.then(function() {
              if (muted) { toast('Trình duyệt chặn tự phát có tiếng - đã phát nhỏ tiếng.'); }
            }).catch(function() {
              if (!muted) { attempt(true); }
              else { toast('Nhấn nút Play để phát ' + name); }
            });
          }
        }
        attempt(false);
      }

      function doPreview() {
        if (selected.size !== 1) { toast('Chọn đúng 1 file để xem.'); return; }
        var path = Array.from(selected)[0];
        var item = itemByPath[path];
        if (item && isAudioName(item.name)) { playTrack(item); return; }
        previewFile(path);
      }
      function closePreview() {
        var body = byId('preview-body');
        var media = body.querySelectorAll('video, audio');
        for (var i = 0; i < media.length; i++) {
          try { media[i].pause(); media[i].removeAttribute('src'); } catch (e) {}
        }
        byId('preview-overlay').style.display = 'none';
        body.innerHTML = '';
      }

      document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape') {
          closePreview(); closeProps(); clearSelection();
          var side = byId('sidebar');
          if (side) { side.classList.remove('open'); }
          return;
        }
        if (activeTab !== 'file' && activeTab !== 'media') { return; }
        var t = e.target.tagName;
        if (t === 'INPUT' || t === 'TEXTAREA') { return; }
        var k = e.key.toLowerCase();
        if (e.ctrlKey || e.metaKey) {
          if (e.shiftKey && k === 'n') { e.preventDefault(); doNewFolder(); }
          else if (k === 'c') { e.preventDefault(); doCopy(); }
          else if (k === 'x') { e.preventDefault(); doCut(); }
          else if (k === 'v') { e.preventDefault(); doPaste(); }
          else if (k === 'a') { e.preventDefault(); selectAll(); }
        } else if (k === 'delete') { e.preventDefault(); doDelete(); }
        else if (k === 'f2') { e.preventDefault(); doRename(); }
        else if (k === 'backspace') { e.preventDefault(); goBack(); }
        else if (k === 'arrowup' && e.altKey) { e.preventDefault(); goUp(); }
        else if (k === 'f5') { e.preventDefault(); navigate(currentPath, false); }
        else if (k === 'enter') {
          var p = Array.from(selected)[0];
          if (p && itemByPath[p]) { openItem(itemByPath[p]); }
        }
      });

      var replyId = '';

      function esc(v) {
        return String(v == null ? '' : v)
          .replace(/&/g, '&amp;').replace(/</g, '&lt;')
          .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
      }

      function updateUnread(n) {
        var b = byId('msg-unread');
        b.textContent = n;
        b.style.display = n > 0 ? '' : 'none';
      }

      function extOf(name) {
        var p = String(name || '').split('.');
        return p.length > 1 ? p[p.length - 1].toLowerCase() : '';
      }

      function messageHtml(m) {
        var mine = (m.sender === 'desktop' || m.sender === 'B');
        var who = mine ? 'B' : 'A';
        var likes = (m.likes || []);
        var liked = likes.indexOf('A') >= 0;
        var raw = m.text || m.attachmentName || '';
        var html = '<div class="bubble-row' + (mine ? ' mine' : '') + '" data-id="' + esc(m.id) + '" data-text="' + esc(raw) + '">';
        html += '<div class="avatar">' + who + '</div>';
        html += '<div><div class="bubble">';
        if (m.replyText) {
          html += '<div class="reply-quote">' + esc(m.replySender) + ': ' + esc(m.replyText) + '</div>';
        }
        if (m.text) { html += '<div class="bubble-text">' + esc(m.text) + '</div>'; }
        var url = m.attachmentUrl || '';
        if (url) {
          var name = m.attachmentName || 'file';
          var ext = extOf(name);
          html += '<div class="attach">';
          if (['png','jpg','jpeg','gif','webp'].indexOf(ext) >= 0) {
            html += '<img src="' + esc(url) + '" alt="' + esc(name) + '">';
          } else if (['mp4','webm'].indexOf(ext) >= 0) {
            html += '<video controls src="' + esc(url) + '"></video>';
          } else if (['mp3','m4a','wav','aac','ogg','flac'].indexOf(ext) >= 0) {
            html += '<audio controls src="' + esc(url) + '"></audio>';
          }
          html += '<a href="' + esc(url) + '" target="_blank">' + esc(name) + '</a>';
          html += '</div>';
        }
        html += '<div class="msg-actions">';
        html += '<button data-act="like" class="' + (liked ? 'liked' : '') + '">' + (liked ? '❤️' : '🤍') + (likes.length ? ' ' + likes.length : '') + '</button>';
        html += '<button data-act="reply">↩️ Trả lời</button>';
        html += '</div></div>';
        html += '<div class="msg-meta">' + esc(m.sender) + ' • ' + esc(m.time) + '</div></div>';
        html += '</div>';
        return html;
      }

      byId('chat-list').addEventListener('click', function(e) {
        var btn = e.target.closest('button[data-act]');
        if (!btn) return;
        var row = btn.closest('.bubble-row');
        if (!row) return;
        var id = row.getAttribute('data-id');
        if (btn.getAttribute('data-act') === 'like') { toggleLike(id); }
        else { setReply(id, row.getAttribute('data-text') || ''); }
      });

      function setReply(id, text) {
        replyId = id;
        byId('reply-label').textContent = 'Đang trả lời: ' + text;
        byId('reply-bar').classList.add('show');
      }

      function cancelReply() {
        replyId = '';
        byId('reply-bar').classList.remove('show');
      }

      function toggleLike(id) {
        apiPost('/api/messages/react', { id: id, sender: 'A' }).then(function(d) {
          if (d.success) { loadMessages(); }
          else { toast('Lỗi like: ' + (d.error || 'Không rõ')); }
        });
      }

      function loadMessages() {
        fetch('/api/messages').then(function(r) { return r.json(); }).then(function(d) {
          var box = byId('chat-list');
          box.innerHTML = (d.items || []).map(messageHtml).join('');
          box.scrollTop = box.scrollHeight;
          fetch('/api/status').then(function(r) { return r.json(); }).then(function(s) {
            updateUnread(s.unreadMessages || 0);
          });
        });
      }

      function sendMessage() {
        var input = byId('chat-input');
        var text = input.value.trim();
        if (!text) { return; }
        apiPost('/api/messages', { text: text, sender: 'phone', replyTo: replyId }).then(function(d) {
          if (d.success) { input.value = ''; cancelReply(); loadMessages(); }
          else { toast('Lỗi gửi tin nhắn: ' + (d.error || 'Không rõ')); }
        });
      }

      function sendAttachment(input) {
        var f = input.files && input.files[0];
        if (!f) return;
        var qs = 'name=' + encodeURIComponent(f.name) + '&sender=phone' +
          '&text=' + encodeURIComponent(f.name) + '&replyTo=' + encodeURIComponent(replyId);
        fetch('/api/messages/file?' + qs, { method: 'POST', body: f })
          .then(function(r) { return r.json(); })
          .then(function(d) {
            if (d.success) { input.value = ''; cancelReply(); loadMessages(); }
            else { toast('Lỗi gửi file: ' + (d.error || 'Không rõ')); }
          });
      }

      function toggleClipboard() {
        byId('clipboard-panel').classList.toggle('show');
        clipboardGet();
      }

      function clipboardGet() {
        fetch('/api/clipboard').then(function(r) { return r.json(); }).then(function(d) {
          byId('clipboard-text').value = d.content || '';
        });
      }

      function clipboardPut() {
        apiPost('/api/clipboard', { content: byId('clipboard-text').value }).then(function(d) {
          if (d.success) { toast('Đã gửi clipboard lên PC'); }
        });
      }

      function clipboardCopy() {
        var t = byId('clipboard-text');
        t.select();
        if (navigator.clipboard) {
          navigator.clipboard.writeText(t.value).then(function() { toast('Đã copy'); }).catch(function() {});
        }
      }

      function loadSystem() {
        fetch('/api/system').then(function(r) { return r.json(); }).then(function(d) {
          var box = byId('system-list');
          box.innerHTML = '';
          var rows = [
            ['Hostname', d.hostname], ['Hệ điều hành', d.os + ' ' + d.osVersion],
            ['IP LAN', d.localIp], ['CPU', d.cpuCount + ' luồng'],
            ['HTTP requests', d.httpHits], ['FTP clients', d.ftpClients],
            ['FTP', d.servers.ftp ? 'đang chạy' : 'đã tắt'],
            ['HTTP', d.servers.http ? 'đang chạy' : 'đã tắt'],
            ['PC Link', d.servers.pclink ? 'đang chạy' : 'đã tắt'],
            ['Uptime', d.uptimeSeconds + ' giây']
          ];
          rows.forEach(function(pair) {
            var row = document.createElement('div'); row.className = 'sys-row';
            var k = document.createElement('span'); k.className = 'sys-key'; k.textContent = pair[0];
            var v = document.createElement('span'); v.textContent = pair[1];
            row.appendChild(k); row.appendChild(v); box.appendChild(row);
          });
        });
      }

      function isAudioName(filename) {
        var ext = filename.split('.').pop().toLowerCase();
        return ['mp3','m4a','flac','wav','aac','ogg','wma'].indexOf(ext) >= 0;
      }

      function isThumbnailable(filename) {
        var ext = filename.split('.').pop().toLowerCase();
        return ['jpg','jpeg','png','gif','webp','bmp',
          'mp4','mkv','avi','mov','webm','wmv','flv',
          'mp3','m4a','flac','wav','aac','ogg','wma'].indexOf(ext) >= 0;
      }

      function getFileIcon(filename) {
        var ext = filename.split('.').pop().toLowerCase();
        if (['jpg','jpeg','png','gif','webp','bmp','svg'].indexOf(ext) >= 0) return '🖼️';
        if (['mp4','mkv','avi','mov','webm'].indexOf(ext) >= 0) return '🎬';
        if (['mp3','wav','flac','m4a'].indexOf(ext) >= 0) return '🎵';
        if (['zip','rar','7z','tar'].indexOf(ext) >= 0) return '📦';
        if (['apk'].indexOf(ext) >= 0) return '📱';
        return '📄';
      }

      function formatSize(bytes) {
        if (!bytes || bytes < 0) { return '0 B'; }
        var k = 1024;
        var sizes = ['B','KB','MB','GB','TB'];
        var i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
      }

      setInterval(function() { if (activeTab === 'chat') { loadMessages(); } }, 3000);

      setView('grid');
      loadDrives();
      navigate('C:/');
      fetch('/api/status').then(function(r) { return r.json(); }).then(function(s) {
        updateUnread(s.unreadMessages || 0);
      });
    </script>
  </body>
  </html>
  ''';
}
