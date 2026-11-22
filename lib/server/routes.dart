import 'logger.dart';
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:shelf/shelf.dart' as shelf;
import 'package:shelf_router/shelf_router.dart' as shelf_router;

import 'adb_service.dart';
import 'app_state.dart';
import 'file_ops.dart';
import 'file_response.dart';
import 'ftp_client_service.dart';
import 'http_download.dart';
import 'media_library.dart';
import 'portal_ui.dart';
import 'smb_client_service.dart';
import 'thumbnail_service.dart';

String contentTypeForName(String name) {
  final ext = name.split('.').last.toLowerCase();
  const types = <String, String>{
    'mp4': 'video/mp4', 'm4v': 'video/x-m4v', 'webm': 'video/webm',
    'mkv': 'video/x-matroska', 'avi': 'video/x-msvideo', 'mov': 'video/quicktime',
    'mp3': 'audio/mpeg', 'm4a': 'audio/mp4', 'wav': 'audio/wav',
    'flac': 'audio/flac', 'aac': 'audio/aac', 'ogg': 'audio/ogg',
    'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
    'gif': 'image/gif', 'webp': 'image/webp', 'pdf': 'application/pdf',
  };
  return types[ext] ?? 'application/octet-stream';
}

/// path trả về từ /api/list đã được percent-encode, rồi client lại encode
/// lần nữa khi đưa vào query. shelf decode một lần -> cần decode thêm lần nữa
/// để lấy tên file thật (có dấu tiếng Việt, dấu cách).
String decodeRemotePath(String path) {
  try {
    return Uri.decodeComponent(path);
  } catch (_) {
    return path;
  }
}

/// Basic Auth cho server HTTP từ xa (app điện thoại có thể bật).
Map<String, String> remoteAuthHeaders(String user, String password) {
  if (user.isEmpty) return <String, String>{};
  return <String, String>{
    'authorization': 'Basic ${base64Encode(utf8.encode('$user:$password'))}',
  };
}

/// Thư mục lưu: nếu UI để trống thì dùng Downloads, tự tạo nếu thiếu.
String resolveSaveDir(String raw, AppState state) {
  var value = raw.trim();
  if (value.isEmpty) {
    value = state.status()['downloadDir']?.toString() ?? Directory.systemTemp.path;
  }
  final dir = Directory(value);
  if (!dir.existsSync()) dir.createSync(recursive: true);
  return dir.path;
}

/// Mở file bằng app mặc định Windows. Truyền path qua biến môi trường để
/// không bị hỏng khi tên file có dấu, dấu cách, &, %, [ ]...
Future<void> openWithDefaultApp(File file) async {
  final result = await Process.run(
    'powershell',
    <String>[
      '-NoProfile',
      '-NonInteractive',
      '-Command',
      // PowerShell 5.1: Start-Process không có -LiteralPath -> dùng Invoke-Item.
      r'$p = $env:PCNS_OPEN_PATH; Invoke-Item -LiteralPath $p',
    ],
    environment: <String, String>{'PCNS_OPEN_PATH': file.path},
  );
  final stderrText = (result.stderr as String?)?.trim() ?? '';
  if (result.exitCode != 0 && stderrText.isNotEmpty) {
    throw Exception(stderrText);
  }
}

/// Mở URL bằng Edge/Chrome (phát stream, không cần tải hết).
Future<void> openUrlInBrowser(String url) async {
  final candidates = <String>[
    '${Platform.environment['ProgramFiles(x86)']}\\Microsoft\\Edge\\Application\\msedge.exe',
    '${Platform.environment['ProgramFiles']}\\Microsoft\\Edge\\Application\\msedge.exe',
    '${Platform.environment['ProgramFiles']}\\Google\\Chrome\\Application\\chrome.exe',
    '${Platform.environment['ProgramFiles(x86)']}\\Google\\Chrome\\Application\\chrome.exe',
  ];
  for (final path in candidates) {
    if (File(path).existsSync()) {
      // Không dùng runInShell: cmd.exe sẽ cắt URL tại dấu '&' (query params),
      // khiến streamUrl bị truncate -> "không có phản hồi" / 550 File not found.
      await Process.run(path, <String>['--new-window', url]);
      return;
    }
  }
  throw Exception('Không tìm thấy Edge/Chrome');
}

/// Mở cửa sổ app-mode riêng (không tab, không thanh địa chỉ) để phát media.
/// Khác với openUrlInBrowser: đây là cửa sổ player tối giản, có thể để nổi.
Future<void> openAppWindow(String url, {int width = 960, int height = 640}) async {
  final candidates = <String>[
    '${Platform.environment['ProgramFiles(x86)']}\\Microsoft\\Edge\\Application\\msedge.exe',
    '${Platform.environment['ProgramFiles']}\\Microsoft\\Edge\\Application\\msedge.exe',
    '${Platform.environment['ProgramFiles']}\\Google\\Chrome\\Application\\chrome.exe',
    '${Platform.environment['ProgramFiles(x86)']}\\Google\\Chrome\\Application\\chrome.exe',
  ];
  for (final path in candidates) {
    if (File(path).existsSync()) {
      // Không dùng runInShell: '?'/'&' trong URL phải được truyền nguyên vẹn.
      await Process.run(path, <String>[
        '--app=$url',
        '--window-size=$width,$height',
      ]);
      return;
    }
  }
  throw Exception('Không tìm thấy Edge/Chrome');
}

/// Mở video bằng Edge/Chrome (trình phát mặc định của Windows hay bị thiếu).
Future<void> openVideoInBrowser(File file) async {
  try {
    await openUrlInBrowser(file.uri.toString());
  } catch (_) {
    await openWithDefaultApp(file);
  }
}

/// Tải media về file tạm bằng stream (không giới hạn kích thước, không đọc hết vào RAM).
Future<File> downloadUrlToTemp(
  String url,
  String name, {
  Map<String, String> headers = const <String, String>{},
}) async {
  final client = HttpClient();
  try {
    final request = await client.getUrl(Uri.parse(url));
    headers.forEach((key, value) => request.headers.set(key, value));
    final response = await request.close().timeout(const Duration(minutes: 5));
    if (response.statusCode != 200) {
      await response.drain();
      throw Exception('HTTP ${response.statusCode}');
    }
    final ext = name.contains('.') ? '.${name.split('.').last}' : '.bin';
    final file = File(
      '${Directory.systemTemp.path}${Platform.pathSeparator}'
      'pcnetshare_open_${DateTime.now().microsecondsSinceEpoch}$ext',
    );
    try {
      await response.pipe(file.openWrite());
    } catch (_) {
      if (file.existsSync()) file.deleteSync();
      rethrow;
    }
    return file;
  } finally {
    client.close();
  }
}

