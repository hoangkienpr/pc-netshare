# PC NetShare

Công cụ chia sẻ file và điều khiển hai chiều qua mạng LAN. Gồm 2 tiến trình:

- **Backend** (`bin/main.dart`): Shelf server + FTP + SMB Server + File Explorer web, lưu cấu hình trên đĩa.
- **Dashboard Flutter** (`lib/main.dart`): giao diện quản lý, client và đồng bộ nội dung.

Mọi dữ liệu hiển thị đều lấy từ backend thật (không còn dữ liệu giả): IP LAN, cổng,
số client/request, ổ đĩa, danh sách file, lịch sử kết nối, clipboard, tin nhắn và
kết quả quét mạng.

## Gói app

- `build_exe.bat` tạo **2 bản**:
  - `dist\PC_NetShare\`: exe đơn (backend) + dashboard chạy trong cửa sổ Edge app-mode.
  - `dist\PC_NetShare_Desktop\`: app Windows native (`PC NetShare.exe`, icon/taskbar riêng)
    + backend `pc_netshare.exe` đi kèm. App desktop **tự khởi động backend** khi mở.
- Build bản desktop cần quyền Admin (Flutter dùng symlink cho plugin) hoặc bật
  Developer Mode. Chạy `build_admin.bat` dưới quyền Admin để build cả 2 bản;
  `build_exe.bat` đã set `BUILD_WINDOWS_DESKTOP=1`. Nếu build desktop lỗi thì vẫn
  có bản exe đơn.
- Bản desktop dùng icon riêng `windows\runner\resources\app_icon.ico` và tự khởi
  động `pc_netshare_backend.exe` đi kèm (không mở cửa sổ Edge cho dashboard).

## Chạy backend

```bash
dart run bin/main.dart
```

Mặc định backend lắng nghe cổng `8080`. Có thể đổi bằng biến môi trường:

```powershell
$env:PC_NETSHARE_PORT = '18080'
$env:PC_NETSHARE_NO_BROWSER = '1'   # không tự mở Edge/Chrome
$env:PC_NETSHARE_SHOW_CONSOLE = '1' # hiện lại cửa sổ terminal (mặc định tự ẩn)
dart run bin/main.dart
```

Truy cập:

- `http://localhost:8080` → giao diện dashboard web (Flutter build).
- `http://<IP-LAN>:8080` → File Explorer / Portal dùng trên điện thoại.
- `\\<IP-LAN>\PCNetShare` → SMB Server (cổng 445, cần chạy app với quyền Admin).

> Máy có thể có nhiều IP LAN (vd: `192.168.11.193` Ethernet và `192.168.1.4` WiFi).
> Dashboard hiển thị tất cả tại dòng `LAN: ...` và có các chip **IP cho điện thoại (URL/QR)** — bấm vào IP WiFi để mọi URL/mã QR dùng IP đó. Mặc định backend đã ưu tiên IP WiFi. Lựa chọn này được lưu lại sau khi restart.
> FTP PASV tự động trả IP **cùng subnet với client**, nên không bị lỗi "kết nối được nhưng không đọc được file".
> Dải cổng dữ liệu FTP là `2122-2140`. Nếu Windows Firewall bật, chạy exe bằng **Run as administrator**
> để backend tự thêm rule (hoặc mở thủ công 2121 và 2122-2140).

## Chạy dashboard Flutter

```bash
flutter run -d windows
```

Mặc định dashboard gọi `http://localhost:8080`. Nếu backend ở máy khác:

```bash
flutter run -d windows --dart-define=PC_NETSHARE_BACKEND=http://192.168.1.10:8080
```

## Screen Cast Receiver (DLNA / UPnP + Chromecast)

Backend tự quảng bá máy tính trên LAN như một **DLNA/UPnP MediaRenderer** và một
**Chromecast receiver** ngay khi HTTP server khởi động (xem tab **Screen Cast**
trên dashboard để theo dõi trạng thái).

