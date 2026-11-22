import 'dart:io';

/// Các thao tác file thật dùng bởi HTTP Portal (copy / move / delete / rename).
class FileOperations {
  static final String sep = Platform.pathSeparator;

  static Map<String, dynamic> _ok(List<Map<String, dynamic>> results) => <String, dynamic>{
        'success': results.every((r) => r['ok'] == true),
        'results': results,
      };

  static bool _isProtected(String path) {
    final entity = FileSystemEntity.typeSync(path);
    if (entity == FileSystemEntityType.notFound) return true;
    final parent = entity == FileSystemEntityType.directory
        ? Directory(path).parent.path
        : File(path).parent.path;
    // Không cho xoá/di chuyển chính gốc ổ đĩa (C:\, D:\...).
    return parent == path;
  }

  static String uniqueTarget(String destination, String name) {
    var candidate = '$destination$sep$name';
    var index = 1;
    while (FileSystemEntity.typeSync(candidate) != FileSystemEntityType.notFound) {
      final dot = name.lastIndexOf('.');
      final base = dot > 0 ? name.substring(0, dot) : name;
      final ext = dot > 0 ? name.substring(dot) : '';
      candidate = '$destination$sep$base ($index)$ext';
      index++;
    }
    return candidate;
  }

  static String _nameOf(String path) =>
      FileSystemEntity.isDirectorySync(path) || File(path).existsSync()
          ? path.split(RegExp(r'[\\/]+')).where((s) => s.isNotEmpty).last
          : path.split(RegExp(r'[\\/]+')).where((s) => s.isNotEmpty).last;

  static Future<Map<String, dynamic>> copy(
    List<String> sources,
    String destination,
  ) async {
    final results = <Map<String, dynamic>>[];
    final dir = Directory(destination);
    if (!dir.existsSync()) {
      return <String, dynamic>{
        'success': false,
        'error': 'Thư mục đích không tồn tại: $destination',
      };
    }
    for (final source in sources) {
      try {
        final target = uniqueTarget(destination, _nameOf(source));
        await _copyEntity(FileSystemEntity.typeSync(source) == FileSystemEntityType.directory
            ? Directory(source)
            : File(source), target);
        results.add(<String, dynamic>{'ok': true, 'source': source, 'target': target});
      } catch (e) {
        results.add(<String, dynamic>{'ok': false, 'source': source, 'error': e.toString()});
      }
    }
    return _ok(results);
  }

  static Future<Map<String, dynamic>> move(
    List<String> sources,
    String destination,
  ) async {
    final results = <Map<String, dynamic>>[];
    final dir = Directory(destination);
    if (!dir.existsSync()) {
      return <String, dynamic>{
        'success': false,
        'error': 'Thư mục đích không tồn tại: $destination',
      };
    }
    for (final source in sources) {
      if (_isProtected(source)) {
        results.add(<String, dynamic>{
          'ok': false,
          'source': source,
          'error': 'Không thể di chuyển gốc ổ đĩa.',
        });
        continue;
      }
      // Không cho di chuyển thư mục vào chính nó / con của nó.
      final normalizedSource = source.replaceAll('\\', '/').toLowerCase();
      final normalizedDest = destination.replaceAll('\\', '/').toLowerCase();
      if (FileSystemEntity.isDirectorySync(source) &&
          normalizedDest.startsWith(normalizedSource)) {
        results.add(<String, dynamic>{
          'ok': false,
          'source': source,
          'error': 'Không thể di chuyển thư mục vào bên trong chính nó.',
        });
        continue;
      }
      try {
        final target = uniqueTarget(destination, _nameOf(source));
        final entity = FileSystemEntity.typeSync(source) == FileSystemEntityType.directory
            ? Directory(source)
            : File(source) as FileSystemEntity;
        try {
          await entity.rename(target);
        } catch (_) {
          // Khác phân vùng -> copy rồi xoá bản gốc.
          await _copyEntity(entity, target);
          await _deleteEntity(entity);
        }
        results.add(<String, dynamic>{'ok': true, 'source': source, 'target': target});
      } catch (e) {
        results.add(<String, dynamic>{'ok': false, 'source': source, 'error': e.toString()});
      }
    }
    return _ok(results);
  }

