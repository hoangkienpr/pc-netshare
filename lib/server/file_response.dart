import 'dart:io';

import 'package:shelf/shelf.dart' as shelf;

/// Phục vụ file inline cho trình phát của client mobile: có Content-Type đúng
/// và hỗ trợ HTTP Range để tua video/audio.
shelf.Response serveFileInline(shelf.Request request, File file) {
  final ext = file.path.split('.').last.toLowerCase();
  const contentTypes = <String, String>{
    'html': 'text/html; charset=utf-8',
    'htm': 'text/html; charset=utf-8',
    'txt': 'text/plain; charset=utf-8',
    'json': 'application/json; charset=utf-8',
    'xml': 'application/xml; charset=utf-8',
    'csv': 'text/csv; charset=utf-8',
    'pdf': 'application/pdf',
    'png': 'image/png',
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'gif': 'image/gif',
    'webp': 'image/webp',
    'bmp': 'image/bmp',
    'svg': 'image/svg+xml',
    'heic': 'image/heic',
    'mp4': 'video/mp4',
    'm4v': 'video/x-m4v',
    'webm': 'video/webm',
    'mkv': 'video/x-matroska',
    'avi': 'video/x-msvideo',
    'mov': 'video/quicktime',
    'flv': 'video/x-flv',
    'wmv': 'video/x-ms-wmv',
    'mp3': 'audio/mpeg',
    'wav': 'audio/wav',
    'flac': 'audio/flac',
    'm4a': 'audio/mp4',
    'aac': 'audio/aac',
    'ogg': 'audio/ogg',
    'wma': 'audio/x-ms-wma',
    'opus': 'audio/opus',
    'zip': 'application/zip',
  };
  final contentType = contentTypes[ext] ?? 'application/octet-stream';

  final length = file.lengthSync();
  var start = 0;
  var end = length - 1;
  var statusCode = 200;
  final range = request.headers['range'];
  if (range != null && range.startsWith('bytes=')) {
    final parts = range.substring(6).split('-');
    final parsedStart = int.tryParse(parts.first) ?? 0;
    final parsedEnd = parts.length > 1 && parts[1].isNotEmpty
        ? int.tryParse(parts[1])
        : end;
    if (parsedStart >= 0 &&
        parsedStart < length &&
        parsedEnd != null &&
        parsedEnd >= parsedStart) {
      start = parsedStart;
      end = parsedEnd < length ? parsedEnd : length - 1;
      statusCode = 206;
    }
  }

  final headers = <String, String>{
    'content-type': contentType,
    'accept-ranges': 'bytes',
    'content-disposition': 'inline',
    'cache-control': 'no-cache',
    'access-control-allow-origin': '*',
    // Client đọc để biết tổng kích thước khi server dùng chunked (không có Content-Length).
    'x-file-size': (end - start + 1).toString(),
  };
  if (statusCode == 206) {
    headers['content-range'] = 'bytes $start-$end/$length';
  }
  // Không set Content-Length: shelf sẽ dùng chunked, tránh cắt ngắn stream
  // với file lớn (đã gặp truncate đúng 131072 bytes khi set header này).

  return shelf.Response(
    statusCode,
    body: file.openRead(start, end + 1),
    headers: headers,
  );
}

/// Đường dẫn ảo dùng trong /api/list để client mobile có thể phát file:
///   C:\Users\...\song.mp3  ->  /file/C:/Users/.../song.mp3
String encodeVirtualPath(String realPath) =>
    '/file/${realPath.replaceAll('\\', '/')}';

/// Giải mã đường dẫn ảo về đường dẫn thật trên đĩa.
String decodeVirtualPath(String input, String root) {
  var value = input;
  if (value.startsWith('/file')) {
    value = value.substring(5);
  }
  if (value.isEmpty || value == '/') return root;
  if (value.startsWith('/')) value = value.substring(1);
  if (Platform.isWindows) return value.replaceAll('/', '\\');
  return '/$value';
}