class ServerRoutes {
  static shelf.Handler getHandler(AppState state) {
    final router = shelf_router.Router();
    final downloads = HttpDownloadManager();
    final ftpClient = FtpClientService();
    final smbClient = SmbClientService();
    final adb = AdbService();

    shelf.Response json(Map<String, dynamic> data, [int status = 200]) {
      return shelf.Response(
        status,
        body: jsonEncode(data),
        headers: <String, String>{
          'content-type': 'application/json; charset=utf-8',
          'access-control-allow-origin': '*',
        },
      );
    }

    Future<Map<String, dynamic>> body(shelf.Request request) async {
      try {
        final decoded = jsonDecode(await request.readAsString());
        return decoded is Map<String, dynamic> ? decoded : <String, dynamic>{};
      } catch (_) {
        return <String, dynamic>{};
      }
    }

    shelf.Response fileSharingDisabled() => json(<String, dynamic>{
          'error': 'HTTP file sharing đang tắt. Bật lại trong tab Servers.',
        }, 503);

    // ------------------------------------------------------------- status/info

    router.get('/api/status', (shelf.Request request) => json(state.status()));

    router.get('/api/system', (shelf.Request request) => json(state.systemInfo()));

    router.post('/api/ftp/credentials', (shelf.Request request) async {
      final data = await body(request);
      final result = await state.setFtpCredentials(
        enabled: data['enabled'] == true,
        user: data['user']?.toString() ?? '',
        password: data['password']?.toString() ?? '',
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.post('/api/preferred-ip', (shelf.Request request) async {
      final data = await body(request);
      final result = await state.setPreferredIp(data['ip']?.toString() ?? '');
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.get('/api/drives', (shelf.Request request) =>
        json(<String, dynamic>{'items': state.drives()}));

    router.get('/api/media', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final type = request.url.queryParameters['type'] ?? 'image';
      final items = await MediaLibrary.scan(type);
      return json(<String, dynamic>{
        'items': items,
        'type': type,
        'roots': MediaLibrary.candidateRoots(),
      });
    });

    // ---------------------------------------------------------------- ADB WiFi
    router.get('/api/adb/status', (shelf.Request request) async =>
        json(await adb.status()));

    router.post('/api/adb/connect', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.connect(
          data['host']?.toString() ?? '',
          int.tryParse(data['port']?.toString() ?? '') ?? 5555,
        ),
      );
    });

    router.post('/api/adb/pair', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.pair(
          data['host']?.toString() ?? '',
          int.tryParse(data['port']?.toString() ?? '') ?? 4444,
          data['code']?.toString() ?? '',
        ),
      );
    });

    router.post('/api/adb/disconnect', (shelf.Request request) async {
      final data = await body(request);
      return json(await adb.disconnect(data['target']?.toString() ?? ''));
    });

    router.post('/api/adb/install', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.install(
          data['serial']?.toString() ?? '',
          data['localPath']?.toString() ?? '',
        ),
      );
    });

    router.post('/api/adb/reboot', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.reboot(
          data['serial']?.toString() ?? '',
          data['mode']?.toString() ?? 'normal',
        ),
      );
    });

    router.post('/api/adb/packages', (shelf.Request request) async {
      final data = await body(request);
      return json(await adb.packages(data['serial']?.toString() ?? ''));
    });

    router.post('/api/adb/screenshot', (shelf.Request request) async {
      final data = await body(request);
      return json(await adb.screenshot(data['serial']?.toString() ?? ''));
    });

    router.post('/api/adb/shell', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.shell(
          data['serial']?.toString() ?? '',
          data['command']?.toString() ?? '',
        ),
      );
    });

    router.post('/api/adb/server', (shelf.Request request) async {
      final data = await body(request);
      return json(await adb.server(data['action']?.toString() ?? 'start'));
    });

    router.post('/api/adb/tcpip', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.tcpip(int.tryParse(data['port']?.toString() ?? '') ?? 5555),
      );
    });

    router.post('/api/adb/push', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.push(
          data['serial']?.toString() ?? '',
          data['localPath']?.toString() ?? '',
          data['remotePath']?.toString() ?? '/sdcard/Download/',
        ),
      );
    });

    router.post('/api/adb/pull', (shelf.Request request) async {
      final data = await body(request);
      final dir = resolveSaveDir(data['saveDir']?.toString() ?? '', state);
      return json(
        await adb.pull(
          data['serial']?.toString() ?? '',
          data['remotePath']?.toString() ?? '',
          dir,
        ),
      );
    });

    router.post('/api/adb/logcat', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.logcat(
          data['serial']?.toString() ?? '',
          int.tryParse(data['lines']?.toString() ?? '') ?? 200,
        ),
      );
    });

    router.post('/api/adb/screenrecord', (shelf.Request request) async {
      final data = await body(request);
      final dir = resolveSaveDir(data['saveDir']?.toString() ?? '', state);
      return json(
        await adb.screenrecord(
          data['serial']?.toString() ?? '',
          int.tryParse(data['seconds']?.toString() ?? '') ?? 10,
          dir,
        ),
      );
    });

    router.post('/api/adb/forward', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.forward(
          data['serial']?.toString() ?? '',
          data['local']?.toString() ?? '',
          data['remote']?.toString() ?? '',
        ),
      );
    });

    router.post('/api/adb/reverse', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.reverse(
          data['serial']?.toString() ?? '',
          data['remote']?.toString() ?? '',
          data['local']?.toString() ?? '',
        ),
      );
    });

    router.post('/api/adb/script', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.script(
          data['serial']?.toString() ?? '',
          data['localPath']?.toString() ?? '',
        ),
      );
    });

    router.post('/api/adb/scrcpy', (shelf.Request request) async {
      final data = await body(request);
      return json(
        await adb.scrcpy(
          data['serial']?.toString() ?? '',
          data['audio'] == true,
        ),
      );
    });

    // ---------------------------------------------------------- server control

    router.post('/api/server/toggle', (shelf.Request request) async {
      final data = await body(request);
      final result = await state.toggle(
        data['server']?.toString() ?? '',
        data['start'] == true,
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.post('/api/config', (shelf.Request request) async {
      final data = await body(request);
      final result = await state.updateConfig(
        server: data['server']?.toString() ?? '',
        port: int.tryParse(data['port']?.toString() ?? ''),
        path: data['path']?.toString(),
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    // -------------------------------------------------------------- client side

    router.post('/api/client/connect', (shelf.Request request) async {
      final data = await body(request);
      final address = data['address']?.toString() ?? '';
      final protocol = data['protocol']?.toString() ?? '';

      final cleaned = address
          .replaceAll('ftp://', '')
          .replaceAll('smb://', '')
          .replaceAll('http://', '')
          .replaceAll('https://', '');
      final parts = cleaned.split(':');
      final host = parts.first;
      final defaultPort = protocol == 'FTP'
          ? 2121
          : (protocol == 'SMB' ? 445 : 8080);
      final port = parts.length > 1
          ? (int.tryParse(parts[1]) ?? defaultPort)
          : defaultPort;

      if (host.isEmpty) {
        return json(<String, dynamic>{'success': false, 'error': 'Địa chỉ trống'});
      }

      try {
        final socket = await Socket.connect(
          host,
          port,
          timeout: const Duration(seconds: 4),
        );
        socket.destroy();
        state.recordConnection(address, protocol);
        return json(<String, dynamic>{
          'success': true,
          'message': 'Kết nối thành công tới $host:$port ($protocol)',
        });
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    String normalizeClientUrl(String raw) {
      var value = raw.trim();
      if (!value.startsWith('http://') && !value.startsWith('https://')) {
        value = 'http://$value';
      }
      while (value.endsWith('/') && value.length > 8) {
        value = value.substring(0, value.length - 1);
      }
      return value;
    }

    /// Kiểm tra server HTTP từ xa thật (không chỉ TCP connect).
    router.post('/api/http/probe', (shelf.Request request) async {
      final data = await body(request);
      final base = normalizeClientUrl(data['url']?.toString() ?? '');
      final headers = remoteAuthHeaders(
        data['user']?.toString() ?? '',
        data['password']?.toString() ?? '',
      );
      try {
        final res = await http
            .get(Uri.parse(base), headers: headers)
            .timeout(const Duration(seconds: 8));
        return json(<String, dynamic>{
          'success': res.statusCode == 200,
          'status': res.statusCode,
          'contentType': res.headers['content-type'] ?? '',
          'url': base,
        });
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    /// Liệt kê file từ server HTTP từ xa (/api/list hoặc HTML directory index).
    router.post('/api/http/list', (shelf.Request request) async {
      final data = await body(request);
      final base = normalizeClientUrl(data['url']?.toString() ?? '');
      final remotePath = data['path']?.toString() ?? '/';
      final headers = remoteAuthHeaders(
        data['user']?.toString() ?? '',
        data['password']?.toString() ?? '',
      );

      try {
        final uri = Uri.parse(
          '$base/api/list?path=${Uri.encodeComponent(remotePath)}',
        );
        final res = await http
            .get(uri, headers: headers)
            .timeout(const Duration(seconds: 10));
        if (res.statusCode == 200) {
          final decoded = jsonDecode(res.body);
          if (decoded is Map<String, dynamic>) {
            final rawItems = decoded['items'];
            final items = rawItems is List
                ? rawItems
                    .whereType<Map>()
                    .map((e) => Map<String, dynamic>.from(e))
                    .toList()
                : <Map<String, dynamic>>[];
            return json(<String, dynamic>{
              'success': true,
              'items': items,
              'currentPath': decoded['currentPath'] ?? remotePath,
              'source': 'api',
            });
          }
        }
      } catch (_) {}

      try {
        final dirPath = remotePath == '/' ? '/' : '$remotePath/';
        final res = await http
            .get(Uri.parse('$base$dirPath'), headers: headers)
            .timeout(const Duration(seconds: 10));
        if (res.statusCode == 200) {
          final items = <Map<String, dynamic>>[];
          final regex = RegExp(r'''href\s*=\s*["']([^"']+)["']''',
              caseSensitive: false);
          for (final match in regex.allMatches(res.body)) {
            var href = Uri.decodeComponent(match.group(1) ?? '');
            if (href.isEmpty ||
                href.startsWith('?') ||
                href.startsWith('#') ||
                href.startsWith('http')) {
              continue;
            }
            if (href == '../' || href == '..' || href == './' || href == '.') {
              continue;
            }
            final query = href.indexOf('?');
            if (query >= 0) href = href.substring(0, query);
            final isDir = href.endsWith('/');
            var name = isDir ? href.substring(0, href.length - 1) : href;
            if (name.startsWith('/')) {
              name = name.split('/').where((s) => s.isNotEmpty).last;
            }
            if (name.isEmpty || name.contains('/')) continue;
            final child = remotePath == '/'
                ? '/${Uri.encodeComponent(name)}'
                : '$remotePath/${Uri.encodeComponent(name)}';
            items.add(<String, dynamic>{
              'name': name,
              'path': child,
              'type': isDir ? 'dir' : 'file',
              'size': 0,
            });
          }
          return json(<String, dynamic>{
            'success': true,
            'items': items,
            'currentPath': remotePath,
            'source': 'html',
          });
        }
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
      return json(<String, dynamic>{
        'success': false,
        'error': 'Không đọc được danh sách từ $base',
      });
    });

    /// Bắt đầu tải bất đồng bộ (chạy song song, có tiến độ).
    router.post('/api/http/download/start', (shelf.Request request) async {
      final data = await body(request);
      final url = normalizeClientUrl(data['url']?.toString() ?? '');
      final saveDir = resolveSaveDir(data['saveDir']?.toString() ?? '', state);
      final dir = Directory(saveDir);
      if (saveDir.isEmpty || !dir.existsSync()) {
        return json(<String, dynamic>{
          'success': false,
          'error': 'Thư mục lưu không tồn tại: $saveDir',
        });
      }
      final taskId = downloads.start(
        url: url,
        saveDir: dir.path,
        headers: remoteAuthHeaders(
          data['user']?.toString() ?? '',
          data['password']?.toString() ?? '',
        ),
      );
      return json(<String, dynamic>{'success': true, 'taskId': taskId});
    });

    router.get('/api/http/tasks', (shelf.Request request) =>
        json(<String, dynamic>{'items': downloads.tasks}));

    router.post('/api/http/download/cancel', (shelf.Request request) async {
      final data = await body(request);
      final id = data['taskId']?.toString() ?? '';
      return json(<String, dynamic>{'success': downloads.cancel(id)});
    });

    router.post('/api/http/download/pause', (shelf.Request request) async {
      final data = await body(request);
      final id = data['taskId']?.toString() ?? '';
      return json(<String, dynamic>{'success': downloads.pause(id)});
    });

    router.post('/api/http/download/resume', (shelf.Request request) async {
      final data = await body(request);
      final id = data['taskId']?.toString() ?? '';
      return json(<String, dynamic>{'success': downloads.resume(id)});
    });

    /// Tải file từ server HTTP từ xa về thư mục chỉ định trên PC.
    router.post('/api/http/download', (shelf.Request request) async {
      final data = await body(request);
      final url = normalizeClientUrl(data['url']?.toString() ?? '');
      final saveDir = resolveSaveDir(data['saveDir']?.toString() ?? '', state);
      final dir = Directory(saveDir);
      if (saveDir.isEmpty || !dir.existsSync()) {
        return json(<String, dynamic>{
          'success': false,
          'error': 'Thư mục lưu không tồn tại: $saveDir',
        });
      }
      final client = http.Client();
      try {
        final res = await client
            .send(http.Request('GET', Uri.parse(url)))
            .timeout(const Duration(seconds: 120));
        if (res.statusCode != 200) {
          await res.stream.drain();
          return json(<String, dynamic>{
            'success': false,
            'error': 'HTTP ${res.statusCode}',
          });
        }
        var name = Uri.parse(url).pathSegments.where((s) => s.isNotEmpty).last;
        name = name.replaceAll(RegExp(r'[<>:"/\\|?*]'), '_');
        if (name.isEmpty) name = 'downloaded_file';
        final file = File('${dir.path}${Platform.pathSeparator}$name');
        await res.stream.pipe(file.openWrite());
        return json(<String, dynamic>{
          'success': true,
          'path': file.path,
          'size': await file.length(),
        });
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      } finally {
        client.close();
      }
    });

    // ------------------------------------------------------- FTP client (remote)
    router.post('/api/ftp/connect', (shelf.Request request) async {
      final data = await body(request);
      final host = data['host']?.toString().trim() ?? '';
      if (host.isEmpty) {
        return json(<String, dynamic>{'success': false, 'error': 'Host trống'});
      }
      final port = int.tryParse(data['port']?.toString() ?? '') ?? 21;
      try {
        final result = await ftpClient.connect(
          host: host,
          port: port,
          user: data['user']?.toString() ?? '',
          password: data['password']?.toString() ?? '',
        );
        return json(<String, dynamic>{'success': true, ...result});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/ftp/list', (shelf.Request request) async {
      final data = await body(request);
      try {
        final items = await ftpClient.list(
          data['sessionId']?.toString() ?? '',
          data['path']?.toString() ?? '/',
        );
        return json(<String, dynamic>{'success': true, 'items': items});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/ftp/disconnect', (shelf.Request request) async {
      final data = await body(request);
      ftpClient.disconnect(data['sessionId']?.toString() ?? '');
      return json(<String, dynamic>{'success': true});
    });

    router.post('/api/ftp/download/start', (shelf.Request request) async {
      final data = await body(request);
      final saveDir = resolveSaveDir(data['saveDir']?.toString() ?? '', state);
      final dir = Directory(saveDir);
      if (saveDir.isEmpty || !dir.existsSync()) {
        return json(<String, dynamic>{
          'success': false,
          'error': 'Thư mục lưu không tồn tại: $saveDir',
        });
      }
      final taskId = ftpClient.startDownload(
        sessionId: data['sessionId']?.toString() ?? '',
        remotePath: data['path']?.toString() ?? '',
        name: data['name']?.toString() ?? 'downloaded_file',
        saveDir: dir.path,
      );
      return json(<String, dynamic>{'success': true, 'taskId': taskId});
    });

    router.get('/api/ftp/preview', (shelf.Request request) async {
      final sessionId = request.url.queryParameters['sessionId'] ?? '';
      final remotePath = request.url.queryParameters['path'] ?? '';
      try {
        final file = await ftpClient.downloadToTemp(sessionId, remotePath);
        return serveFileInline(request, file);
      } catch (e) {
        logPrint('[FTP PREVIEW] path=$remotePath error=$e');
        return shelf.Response(500, body: e.toString());
      }
    });

    router.get('/api/ftp/tasks', (shelf.Request request) =>
        json(<String, dynamic>{'items': ftpClient.tasks}));

    router.post('/api/ftp/download/cancel', (shelf.Request request) async {
      final data = await body(request);
      return json(<String, dynamic>{
        'success': ftpClient.cancel(data['taskId']?.toString() ?? ''),
      });
    });

    // ------------------------------------------------------- SMB client (remote)
    router.post('/api/smb/shares', (shelf.Request request) async {
      final data = await body(request);
      try {
        final items = await smbClient.shares(
          host: data['host']?.toString().trim() ?? '',
          user: data['user']?.toString() ?? '',
          password: data['password']?.toString() ?? '',
        );
        return json(<String, dynamic>{'success': true, 'items': items});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/smb/connect', (shelf.Request request) async {
      final data = await body(request);
      try {
        final result = await smbClient.connect(
          host: data['host']?.toString().trim() ?? '',
          share: data['share']?.toString().trim() ?? '',
          user: data['user']?.toString() ?? '',
          password: data['password']?.toString() ?? '',
        );
        return json(<String, dynamic>{'success': true, ...result});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/smb/list', (shelf.Request request) async {
      final data = await body(request);
      try {
        final items = smbClient.list(
          data['sessionId']?.toString() ?? '',
          data['path']?.toString() ?? '/',
        );
        return json(<String, dynamic>{'success': true, 'items': items});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/smb/disconnect', (shelf.Request request) async {
      final data = await body(request);
      smbClient.disconnect(data['sessionId']?.toString() ?? '');
      return json(<String, dynamic>{'success': true});
    });

    router.post('/api/smb/download/start', (shelf.Request request) async {
      final data = await body(request);
      final saveDir = resolveSaveDir(data['saveDir']?.toString() ?? '', state);
      final dir = Directory(saveDir);
      if (saveDir.isEmpty || !dir.existsSync()) {
        return json(<String, dynamic>{
          'success': false,
          'error': 'Thư mục lưu không tồn tại: $saveDir',
        });
      }
      final taskId = smbClient.startDownload(
        sessionId: data['sessionId']?.toString() ?? '',
        remotePath: data['path']?.toString() ?? '',
        name: data['name']?.toString() ?? 'downloaded_file',
        saveDir: dir.path,
      );
      return json(<String, dynamic>{'success': true, 'taskId': taskId});
    });

    router.get('/api/smb/preview', (shelf.Request request) {
      final sessionId = request.url.queryParameters['sessionId'] ?? '';
      final remotePath = decodeRemotePath(
        request.url.queryParameters['path'] ?? '',
      );
      try {
        final file = File(smbClient.resolvePath(sessionId, remotePath));
        if (!file.existsSync()) {
          return shelf.Response.notFound('Không tìm thấy tệp');
        }
        return serveFileInline(request, file);
      } catch (e) {
        return shelf.Response(500, body: e.toString());
      }
    });

    router.get('/api/smb/tasks', (shelf.Request request) =>
        json(<String, dynamic>{'items': smbClient.tasks}));

    router.post('/api/smb/download/cancel', (shelf.Request request) async {
      final data = await body(request);
      return json(<String, dynamic>{
        'success': smbClient.cancel(data['taskId']?.toString() ?? ''),
      });
    });

    /// Khởi động lại app với quyền admin (cần cho `net share` của SMB Server).
    router.post('/api/app/elevate', (shelf.Request request) async {
      final executable = Platform.resolvedExecutable;
      if (!executable.toLowerCase().endsWith('.exe') ||
          executable.toLowerCase().contains('dartvm')) {
        return json(<String, dynamic>{
          'success': false,
          'error': 'Chỉ hoạt động khi chạy pc_netshare.exe đã compile.',
        });
      }
      try {
        await Process.run('powershell', <String>[
          '-NoProfile',
          '-Command',
          'Start-Process -FilePath "$executable" '
              '-WorkingDirectory "${Directory.current.path}" -Verb RunAs',
        ]);
        Timer(const Duration(milliseconds: 800), () => exit(0));
        return json(<String, dynamic>{
          'success': true,
          'message': 'Đang khởi động lại với quyền admin...',
        });
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.get('/api/scan', (shelf.Request request) async {
      final protocol = request.url.queryParameters['protocol'] ?? 'ALL';
      final results = await state.scanLan(protocol);
      return json(<String, dynamic>{'items': results, 'protocol': protocol});
    });

    // ------------------------------------------------------------- persistence

    router.get('/api/history', (shelf.Request request) =>
        json(<String, dynamic>{'items': state.history}));

    router.post('/api/history', (shelf.Request request) async {
      final result = await state.mutateHistory(await body(request));
      return json(result);
    });

    router.get('/api/clipboard', (shelf.Request request) => json(state.getClipboard()));

    router.post('/api/clipboard', (shelf.Request request) async {
      final data = await body(request);
      final result = await state.setClipboard(data['content']?.toString() ?? '');
      return json(result);
    });

    router.get('/api/messages', (shelf.Request request) =>
        json(<String, dynamic>{'items': state.publicMessages}));

    router.post('/api/messages', (shelf.Request request) async {
      final data = await body(request);
      final text = data['text']?.toString().trim() ?? '';
      if (text.isEmpty) {
        return json(<String, dynamic>{'success': false, 'error': 'Tin nhắn trống'});
      }
      final result = await state.addMessage(
        text,
        sender: data['sender']?.toString() ?? 'web',
        replyTo: data['replyTo']?.toString() ?? '',
      );
      return json(<String, dynamic>{'success': true, ...result});
    });

    router.post('/api/messages/react', (shelf.Request request) async {
      final data = await body(request);
      final result = await state.toggleLike(
        data['id']?.toString() ?? '',
        data['sender']?.toString() ?? 'B',
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.post('/api/messages/read', (shelf.Request request) async {
      return json(await state.markMessagesRead());
    });

    /// Gửi tin nhắn kèm file (body = raw bytes, tên/text/sender qua query).
    router.post('/api/messages/file', (shelf.Request request) async {
      final name = request.url.queryParameters['name'] ?? '';
      if (name.isEmpty) {
        return json(<String, dynamic>{'success': false, 'error': 'Thiếu tên file'});
      }
      try {
        final bytes = await request.read().expand((x) => x).toList();
        final result = await state.addAttachmentMessage(
          name: name,
          bytes: bytes,
          text: request.url.queryParameters['text'] ?? '',
          sender: request.url.queryParameters['sender'] ?? 'desktop',
          replyTo: request.url.queryParameters['replyTo'] ?? '',
        );
        return json(<String, dynamic>{'success': true, ...result});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    /// Xem/file đính kèm trong app (inline, có Range cho video/audio).
    router.get('/api/messages/file', (shelf.Request request) {
      final name = request.url.queryParameters['name'] ?? '';
      final file = state.attachmentFile(name);
      if (file == null) return shelf.Response.notFound('Không tìm thấy tệp');
      return serveFileInline(request, file);
    });

    /// Mở file đính kèm bằng ứng dụng mặc định của Windows.
    router.post('/api/messages/open', (shelf.Request request) async {
      final data = await body(request);
      final file = state.attachmentFile(data['name']?.toString() ?? '');
      if (file == null) {
        return json(<String, dynamic>{'success': false, 'error': 'Không tìm thấy tệp'});
      }
      try {
        final lower = file.path.toLowerCase();
        final isVideo = <String>[
          '.mp4', '.mkv', '.avi', '.mov', '.webm', '.flv',
        ].any(lower.endsWith);
        if (isVideo) {
          await openVideoInBrowser(file);
        } else {
          await openWithDefaultApp(file);
        }
        return json(<String, dynamic>{'success': true});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    // ------------------------------------------------------------- STREAM media
    /// Proxy stream HTTP từ xa (giữ Basic Auth + Range) cho trình phát.
    router.get('/api/stream/http', (shelf.Request request) async {
      final url = request.url.queryParameters['url'] ?? '';
      if (url.isEmpty) return shelf.Response(400, body: 'URL trống');
      final headers = remoteAuthHeaders(
        request.url.queryParameters['user'] ?? '',
        request.url.queryParameters['password'] ?? '',
      );
      final client = HttpClient();
      try {
        final upstream = await client.getUrl(Uri.parse(url));
        headers.forEach((key, value) => upstream.headers.set(key, value));
        final range = request.headers['range'];
        if (range != null) upstream.headers.set('range', range);
        final response = await upstream.close().timeout(const Duration(seconds: 30));
        final outHeaders = <String, String>{
          'content-type': response.headers.value(HttpHeaders.contentTypeHeader) ??
              contentTypeForName(url),
          'accept-ranges': 'bytes',
          'access-control-allow-origin': '*',
        };
        for (final key in <String>['content-range', 'content-length']) {
          final value = response.headers.value(key);
          if (value != null) outHeaders[key] = value;
        }
        final controller = StreamController<List<int>>();
        response.listen(
          controller.add,
          onError: controller.addError,
          onDone: () {
            client.close();
            controller.close();
          },
        );
        return shelf.Response(
          response.statusCode,
          body: controller.stream,
          headers: outHeaders,
        );
      } catch (e) {
        client.close();
        return shelf.Response(500, body: e.toString());
      }
    });

    /// Stream trực tiếp từ FTP server từ xa (không tải hết vào đĩa).
    router.get('/api/stream/ftp', (shelf.Request request) async {
      final sessionId = request.url.queryParameters['sessionId'] ?? '';
      final remotePath = decodeRemotePath(
        request.url.queryParameters['path'] ?? '',
      );
      RemoteFtpSession? session;
      try {
        session = await ftpClient.sessionFor(sessionId);
        final data = await session.openRetrieval(remotePath);
        final name = remotePath.split('/').last;
        final response = shelf.Response(
          200,
          body: data,
          headers: <String, String>{
            'content-type': contentTypeForName(name),
            'accept-ranges': 'bytes',
            'access-control-allow-origin': '*',
          },
        );
        data.done.whenComplete(() async {
          try {
            await session?.finishTransfer();
          } catch (_) {}
          session?.dispose();
        });
        return response;
      } catch (e) {
        session?.dispose();
        return shelf.Response(500, body: e.toString());
      }
    });

    /// Stream file SMB (có Range để tua).
    router.get('/api/stream/smb', (shelf.Request request) {
      final sessionId = request.url.queryParameters['sessionId'] ?? '';
      final remotePath = decodeRemotePath(
        request.url.queryParameters['path'] ?? '',
      );
      try {
        if (!smbClient.hasSession(sessionId)) {
          return shelf.Response(404, body: 'Phiên SMB không tồn tại');
        }
        final file = File(smbClient.resolvePath(sessionId, remotePath));
        if (!file.existsSync()) return shelf.Response.notFound('Không tìm thấy tệp');
        return serveFileInline(request, file);
      } catch (e) {
        return shelf.Response(500, body: e.toString());
      }
    });

    /// Mở media trong cửa sổ app-mode riêng (popup window), không mở tab browser.
    router.post('/api/media/open-window', (shelf.Request request) async {
      final data = await body(request);
      final streamUrl = data['streamUrl']?.toString() ?? '';
      final name = data['name']?.toString() ?? 'Media';
      if (streamUrl.isEmpty) {
        return json(<String, dynamic>{'success': false, 'error': 'URL trống'});
      }
      final query = <String, String>{
        'src': streamUrl,
        'title': name,
        'index': (data['index'] is int ? data['index'] as int : 0).toString(),
      };
      final rawList = data['playlist'];
      if (rawList is List) {
        final simple = rawList
            .whereType<Map>()
            .map(
              (m) => <String, String>{
                'name': m['name']?.toString() ?? '',
                'url': m['url']?.toString() ?? '',
              },
            )
            .where((m) => m['url']!.isNotEmpty)
            .toList();
        if (simple.isNotEmpty) query['list'] = jsonEncode(simple);
      }
      final playerUrl = Uri.parse('${request.requestedUri.origin}/player.html')
          .replace(queryParameters: query)
          .toString();
      try {
        await openAppWindow(
          playerUrl,
          width: query.containsKey('list') ? 760 : 960,
          height: query.containsKey('list') ? 560 : 640,
        );
        return json(<String, dynamic>{'success': true, 'url': playerUrl});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    /// Mở media từ client bằng trình phát mặc định của Windows.
    router.post('/api/media/open-url', (shelf.Request request) async {
      final data = await body(request);
      final url = data['url']?.toString() ?? '';
      final name = data['name']?.toString() ?? '';
      final streamUrl = data['streamUrl']?.toString() ?? '';
      if (streamUrl.isNotEmpty) {
        try {
          await openUrlInBrowser(streamUrl);
          return json(<String, dynamic>{'success': true, 'streamUrl': streamUrl});
        } catch (e) {
          return json(<String, dynamic>{'success': false, 'error': e.toString()});
        }
      }
      if (url.isEmpty) {
        return json(<String, dynamic>{'success': false, 'error': 'URL trống'});
      }
      try {
        final file = await downloadUrlToTemp(
          url,
          name,
          headers: remoteAuthHeaders(
            data['user']?.toString() ?? '',
            data['password']?.toString() ?? '',
          ),
        );
        final lower = name.toLowerCase();
        final isVideo = <String>[
          '.mp4', '.mkv', '.avi', '.mov', '.webm', '.flv',
        ].any(lower.endsWith);
        if (isVideo) {
          await openVideoInBrowser(file);
        } else {
          await openWithDefaultApp(file);
        }
        logPrint('[MEDIA] Dang mo ${file.path}');
        return json(<String, dynamic>{'success': true, 'path': file.path});
      } catch (e) {
        logPrint('[MEDIA] Loi mo $name: $e');
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    // ------------------------------------------------------------ file sharing

    /// Endpoint tương thích với client mobile (HK-Super HttpFileSource):
    /// GET /api/list?path=... -> {items:[{name,path,type,size}]}
    router.get('/api/list', (shelf.Request request) {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final queryPath = decodeVirtualPath(
        request.url.queryParameters['path'] ?? '/',
        state.pathOf('http'),
      );
      final dir = Directory(queryPath);
      if (!dir.existsSync()) {
        return json(<String, dynamic>{'error': 'Thư mục không tồn tại: $queryPath'}, 404);
      }
      final items = <Map<String, dynamic>>[];
      try {
        for (final e in dir.listSync(followLinks: false)) {
          final name = e.uri.pathSegments.where((s) => s.isNotEmpty).last;
          if (name.startsWith('.')) continue;
          final isDir = FileSystemEntity.isDirectorySync(e.path);
          var size = 0;
          try {
            if (!isDir) {
              final stat = e.statSync();
              size = stat.size < 0 ? 0 : stat.size;
            }
          } catch (_) {}
          items.add(<String, dynamic>{
            'name': name,
            // Đường dẫn ảo để client có thể GET trực tiếp và phát media.
            'path': encodeVirtualPath(e.path),
            'type': isDir ? 'dir' : 'file',
            'size': size,
          });
        }
      } catch (_) {}
      items.sort((a, b) => (a['type'] == 'dir' ? 0 : 1).compareTo(b['type'] == 'dir' ? 0 : 1));
      return json(<String, dynamic>{
        'items': items,
        'currentPath': encodeVirtualPath(dir.path),
      });
    });

    router.get('/api/files', (shelf.Request request) {
      if (!state.isRunning('http')) return fileSharingDisabled();
      try {
        final queryPath = request.url.queryParameters['path'] ?? state.pathOf('http');
        final dir = Directory(queryPath);
        if (!dir.existsSync()) {
          return json(<String, dynamic>{'error': 'Thư mục không tồn tại: $queryPath'});
        }

        final items = <Map<String, dynamic>>[];
        try {
          for (final e in dir.listSync(followLinks: false)) {
            try {
              final name = e.uri.pathSegments.where((s) => s.isNotEmpty).last;
              if (name.startsWith('.')) continue;
              final isDir = e is Directory;
              int size = 0;
              String modified = '';
              try {
                final stat = e.statSync();
                size = isDir ? 0 : stat.size;
                if (size < 0) size = 0;
                modified = stat.modified.toString().substring(0, 16);
              } catch (_) {}

              items.add(<String, dynamic>{
                'name': name,
                'path': e.path,
                'isDirectory': isDir,
                'size': size,
                'modified': modified,
              });
            } catch (_) {}
          }
        } catch (_) {}

        items.sort((a, b) =>
            (b['isDirectory'] ? 1 : 0).compareTo(a['isDirectory'] ? 1 : 0));

        return json(<String, dynamic>{
          'currentPath': dir.path,
          'parentPath': dir.parent.path,
          'items': items,
        });
      } catch (e) {
        return json(<String, dynamic>{'error': e.toString()});
      }
    });

    // ---------------------------------------------- upload & ops tới server từ xa
    router.post('/api/ftp/upload', (shelf.Request request) async {
      final data = await body(request);
      try {
        await ftpClient.uploadFile(
          sessionId: data['sessionId']?.toString() ?? '',
          remoteDir: data['remoteDir']?.toString() ?? '/',
          localPath: data['localPath']?.toString() ?? '',
        );
        return json(<String, dynamic>{'success': true});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/ftp/op', (shelf.Request request) async {
      final data = await body(request);
      final op = data['op']?.toString() ?? '';
      try {
        await ftpClient.remoteOp(
          sessionId: data['sessionId']?.toString() ?? '',
          op: op,
          path: data['path']?.toString() ?? '',
          newPath: data['newPath']?.toString(),
        );
        return json(<String, dynamic>{'success': true});
      } catch (e) {
        // FTP server PC không hỗ trợ RNFR/RNTO -> đổi trực tiếp trên đĩa local.
        if (op == 'rename' && e.toString().contains('502')) {
          final rel = (data['path']?.toString() ?? '')
              .replaceFirst(RegExp(r'^[/\\]+'), '')
              .replaceAll('/', '\\');
          final local =
              '${state.pathOf('ftp')}${Platform.pathSeparator}$rel';
          final newName = (data['newPath']?.toString() ?? '')
              .replaceFirst(RegExp(r'^[/\\]+'), '')
              .split(Platform.pathSeparator)
              .last;
          final parent = Directory(local).parent.path;
          final dest = '$parent${Platform.pathSeparator}$newName';
          if (File(local).existsSync()) {
            File(local).renameSync(dest);
          } else if (Directory(local).existsSync()) {
            Directory(local).renameSync(dest);
          } else {
            return json(<String, dynamic>{
              'success': false,
              'error': 'Không tìm thấy $local',
            });
          }
          return json(<String, dynamic>{'success': true});
        }
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/smb/upload', (shelf.Request request) async {
      final data = await body(request);
      try {
        await smbClient.uploadFile(
          sessionId: data['sessionId']?.toString() ?? '',
          remoteDir: data['remoteDir']?.toString() ?? '/',
          localPath: data['localPath']?.toString() ?? '',
        );
        return json(<String, dynamic>{'success': true});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/smb/op', (shelf.Request request) async {
      final data = await body(request);
      try {
        await smbClient.remoteOp(
          sessionId: data['sessionId']?.toString() ?? '',
          op: data['op']?.toString() ?? '',
          path: data['path']?.toString() ?? '',
          newPath: data['newPath']?.toString(),
        );
        return json(<String, dynamic>{'success': true});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/http/upload', (shelf.Request request) async {
      final data = await body(request);
      final base = data['url']?.toString() ?? '';
      final file = File(data['localPath']?.toString() ?? '');
      if (!file.existsSync()) {
        return json(<String, dynamic>{'success': false, 'error': 'File local không tồn tại'});
      }
      final dir = decodeVirtualPath(
        data['remotePath']?.toString() ?? '/',
        state.pathOf('http'),
      );
      final name = file.path.split(Platform.pathSeparator).last;
      final uri = Uri.parse('$base/api/upload')
          .replace(queryParameters: <String, String>{'path': dir, 'name': name});
      final client = HttpClient();
      try {
        final upstream = await client.postUrl(uri);
        remoteAuthHeaders(
          data['user']?.toString() ?? '',
          data['password']?.toString() ?? '',
        ).forEach((key, value) => upstream.headers.set(key, value));
        await upstream.addStream(file.openRead());
        final response = await upstream.close().timeout(const Duration(minutes: 5));
        await response.drain<void>();
        client.close();
        if (response.statusCode >= 200 && response.statusCode < 300) {
          return json(<String, dynamic>{'success': true});
        }
        return json(<String, dynamic>{
          'success': false,
          'error': 'HTTP ${response.statusCode}',
        });
      } catch (e) {
        client.close();
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/http/op', (shelf.Request request) async {
      final data = await body(request);
      final base = data['url']?.toString() ?? '';
      final op = data['op']?.toString() ?? '';
      final real = decodeVirtualPath(
        data['path']?.toString() ?? '/',
        state.pathOf('http'),
      );
      final endpoint = <String, String>{
        'delete': '/api/files/delete',
        'mkdir': '/api/files/mkdir',
        'rename': '/api/files/rename',
      }[op];
      if (endpoint == null) {
        return json(<String, dynamic>{'success': false, 'error': 'Thao tác không hỗ trợ'});
      }
      final slash = real.lastIndexOf(Platform.pathSeparator);
      final parent = slash >= 0 ? real.substring(0, slash) : real;
      final leaf = slash >= 0 ? real.substring(slash + 1) : '';
      final payload = <String, dynamic>{
        if (op == 'delete') 'paths': <String>[real],
        if (op == 'mkdir') 'path': parent,
        if (op == 'mkdir') 'name': data['newPath']?.toString() ?? leaf,
        if (op == 'rename') 'path': real,
        if (op == 'rename') 'name': data['newPath']?.toString() ?? '',
      };
      try {
        final response = await http
            .post(
              Uri.parse('$base$endpoint'),
              headers: <String, String>{
                'content-type': 'application/json',
                ...remoteAuthHeaders(
                  data['user']?.toString() ?? '',
                  data['password']?.toString() ?? '',
                ),
              },
              body: jsonEncode(payload),
            )
            .timeout(const Duration(seconds: 20));
        if (response.statusCode >= 200 && response.statusCode < 300) {
          return json(<String, dynamic>{'success': true});
        }
        return json(<String, dynamic>{
          'success': false,
          'error': 'HTTP ${response.statusCode}: ${response.body}',
        });
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    router.post('/api/upload', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      try {
        final targetPath =
            request.url.queryParameters['path'] ?? state.pathOf('http');
        final bytes = await request.read().expand((x) => x).toList();
        final name = request.url.queryParameters['name'] ??
            'uploaded_${DateTime.now().millisecondsSinceEpoch}.bin';
        final dir = Directory(targetPath);
        if (!dir.existsSync()) {
          return json(<String, dynamic>{'success': false, 'error': 'Thư mục không tồn tại'});
        }
        final file = File('${dir.path}${Platform.pathSeparator}$name');
        await file.writeAsBytes(bytes);
        return json(<String, dynamic>{'success': true, 'path': file.path});
      } catch (e) {
        return json(<String, dynamic>{'success': false, 'error': e.toString()});
      }
    });

    List<String> pathsFrom(dynamic value) => value is List
        ? value.whereType<String>().toList()
        : <String>[];

    router.post('/api/files/copy', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final data = await body(request);
      final result = await FileOperations.copy(
        pathsFrom(data['sources']),
        data['destination']?.toString() ?? state.pathOf('http'),
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.post('/api/files/move', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final data = await body(request);
      final result = await FileOperations.move(
        pathsFrom(data['sources']),
        data['destination']?.toString() ?? state.pathOf('http'),
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.post('/api/files/delete', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final data = await body(request);
      final result = await FileOperations.delete(pathsFrom(data['paths']));
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.post('/api/files/mkdir', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final data = await body(request);
      final result = await FileOperations.createFolder(
        data['path']?.toString() ?? state.pathOf('http'),
        data['name']?.toString() ?? '',
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.post('/api/files/rename', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final data = await body(request);
      final result = await FileOperations.rename(
        data['path']?.toString() ?? '',
        data['name']?.toString() ?? '',
      );
      return json(result, result['success'] == true ? 200 : 400);
    });

    router.get('/api/preview', (shelf.Request request) {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final raw = request.url.queryParameters['path'];
      if (raw == null) return shelf.Response.notFound('Không tìm thấy tệp');
      final path = decodeVirtualPath(raw, state.pathOf('http'));
      final file = File(path);
      if (!file.existsSync()) return shelf.Response.notFound('Không tìm thấy tệp');
      return serveFileInline(request, file);
    });

    router.get('/api/thumb', (shelf.Request request) async {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final raw = request.url.queryParameters['path'];
      if (raw == null) return shelf.Response.notFound('Không tìm thấy tệp');
      final path = decodeVirtualPath(raw, state.pathOf('http'));
      if (!File(path).existsSync()) {
        return shelf.Response.notFound('Không tìm thấy tệp');
      }
      final size = int.tryParse(request.url.queryParameters['size'] ?? '') ?? 240;
      final thumb = await ThumbnailService.get(path, size);
      if (thumb == null) return shelf.Response.notFound('Không có thumbnail');
      return shelf.Response.ok(
        thumb.bytes,
        headers: <String, String>{
          'content-type': thumb.mime,
          'cache-control': 'public, max-age=3600',
          'access-control-allow-origin': '*',
        },
      );
    });

    router.get('/download', (shelf.Request request) {
      if (!state.isRunning('http')) return fileSharingDisabled();
      final path = request.url.queryParameters['path'];
      if (path == null || !File(path).existsSync()) {
        return shelf.Response.notFound('Không tìm thấy tệp');
      }
      final file = File(path);
      final filename = file.uri.pathSegments.last;
      // HTTP header chỉ cho phép ASCII. Dùng filename* cho tên Unicode (tiếng Việt).
      final asciiName = filename.replaceAll(RegExp(r'[^\x20-\x7E]'), '_');
      final encodedName = Uri.encodeComponent(filename);
      return shelf.Response.ok(
        file.openRead(),
        headers: <String, String>{
          'content-disposition':
              'attachment; filename="$asciiName"; filename*=UTF-8\'\'$encodedName',
          'content-type': 'application/octet-stream',
        },
      );
    });

    // ------------------------------------------------------------------ portal

    shelf.Response portal() => shelf.Response.ok(
          PortalUi.getHtml(state.displayIp),
          headers: <String, String>{
            'content-type': 'text/html; charset=utf-8',
            'access-control-allow-origin': '*',
          },
        );

    router.get('/portal', (shelf.Request request) => portal());

    router.get('/', (shelf.Request request) {
      final host = request.requestedUri.host;
      final isLocal = host == 'localhost' || host == '127.0.0.1' || host == '::1';
      return isLocal ? shelf.Response.notFound('Not found') : portal();
    });

    return router.call;
  }
}
