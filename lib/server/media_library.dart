import 'dart:io';

/// Quét thư viện ảnh / nhạc / video thật trên máy (không phải dữ liệu mẫu).
class MediaLibrary {
  static const Set<String> imageExt = <String>{
    'jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'svg', 'heic',
  };
  static const Set<String> audioExt = <String>{
    'mp3', 'wav', 'flac', 'm4a', 'aac', 'ogg', 'wma',
  };
  static const Set<String> videoExt = <String>{
    'mp4', 'mkv', 'avi', 'mov', 'webm', 'wmv', 'flv',
  };

  static const Set<String> _skipFolders = <String>{
    'windows', 'program files', 'program files (x86)', 'programdata',
    r'$recycle.bin', 'system volume information', 'appdata', 'node_modules',
    '.git', 'flutter', 'gradle_cache',
  };

  static Set<String> extensions(String type) {
    switch (type.toLowerCase()) {
      case 'image':
        return imageExt;
      case 'audio':
        return audioExt;
      case 'video':
        return videoExt;
      default:
        return <String>{...imageExt, ...audioExt, ...videoExt};
    }
  }

  /// Các thư mục có khả năng chứa media thật trên máy này.
  static List<String> candidateRoots() {
    final roots = <String>[];

    final profile = Platform.environment['USERPROFILE'] ??
        Platform.environment['HOME'];
    if (profile != null && profile.isNotEmpty) {
      for (final name in const <String>[
        'Pictures', 'Music', 'Videos', 'Downloads', 'Desktop',
      ]) {
        roots.add('$profile${Platform.pathSeparator}$name');
      }
    }

    if (Platform.isWindows) {
      const folderNames = <String>[
        'Music', 'Video', 'Videos', 'Pictures', 'Photos', 'Downloads',
        'Ảnh', 'Nhạc', 'Video', 'Hình ảnh',
      ];
      for (var code = 65; code <= 90; code++) {
        final drive = '${String.fromCharCode(code)}:${Platform.pathSeparator}';
        if (!Directory(drive).existsSync()) continue;
        for (final name in folderNames) {
          roots.add('$drive$name');
        }
      }
    }

    return roots
        .where((p) => Directory(p).existsSync())
        .toSet()
        .toList();
  }

  static Future<List<Map<String, dynamic>>> scan(String type) async {
    final exts = extensions(type);
    final results = <Map<String, dynamic>>[];

    for (final root in candidateRoots()) {
      await _walk(Directory(root), exts, results, 0);
      if (results.length >= 2000) break;
    }

    results.sort((a, b) {
      final am = a['modified']?.toString() ?? '';
      final bm = b['modified']?.toString() ?? '';
      return bm.compareTo(am);
    });
    return results.take(2000).toList();
  }

  static Future<void> _walk(
    Directory dir,
    Set<String> exts,
    List<Map<String, dynamic>> results,
    int depth,
  ) async {
    if (depth > 3 || results.length >= 2000) return;
    try {
      final entities = await dir.list(followLinks: false).toList();
      for (final entity in entities) {
        final name = entity.uri.pathSegments.where((s) => s.isNotEmpty).last;
        if (name.startsWith('.')) continue;

        if (entity is Directory) {
          if (_skipFolders.contains(name.toLowerCase())) continue;
          await _walk(entity, exts, results, depth + 1);
          continue;
        }

        if (entity is File) {
          final ext = name.split('.').last.toLowerCase();
          if (!exts.contains(ext)) continue;
          int size = 0;
          String modified = '';
          try {
            final stat = entity.statSync();
            size = stat.size < 0 ? 0 : stat.size;
            modified = stat.modified.toString().substring(0, 16);
          } catch (_) {}
          results.add(<String, dynamic>{
            'name': name,
            'path': entity.path,
            'isDirectory': false,
            'size': size,
            'modified': modified,
          });
        }
      }
    } catch (_) {
      // Thư mục không có quyền truy cập -> bỏ qua.
    }
  }
}