| Cổng | Giao thức | Endpoint / vai trò |
|---|---|---|
| UDP 1900 | SSDP | M-SEARCH trả lời đủ target: `upnp:rootdevice`, UUID, `MediaRenderer:1`, `AVTransport:1`, `RenderingControl:1`, `urn:dial-multiscreen-org:service:dial:1` (kèm `APPLICATION-URL`). Định kỳ gửi `NOTIFY ssdp:alive` cho từng interface mạng. |
| UDP 5353 | mDNS / DNS-SD | Trả lời PTR/SRV/TXT/A cho `_googlecast._tcp.local` → Chrome / Google Home / app Cast thấy thiết bị `PC NetShare`. |
| HTTP (8080) | DIAL | `/dial`, `/dial/apps`, `/dial/apps/<app>` (GET/POST/DELETE) để liệt kê và khởi chạy app (YouTube, Netflix, Browser...). |
| HTTP (8080) | UPnP SOAP | `/description.xml`, `/avtransport.xml`, `/renderingcontrol.xml`, `/avtransport/control`, `/renderingcontrol/control`, chấp nhận SUBSCRIBE. |
| TCP 8008 | CastV2 WebSocket | Bắt tay CONNECT/PING, trả `RECEIVER_STATUS`, nhận `LAUNCH`/`STOP`/`GET_APP_AVAILABILITY` (dùng cho test/local). |
| TCP 8009 | CastV2 TLS (chuẩn Chromecast) | Protobuf đóng khung 4-byte big-endian trên `SecureSocket`, chứng chỉ self-signed trong `assets/cast_*.pem`. Đây là cổng HK-Super `dart_cast` và mDNS SRV quảng bá. |

Cách dùng:

1. Điện thoại/TV cùng mạng LAN. Với **Chromecast**: mở Chrome → `⋮` →
   **Cast, save, and share** → **Cast tab/screen** → chọn **PC NetShare Receiver**.
   Với **DLNA**: mở app điều khiển DLNA (BubbleUPnP, Web Video Caster...) →
   chọn **PC NetShare Receiver** rồi đẩy link media.
2. Media nhận được phát **ngay trong tab Screen Cast của dashboard** (player nhúng
   `media_kit`, tự đổi bài và tự phát; nhấn nút loa để bật tiếng). Card "Khám phá"
   cho biết nhanh 3 dịch vụ SSDP/mDNS/CastV2 đã sẵn sàng chưa. Dashboard gửi
   heartbeat nên backend **không mở cửa sổ Edge player riêng** nữa.

Cấu hình:

```powershell
$env:PC_NETSHARE_CAST_PORT = '18008'  # đổi cổng CastV2 (mặc định 8008)
$env:PC_NETSHARE_NO_CAST = '1'        # tắt hẳn DIAL/mDNS/CastV2, chỉ còn DLNA
```

Kiểm tra nhanh từ máy khác (hoặc chính máy này):

```bash
dart run tool/cast_discovery_check.dart 8080 8008
```

> Nếu thiết bị khác vẫn không thấy: kiểm tra cùng subnet (tắt AP isolation /
> guest WiFi), mở Firewall cho **UDP 1900**, **UDP 5353**, **TCP 8009** (CastV2
> TLS) và cổng HTTP 8080. Backend tự thêm rule bằng `netsh` khi chạy quyền Admin; chạy
> `build_admin.bat` / "Run as administrator" nếu chưa có rule. Máy có nhiều card
> mạng (WiFi + Ethernet) vẫn hoạt động: mỗi interface có socket SSDP/mDNS riêng
> và `LOCATION` trả về IP cùng subnet với thiết bị gửi yêu cầu.

> **Giới hạn:** CastV2 ở mức receiver điều khiển (connect/status/launch URL) và
> mở media bằng Edge/Chrome. Chiếu màn hình pixel-perfect của Google Cast
> (Mirroring/WebRTC) không được triển khai.

