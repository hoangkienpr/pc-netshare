import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';

/// Tạo thumbnail thật cho ảnh / video và album cover cho nhạc.
/// Ưu tiên ffmpeg nếu có; ảnh và MP3 vẫn hoạt động khi không có ffmpeg
/// (ảnh dùng chính file, MP3 đọc trực tiếp frame ID3 APIC).
class ThumbnailService {
  static const Set<String> imageExt = <String>{
    'jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp',
  };
  static const Set<String> videoExt = <String>{
    'mp4', 'mkv', 'avi', 'mov', 'webm', 'wmv', 'flv',
  };
  static const Set<String> audioExt = <String>{
    'mp3', 'm4a', 'flac', 'wav', 'aac', 'ogg', 'wma',
  };

  static final Map<String, ThumbResult> _cache = <String, ThumbResult>{};
  static String? _ffmpeg;

  static String? findFfmpeg() {
    if (_ffmpeg != null) return _ffmpeg;
    final candidates = <String>[];
    final envPath = Platform.environment['PC_NETSHARE_FFMPEG'];
    if (envPath != null && envPath.isNotEmpty) candidates.add(envPath);

    final exeDir = File(Platform.resolvedExecutable).parent.path;
    candidates.add('$exeDir${Platform.pathSeparator}tools${Platform.pathSeparator}ffmpeg.exe');
    candidates.add('tools${Platform.pathSeparator}ffmpeg.exe');

    final userProfile = Platform.environment['USERPROFILE'] ??
        Platform.environment['HOME'];
    if (userProfile != null) {
      candidates.add(
        '$userProfile${Platform.pathSeparator}Documents${Platform.pathSeparator}'
        'ai-media-studio${Platform.pathSeparator}node_modules${Platform.pathSeparator}'
        'ffmpeg-static${Platform.pathSeparator}ffmpeg.exe',
      );
      candidates.add(
        '$userProfile${Platform.pathSeparator}Documents${Platform.pathSeparator}'
        'AImesiaStudio${Platform.pathSeparator}node_modules${Platform.pathSeparator}'
        'ffmpeg-static${Platform.pathSeparator}ffmpeg.exe',
      );
    }

    for (final candidate in candidates) {
      if (File(candidate).existsSync()) return _ffmpeg = candidate;
    }

    if (Platform.isWindows) {
      try {
        final result = Process.runSync('where', <String>['ffmpeg']);
        final output = result.stdout as String? ?? '';
        final first = output.split(RegExp(r'\r?\n')).firstWhere(
              (line) => line.trim().isNotEmpty,
              orElse: () => '',
            );
        if (first.isNotEmpty && File(first).existsSync()) {
          return _ffmpeg = first;
        }
      } catch (_) {}
    }
    return null;
  }

  static Future<ThumbResult?> get(String path, int requestedSize) async {
    final size = math.min(math.max(requestedSize, 64), 512);
    final key = '$path|$size';
    final cached = _cache[key];
    if (cached != null) return cached;

    final ext = path.split('.').last.toLowerCase();
    ThumbResult? result;

    if (imageExt.contains(ext)) {
      result = (await _fromFfmpeg(path, size, kind: 'image')) ??
          (await _originalImage(path));
    } else if (videoExt.contains(ext)) {
      result = await _fromFfmpeg(path, size, kind: 'video');
    } else if (audioExt.contains(ext)) {
      result = (await _coverFromId3(path)) ??
          (await _fromFfmpeg(path, size, kind: 'audio'));
    }

    if (result != null && !_cache.containsKey(key)) {
      _cache[key] = result;
      if (_cache.length > 240) _cache.remove(_cache.keys.first);
    }
    return result;
  }

  static Future<ThumbResult?> _fromFfmpeg(
    String path,
    int size, {
    required String kind,
  }) async {
    final ffmpeg = findFfmpeg();
    if (ffmpeg == null) return null;

    final args = <String>['-y', '-v', 'error'];
    if (kind == 'video') {
      args.addAll(<String>['-ss', '1']);
    }
    args.addAll(<String>['-i', path]);
    if (kind == 'audio') {
      args.addAll(<String>['-map', '0:v:0']);
    }
    args.addAll(<String>[
      '-frames:v', '1',
      '-vf', "scale='min($size,iw)':-2",
      '-f', 'image2pipe',
      '-vcodec', 'mjpeg',
      '-',
    ]);

    try {
      final result = await Process.run(
        ffmpeg,
        args,
        stdoutEncoding: null,
        stderrEncoding: null,
      ).timeout(const Duration(seconds: 12));
      final bytes = result.stdout;
      if (bytes is List<int> && bytes.length > 100) {
        var data = List<int>.from(bytes);
        if (kind == 'video' && data.length < 200) {
          // Video rất ngắn: thử lại không có -ss.
          final retry = await Process.run(
            ffmpeg,
            <String>[
              '-y', '-v', 'error', '-i', path,
              '-frames:v', '1', '-vf', "scale='min($size,iw)':-2",
              '-f', 'image2pipe', '-vcodec', 'mjpeg', '-',
            ],
            stdoutEncoding: null,
            stderrEncoding: null,
          ).timeout(const Duration(seconds: 12));
          if (retry.stdout is List<int> && (retry.stdout as List<int>).length > 100) {
            data = List<int>.from(retry.stdout as List<int>);
          }
        }
        return ThumbResult(Uint8List.fromList(data), 'image/jpeg');
      }
    } catch (_) {}
    return null;
  }