  static Future<Map<String, dynamic>> delete(List<String> paths) async {
    final results = <Map<String, dynamic>>[];
    for (final path in paths) {
      if (_isProtected(path)) {
        results.add(<String, dynamic>{
          'ok': false,
          'source': path,
          'error': 'Không thể xoá gốc ổ đĩa.',
        });
        continue;
      }
      try {
        await _deleteEntity(FileSystemEntity.typeSync(path) == FileSystemEntityType.directory
            ? Directory(path)
            : File(path));
        results.add(<String, dynamic>{'ok': true, 'source': path});
      } catch (e) {
        results.add(<String, dynamic>{'ok': false, 'source': path, 'error': e.toString()});
      }
    }
    return _ok(results);
  }

  static Future<Map<String, dynamic>> createFolder(
    String parent,
    String name,
  ) async {
    final folder = name.trim();
    if (folder.isEmpty ||
        folder == '.' ||
        folder == '..' ||
        folder.contains('/') ||
        folder.contains('\\')) {
      return <String, dynamic>{'success': false, 'error': 'Tên thư mục không hợp lệ'};
    }
    final dir = Directory(parent);
    if (!dir.existsSync()) {
      return <String, dynamic>{'success': false, 'error': 'Thư mục cha không tồn tại'};
    }
    try {
      final target = uniqueTarget(parent, folder);
      await Directory(target).create();
      return <String, dynamic>{'success': true, 'path': target};
    } catch (e) {
      return <String, dynamic>{'success': false, 'error': e.toString()};
    }
  }

  static Future<Map<String, dynamic>> rename(String path, String newName) async {
    final name = newName.trim();
    if (name.isEmpty || name == '.' || name == '..' || name.contains('/') || name.contains('\\')) {
      return <String, dynamic>{'success': false, 'error': 'Tên mới không hợp lệ'};
    }
    if (_isProtected(path)) {
      return <String, dynamic>{'success': false, 'error': 'Không thể đổi tên gốc ổ đĩa.'};
    }
    final type = FileSystemEntity.typeSync(path);
    if (type == FileSystemEntityType.notFound) {
      return <String, dynamic>{'success': false, 'error': 'Đường dẫn không tồn tại'};
    }
    final parent = type == FileSystemEntityType.directory
        ? Directory(path).parent
        : File(path).parent;
    final target = '${parent.path}$sep$name';
    if (FileSystemEntity.typeSync(target) != FileSystemEntityType.notFound &&
        target.toLowerCase() != path.toLowerCase()) {
      return <String, dynamic>{'success': false, 'error': 'Đã tồn tại tên này'};
    }
    try {
      final entity = type == FileSystemEntityType.directory ? Directory(path) : File(path);
      await entity.rename(target);
      return <String, dynamic>{'success': true, 'source': path, 'target': target};
    } catch (e) {
      return <String, dynamic>{'success': false, 'error': e.toString()};
    }
  }

  static Future<void> _deleteEntity(FileSystemEntity entity) async {
    if (entity is Directory) {
      await entity.delete(recursive: true);
    } else {
      await entity.delete();
    }
  }

  static Future<void> _copyEntity(FileSystemEntity entity, String target) async {
    if (entity is Directory) {
      final dir = Directory(target);
      if (!dir.existsSync()) await dir.create(recursive: true);
      await for (final child in entity.list(followLinks: false)) {
        final name = child.uri.pathSegments.where((s) => s.isNotEmpty).last;
        await _copyEntity(child, '${dir.path}$sep$name');
      }
    } else if (entity is File) {
      await File(target).parent.create(recursive: true);
      await entity.copy(target);
    }
    // Link được bỏ qua để tránh vòng lặp.
  }
}