## Media Download

Tab **Media Download** trên sidebar (ngay dưới Screen Cast): dán link video →
**Giải mã** → chọn chất lượng HD/SD, thư mục lưu → **Tải xuống**.

| Endpoint | Mô tả |
|---|---|
| `POST /api/social/resolve` | `{url}` → tiêu đề, nguồn, thumbnail, URL HD/SD. |
| `POST /api/social/download` | `{url, directUrl, title, ext, quality, saveDir}` → đưa vào hàng đợi tải, trả `taskId`. Kết quả resolve có `formats[]` (nhãn như `1080p`, `MP3 · audio (136 kbps)`, `Âm thanh m4a`) để chọn chất lượng/định dạng. |
| `GET /api/http/tasks` | Tiến độ các tác vụ (dùng chung với HTTP Client). |
| `POST /api/http/download/pause\|resume\|cancel` | Điều khiển tác vụ. |

Nguồn hỗ trợ:
- **TikTok / Douyin**: TikWM API, fallback scrape trang share.
- **Facebook / fb.watch**: fdown API, fallback scrape `hd_src` / `og:video`.
- **YouTube**: Innertube player API (nhiều client dự phòng, self-signed không cần).
- **Suno (suno.com / suno.ai / CDN)**: bóc `media_urls` / `audio_url` trong HTML,
  fallback đoán `cdn1.suno.ai/<id>.mp3`. Hỗ trợ cả link audio trực tiếp.
  Audio CloudFront của Suno bị mã hoá AES-CTR: backend tự xin khoá
  `/api/mango/rights`, giải mã rồi dùng ffmpeg-static convert sang **MP3**.
- **Instagram / X / Reddit / trang khác**: best-effort qua thẻ `og:video` /
  JSON-LD `contentUrl` / URL `.mp4` trong HTML.

YouTube: ưu tiên **itag 18/22 (progressive merged)** vì các itag adaptive
(136/398...) bị YouTube chặn sau ~8MB. Stream adaptive được tải tuần tự từng
chunk 4MB, tự xin URL mới khi bị "đốt", dùng đúng User-Agent của client đã ký
URL, bỏ HEAD và `X-Goog-Visitor-Id` lúc tải. Facebook thử thêm trang
`facebook.com/plugins/video.php` và nhiều mẫu `playable_url` khi scrape.

> Giới hạn: các trang yêu cầu đăng nhập hoặc nhúng JS phức tạp có thể không
> giải mã được. Riêng **TikTok**: CDN (Akamai) có thể chặn thẳng IP mạng của bạn
> (trả "Access Denied" cho cả playAddr/downloadAddr). Khi đó đặt
> `PC_NETSHARE_HTTP_PROXY=host:port` để định tuyến lượt tải qua proxy/VPN. YouTube đôi khi trả format adaptive (video hoặc audio riêng,
> thường là `.webm`) thay vì progressive có tiếng — khi đó file tải về có thể
> không có âm thanh. Tool báo rõ phần mở rộng trong kết quả giải mã.

## Media Tool

Tab **Media Tool**: chọn file → chọn phép xử lý → **Xử lý**. Chạy bằng ffmpeg-static
có sẵn trên máy, có thanh tiến độ và nút hủy.

| Phép | Lệnh ffmpeg |
|---|---|
| Nén video (H.264) | `-c:v libx264 -crf <23/28/32> -preset veryfast -c:a aac` |
| Đổi sang MP3 | `-vn -codec:a libmp3lame -qscale:a 2` |
| Đổi sang MP4 | `-c:v libx264 -crf 23 -c:a aac` |
| Đổi độ phân giải | `-vf scale=-2:<480/720/1080>` |
| Cắt đoạn | `-ss <start> -to <end> -c copy` |
| Tách audio (M4A) | `-vn -c:a aac -b:a 192k` |