  static Future<ThumbResult?> _originalImage(String path) async {
    try {
      final file = File(path);
      if (!await file.exists()) return null;
      final bytes = await file.readAsBytes();
      if (bytes.isEmpty) return null;
      final ext = path.split('.').last.toLowerCase();
      final mime = switch (ext) {
        'png' => 'image/png',
        'gif' => 'image/gif',
        'webp' => 'image/webp',
        'bmp' => 'image/bmp',
        _ => 'image/jpeg',
      };
      return ThumbResult(bytes, mime);
    } catch (_) {
      return null;
    }
  }

  /// Đọc trực tiếp ảnh bìa từ frame ID3v2 APIC (không cần ffmpeg).
  static Future<ThumbResult?> _coverFromId3(String path) async {
    try {
      final file = File(path);
      if (!await file.exists()) return null;
      // Chỉ cần phần đầu file.
      final bytes = await file.openRead(0, math.min(await file.length(), 2 * 1024 * 1024)).toList();
      final flat = bytes.expand((chunk) => chunk).toList();
      return parseId3Cover(flat);
    } catch (_) {
      return null;
    }
  }

  static ThumbResult? parseId3Cover(List<int> bytes) {
    if (bytes.length < 10) return null;
    if (String.fromCharCodes(bytes.sublist(0, 3)) != 'ID3') return null;

    final totalSize = _syncSafe(bytes, 6);
    var offset = 10;
    final end = math.min(10 + totalSize, bytes.length);

    while (offset + 10 <= end) {
      final id = String.fromCharCodes(bytes.sublist(offset, offset + 4));
      if (id.codeUnitAt(0) == 0) break;

      int dataStart;
      int dataEnd;
      if (id == 'PIC') {
        // ID3v2.2: 3 ký tự + 3 byte size.
        final frameSize = (bytes[offset + 3] << 16) |
            (bytes[offset + 4] << 8) |
            bytes[offset + 5];
        dataStart = offset + 6;
        dataEnd = dataStart + frameSize;
      } else {
        final frameSize = (bytes[offset + 4] << 24) |
            (bytes[offset + 5] << 16) |
            (bytes[offset + 6] << 8) |
            bytes[offset + 7];
        dataStart = offset + 10;
        dataEnd = dataStart + frameSize;
      }
      if (dataEnd > bytes.length || dataEnd <= dataStart) break;

      if (id == 'APIC' || id == 'PIC') {
        return _parseApicFrame(bytes, dataStart, dataEnd);
      }
      offset = dataEnd;
    }
    return null;
  }

  static ThumbResult? _parseApicFrame(List<int> bytes, int start, int end) {
    if (start >= end) return null;
    final encoding = bytes[start];
    var p = start + 1;

    final mimeStart = p;
    while (p < end && bytes[p] != 0) {
      p++;
    }
    final mime = String.fromCharCodes(bytes.sublist(mimeStart, p));
    if (p >= end) return null;
    p++; // null terminator sau MIME
    if (p >= end) return null;
    p++; // picture type

    if (encoding == 1 || encoding == 2) {
      while (p + 1 < end && !(bytes[p] == 0 && bytes[p + 1] == 0)) {
        p += 2;
      }
      p += 2;
    } else {
      while (p < end && bytes[p] != 0) {
        p++;
      }
      p++;
    }
    if (p >= end) return null;

    final imageBytes = Uint8List.fromList(bytes.sublist(p, end));
    if (imageBytes.length < 20) return null;
    return ThumbResult(imageBytes, _guessMime(imageBytes, mime));
  }

  static String _guessMime(List<int> bytes, String declared) {
    if (declared.toLowerCase().startsWith('image/')) return declared;
    if (bytes.length > 3 &&
        bytes[0] == 0xFF &&
        bytes[1] == 0xD8 &&
        bytes[2] == 0xFF) {
      return 'image/jpeg';
    }
    if (bytes.length > 4 &&
        bytes[0] == 0x89 &&
        bytes[1] == 0x50 &&
        bytes[2] == 0x4E &&
        bytes[3] == 0x47) {
      return 'image/png';
    }
    return 'image/jpeg';
  }

  static int _syncSafe(List<int> bytes, int offset) {
    if (offset + 4 > bytes.length) return 0;
    return ((bytes[offset] & 0x7F) << 21) |
        ((bytes[offset + 1] & 0x7F) << 14) |
        ((bytes[offset + 2] & 0x7F) << 7) |
        (bytes[offset + 3] & 0x7F);
  }
}

class ThumbResult {
  final Uint8List bytes;
  final String mime;

  const ThumbResult(this.bytes, this.mime);
}