Endpoint: `POST /api/media/convert/start`, `GET /api/media/convert/tasks`,
`POST /api/media/convert/cancel`.

## Media Server (DLNA)

Tab **Media Server**: quảng bá PC như một **DLNA MediaServer (ContentDirectory:1)**
để TV / BubbleUPnP / VLC duyệt và phát kho media của PC (chiều ngược của Screen Cast).

- SSDP quảng bá `MediaServer:1` + `ContentDirectory:1` (UUID riêng, không đụng receiver).
- `GET /mediaserver.xml` (device description), `GET /mediaserver/scpd.xml`.
- `POST /mediaserver/control` nhận `Browse` → trả DIDL-Lite; `res` trỏ tới
  `/api/preview?path=...` (stream inline, có Range).
- Thư mục gốc = thư mục chia sẻ HTTP hiện tại; `ObjectID=0` là gốc.
- `GET /api/mediaserver/status` cho tab hiển thị trạng thái + số lượt browse.

## Tính năng thật

| Tính năng | Triển khai |
|---|---|
| FTP Server | Server FTP thật (`lib/server/ftp_server.dart`): PASV/EPSV + PORT/EPRT (tự chọn IP cùng subnet client, dải cổng 2122-2140), LIST chuẩn Unix + MLSD, RETR, STOR, CWD, MKD, DELE, SIZE, MDTM, ABOR; idle timeout 5 phút, dọn socket, stream file, retry bind, đếm client thật. Có thể đặt **user/pass** trong Cài đặt FTP (mặc định anonymous) |
| HTTP Server | Phục vụ file/portal, đếm request thật. Tắt sẽ chặn `/api/files`, `/api/upload`, `/download` |
| SMB Server | Thay PC Link: chia sẻ thư mục thật qua Windows `net share`, tên share `PCNetShare`, cổng 445. Có nút "Chạy lại với quyền Admin" trong Cài đặt vì `net share` cần quyền nâng cao |
| Quét LAN | Quét thật subnet `/24` bằng TCP connect tới các cổng dịch vụ |
| HTTP/FTP/SMB Client nâng cao | Breadcrumb click được + bookmark thư mục + ô tìm kiếm theo tên; nút **Tải lên** file local vào server từ xa; right-click **Đổi tên / Xoá / Tạo thư mục**; tốc độ + ETA trên hàng đợi; HTTP có **Tạm dừng / Tải tiếp** (Range + `.part`) |
| Mini-player | Cửa sổ player app-mode có nút bài trước/tiếp, danh sách phát và tự sang bài kế khi kết thúc |
| System tray (app desktop) | Nút X ẩn app xuống khay, click icon để mở lại, menu Thoát (đóng cả backend đi kèm) |
| ADB WiFi tool | Tab **ADB WiFi** (giao diện gọn, hiện đại): **card Kết nối** đặt ở trên cùng gộp connect WiFi / ghép đôi / quét thiết bị / điều khiển adb server trong một chỗ. Nút **Quét thiết bị WiFi** (mDNS + quét cổng 5555) liệt kê điện thoại đang bật Wireless debugging thành các chip `IP:port` — nhấn chip để kết nối. **Device Card** là nơi duy nhất chứa thông tin thiết bị: model • Android/SDK • pin • serial, **dropdown chọn thiết bị** (khi có nhiều máy) và **nút Ngắt kết nối** nằm ngay trong card. Trang công cụ gồm: thanh **Thao tác nhanh** dạng chip gọn (chụp ảnh, Night, cài APK, script .sh, Light), **Album ảnh chụp màn hình**, ô **Tham số lệnh ($V)** thay cho "giá trị dùng chung", và **10 tab tool xếp ngang dạng segmented**: 1 **Remote** (bố cục 5 cột × 8 hàng đúng như bảng điều khiển: wifi/data, thông báo, cuộn/vuốt, up/left/ok/right/down, sleep/recent/home/back/wake, tap/gõ chữ/key code/mở url/power — **không kẻ đường lưới**, nút nền màu bo góc; panel **SCREEN** bên phải hiển thị ảnh chụp màn hình thật từ `/api/adb/screenshot`, có nút làm mới), 2 **App** (lưới app thật từ `pm list packages -3`, **icon thật lấy từ APK** qua `pm path` + `unzip`/`aapt2` có cache đĩa, lọc/sắp xếp A→Z, **chế độ chọn nhiều app** để gỡ/tắt/dừng/xoá dữ liệu hàng loạt, menu: mở app, thông tin, dừng, xoá dữ liệu, tắt/bật, phiên bản, **quyền app** (bật/tắt runtime permission), **xuất APK**, copy package, gỡ cài đặt), 3 Tinh chỉnh hệ thống, 4 File/log/chẩn đoán (trình duyệt thư mục tree, đọc log, **Live Log 3s** + ô lọc), 5 Scrcpy/audio, 6 **SystemUI** (theme Dark/Night-light, DPI 320…480 + tuỳ ý, font scale, size, statusbar, immersive/gesture/animation/touches), 7 Pin/hiệu năng/nền, 8 Mạng/DNS/Proxy/forward-reverse, 9 **Debloat** (quét app China theo ROM Xiaomi/Huawei/OPPO/vivo/Transsion, chọn từng app rồi gỡ thật bằng `pm uninstall -k --user 0`; fix thông báo/DND, locale vi-VN, mạng & VoLTE), 10 ADB Shell. Cột phải là **2 cột kết quả** (Kết quả lệnh + Log) có cuộn. Tất cả chạy lệnh thật qua `/api/adb/*` |
| Lịch sử | Lưu trong `%APPDATA%\PCNetShare\config.json`, cập nhật khi kết nối thành công |
| Clipboard | GET/POST `/api/clipboard`, đồng bộ tự động mỗi 5s, đọc/ghi clipboard hệ thống |
| Tin nhắn | Chat kiểu iMessage: **A (trái) = điện thoại, B (phải) = PC**, bubble + avatar, tự cuộn xuống. **Trả lời từng tin** (quote), **like** ❤️, badge **số tin chưa đọc** trên thanh điều hướng (tự reset khi mở tab), đính kèm file + xem ngay ảnh/thumbnail video-nhạc. **Clipboard đã gộp vào tab Tin nhắn** (nút 📋 trên header) |
| Ổ đĩa | `/api/drives` liệt kê các ổ thực còn tồn tại |
| File Explorer trên web | Giao diện giống Windows Explorer: cây thư mục trái, breadcrumb + thanh địa chỉ, Back/Forward/Up, grid/list, sort cột, chọn Ctrl/Shift, kéo thả, phím tắt (Ctrl+C/X/V, Delete, F2, Ctrl+A, Backspace), menu ngữ cảnh, New folder, Properties |
| Thư viện Ảnh/Nhạc/Video | 3 tab quét thật toàn ổ đĩa (Pictures/Music/Videos/Downloads + D:\...), không phải lọc trong thư mục hiện tại; double-click tự phát nhạc/video |
| Thumbnail | Ảnh/video lấy khung thật, nhạc lấy album cover (ID3 APIC hoặc ffmpeg) qua `/api/thumb`, có cache và lazy-load, fallback icon nếu lỗi |
| Trình phát nhạc | Bottom bar cố định: cover, tên bài, Play/Pause, bài trước/tiếp, tua/time, âm lượng, mute, đóng. Phát tiếp khi đổi tab, tự sang bài tiếp |
| Giao diện điện thoại | Responsive `@media (max-width:700px)`: toolbar gọn, sidebar dạng drawer qua nút ☰, lưới nhỏ hơn, bảng bớt cột, player 2 hàng |
| Tin nhắn trên Portal | Đồng bộ tính năng với tab Tin nhắn của app: bubble trái/phải A(điện thoại)/B(PC), avatar, **trả lời từng tin** + thanh đang trả lời, **like** ❤️, đính kèm file với preview ảnh/audio/video inline, badge tin chưa đọc tự reset khi mở tab, panel **clipboard** gửi/lấy qua `/api/clipboard` |
| Thao tác file trên web | Chọn nhiều mục (checkbox hoặc right-click) → Copy / Di chuyển / Dán / Đổi tên / Xoá thật trên đĩa |
| Xem trên web | `/api/preview` xem ảnh, video, audio, PDF, text trong modal; hỗ trợ Range để tua video |
| Phát media từ app điện thoại | `/api/list` trả path dạng `/file/...`; client `GET` trực tiếp → stream inline với Content-Type đúng + HTTP Range (tua nhạc/video). Tương thích HK-Super `HttpFileSource` |
| Cấu hình | POST `/api/config` đổi port/path và khởi động lại server tương ứng |
| HTTP/FTP/SMB Client (dashboard) | Duyệt lưới, chọn nhiều, right-click, kéo-thả tải, song song có tiến độ. **Double-click media: ảnh mở inline, video/nhạc mở trong cửa sổ app-mode riêng** (`/player.html?src=...`, không tab/thanh địa chỉ, để nổi được) — vẫn stream qua `/api/stream/...`, tua được. HTTP Client có ô **User/Password** cho server điện thoại bật Basic Auth. FTP Client dùng `RETR` path tương đối (bỏ dấu `/` đầu) để tương thích server FTP điện thoại |
| FTP Client (dashboard) | Giống HTTP Client + ô **Host/User/Password**. Kết nối FTP thật (`USER/PASS/PASV/LIST/RETR`) → duyệt thư mục, chọn nhiều, right-click, kéo-thả tải, tải song song 4 luồng có tiến độ & hủy |
| SMB Client (dashboard) | Ô **Host / Thư mục-Share / Username / Password**. `net view` lấy share, `net use` gắn UNC có credentials, duyệt lưới + chọn nhiều + right-click + kéo-thả tải, 4 luồng song song có tiến độ |
| Lịch sử (dashboard) | Tab riêng lưu các kết nối HTTP/FTP/SMB thành công, đánh dấu yêu thích |

## API chính

| Method | Endpoint | Mô tả |
|---|---|---|
| GET | `/api/status` | Trạng thái thật của tất cả server + thông tin máy |
| GET | `/api/system` | Hostname, OS, CPU, uptime, số request/client |
| GET | `/api/drives` | Danh sách ổ đĩa thật |
| GET | `/api/media?type=image\|audio\|video` | Quét thư viện media thật trên các ổ |
| GET | `/api/thumb?path=...&size=240` | Thumbnail ảnh/khung video/album cover (JPEG) |
| POST | `/api/server/toggle` | `{server, start}` bật/tắt server thật |
| POST | `/api/app/elevate` | khởi động lại exe với quyền Admin (cần cho SMB Server) |
| GET | `/api/ftp/preview?sessionId=&path=` / `/api/smb/preview?...` | stream file từ xa (inline, có Range) |
| POST | `/api/media/open-window` | dashboard dùng: nhận `streamUrl`/`name` → mở cửa sổ app-mode `/player.html?src=...` phát stream |
| GET | `/player.html?src=&title=` | trang player tối giản (thẻ `<video>` native) dùng trong cửa sổ app-mode |
| POST | `/api/media/open-url` | endpoint cũ (dashboard không dùng nữa): nhận `streamUrl` thì mở URL trong trình duyệt, nếu không thì tải temp rồi mở app |
| GET | `/api/stream/http?url=&user=&password=` / `/api/stream/ftp?...` / `/api/stream/smb?...` | proxy stream cho trình phát: phát ngay, vừa phát vừa tải, hỗ trợ Range để tua |
| POST | `/api/config` | `{server, port, path}` đổi cấu hình và áp dụng |
| POST | `/api/ftp/credentials` | `{enabled, user, password}` bật/tắt và đổi tài khoản FTP |
| POST | `/api/ftp/connect` | `{host, port, user, password}` kết nối FTP từ xa (trả `sessionId`) |
| POST | `/api/ftp/list` | `{sessionId, path}` danh sách file FTP từ xa |
| POST | `/api/ftp/download/start` | `{sessionId, path, name, saveDir}` tải song song |
| GET | `/api/ftp/tasks` / `POST /api/ftp/download/cancel` | tiến độ / hủy tác vụ FTP |
| POST | `/api/ftp/disconnect` | đóng phiên FTP |
| POST | `/api/smb/shares` | `{host, user, password}` liệt kê share (`net view`) |
| POST | `/api/smb/connect` | `{host, share, user, password}` gắn share (`net use`) |
| POST | `/api/smb/list` | `{sessionId, path}` danh sách file SMB |
| POST | `/api/smb/download/start` | `{sessionId, path, name, saveDir}` tải song song |
| GET | `/api/smb/tasks` / `POST /api/smb/download/cancel` | tiến độ / hủy tác vụ SMB |
| POST | `/api/smb/disconnect` | đóng phiên SMB |
| POST | `/api/preferred-ip` | `{ip}` chọn IP dùng cho URL/QR |
| POST | `/api/client/connect` | `{address, protocol}` thử TCP connect thật |
| POST | `/api/http/probe` | `{url}` kiểm tra server HTTP từ xa thật |
| POST | `/api/http/list` | `{url, path}` liệt kê file từ server HTTP từ xa (`/api/list` hoặc HTML index) |
| POST | `/api/http/download` | `{url, saveDir}` tải file từ xa về thư mục chỉ định |
| POST | `/api/http/download/start` | `{url, saveDir}` bắt đầu tác vụ tải bất đồng bộ (trả `taskId`) |
| GET | `/api/http/tasks` | tiến độ tất cả tác vụ (`downloaded/total/status/path`) |
| POST | `/api/http/download/cancel` | `{taskId}` hủy tác vụ đang tải |
| GET | `/api/scan?protocol=HTTP\|FTP\|SMB\|ALL` | Quét LAN thật |
| GET/POST | `/api/history` | Lịch sử kết nối |
| GET/POST | `/api/clipboard` | Clipboard đồng bộ |
| GET/POST | `/api/messages` | Tin nhắn PC Link |
| POST | `/api/messages/file?name=...&text=...&sender=...` | Gửi tin nhắn kèm file (body = raw bytes) |
| GET | `/api/messages/file?name=...` | Xem file đính kèm inline (Content-Type + Range) |
| POST | `/api/messages/open` | Mở file đính kèm bằng app mặc định Windows |
| POST | `/api/messages/react` | `{id, sender}` like/bỏ like tin nhắn |
| POST | `/api/messages/read` | đánh dấu đã đọc, reset badge chưa đọc |
| POST | `/api/messages` (body `replyTo`) / `/api/messages/file?replyTo=` | trả lời tin nhắn cụ thể |
| GET | `/api/files?path=...` | Danh sách file thật |
| POST | `/api/upload?path=...&name=...` | Upload file thật |
| POST | `/api/files/copy` / `/api/files/move` | `{sources:[...], destination}` sao chép / di chuyển thật |
| POST | `/api/files/delete` / `/api/files/rename` | `{paths:[...]}` / `{path, name}` |
| POST | `/api/files/mkdir` | `{path, name}` tạo thư mục (tự trùng tên thành `(1)`) |
| GET | `/api/preview?path=...` | Xem inline (có Range cho video/audio) |
| GET | `/file/<virtual-path>` | Stream file cho client mobile (Content-Type + Range); path lấy từ `/api/list` |
| GET | `/download?path=...` | Tải file thật |
