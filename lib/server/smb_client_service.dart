import 'dart:io';

/// Client SMB trên Windows: dùng `net use` để gắn UNC path có kèm credentials,
/// sau đó duyệt/tải file bằng dart:io (hỗ trợ đường dẫn \\server\share).
class SmbSession {
  final String id;
  final String host;
  final String share;
  final String user;
  final String password;
  final String uncRoot;

  SmbSession({
    required this.id,
    required this.host,
    required this.share,
    required this.user,
    required this.password,
    required this.uncRoot,
  });
}

class SmbDownloadTask {
  final String id;
  final String remotePath;
  final String name;
  final String saveDir;

  String status = 'queued';
  int downloaded = 0;
  int total = 0;
  int speed = 0;
  DateTime? _tick;
  int _tickBytes = 0;
  String? path;
  String? error;

  void updateProgress(int value, int size) {
    downloaded = value;
    total = size;
    final now = DateTime.now();
    if (_tick == null) {
      _tick = now;
      _tickBytes = value;
      return;
    }
    final elapsed = now.difference(_tick!).inMilliseconds;
    if (elapsed >= 500) {
      final delta = value - _tickBytes;
      speed = delta > 0 ? delta * 1000 ~/ elapsed : 0;
      _tick = now;
      _tickBytes = value;
    }
  }

  SmbDownloadTask({
    required this.id,
    required this.remotePath,
    required this.name,
    required this.saveDir,
  });

  Map<String, dynamic> toJson() => <String, dynamic>{
        'id': id,
        'name': name,
        'status': status,
        'downloaded': downloaded,
        'total': total,
        'speed': speed,
        'etaSeconds': speed > 0 && total > downloaded
            ? ((total - downloaded) / speed).round()
            : 0,
        'path': path,
        'error': error,
      };
}

class SmbClientService {
  static const int maxConcurrent = 4;

  final Map<String, SmbSession> _sessions = <String, SmbSession>{};
  final Map<String, SmbDownloadTask> _tasks = <String, SmbDownloadTask>{};
  final List<String> _queue = <String>[];
  int _running = 0;

  List<Map<String, dynamic>> get tasks =>
      _tasks.values.map((t) => t.toJson()).toList();

  String _unc(String host, String share) => '\\\\$host\\$share';

  /// Liệt kê share có sẵn trên host bằng `net view`.
  Future<List<String>> shares({
    required String host,
    String user = '',
    String password = '',
  }) async {
    final args = <String>['view', '\\\\$host'];
    if (user.isNotEmpty) args.addAll(<String>['/user:$user', password]);
    final result = await Process.run('net', args).timeout(const Duration(seconds: 15));
    final output = '${result.stdout ?? ''}\n${result.stderr ?? ''}';
    final shares = <String>[];
    for (final line in output.split(RegExp(r'\r?\n'))) {
      final parts = line.trim().split(RegExp(r'\s+'));
      if (parts.length >= 2 &&
          parts[0].isNotEmpty &&
          parts[1].toLowerCase().contains('disk')) {
        shares.add(parts[0]);
      }
    }
    return shares;
  }

  Future<Map<String, dynamic>> connect({
    required String host,
    required String share,
    required String user,
    required String password,
  }) async {
    if (host.isEmpty) throw Exception('Host trống');
    final unc = _unc(host, share.isEmpty ? 'C\$' : share);
    final dir = Directory(unc);

    if (!dir.existsSync()) {
      final args = <String>['use', unc];
      if (user.isNotEmpty) args.add('/user:$user');
      if (password.isNotEmpty) args.add(password);
      args.add('/persistent:no');
      final result = await Process.run('net', args)
          .timeout(const Duration(seconds: 20));
      if (!dir.existsSync()) {
        final message = '${result.stdout ?? ''} ${result.stderr ?? ''}'.trim();
        throw Exception(message.isEmpty ? 'Không gắn được $unc' : message);
      }
    }

    final id = DateTime.now().microsecondsSinceEpoch.toString();
    _sessions[id] = SmbSession(
      id: id,
      host: host,
      share: share,
      user: user,
      password: password,
      uncRoot: unc,
    );
    return <String, dynamic>{
      'sessionId': id,
      'unc': unc,
      'path': '/',
    };
  }

  String _resolve(SmbSession session, String path) {
    if (path.isEmpty || path == '/') return session.uncRoot;
    var relative = path.startsWith('/') ? path.substring(1) : path;
    // Client gửi path đã encode (vd %E1%BA%A3n) -> giải mã trước khi dùng.
    try {
      relative = Uri.decodeComponent(relative);
    } catch (_) {}
    return '${session.uncRoot}\\${relative.replaceAll('/', '\\')}';
  }

  List<Map<String, dynamic>> list(String sessionId, String path) {
    final session = _sessions[sessionId];
    if (session == null) throw Exception('Phiên SMB không còn tồn tại');
    final dir = Directory(_resolve(session, path));
    if (!dir.existsSync()) throw Exception('Thư mục không tồn tại: $path');

    final items = <Map<String, dynamic>>[];
    try {
      for (final entity in dir.listSync(followLinks: false)) {
        final name = entity.uri.pathSegments.where((s) => s.isNotEmpty).last;
        final isDir = FileSystemEntity.isDirectorySync(entity.path);
        int size = 0;
        if (!isDir) {
          try {
            final stat = entity.statSync();
            size = stat.size < 0 ? 0 : stat.size;
          } catch (_) {}
        }
        final child = path == '/'
            ? '/${Uri.encodeComponent(name)}'
            : '$path/${Uri.encodeComponent(name)}';
        items.add(<String, dynamic>{
          'name': name,
          'path': child,
          'type': isDir ? 'dir' : 'file',
          'size': size,
        });
      }
    } catch (e) {
      throw Exception('Không đọc được thư mục: $e');
    }
    items.sort((a, b) => (a['type'] == 'dir' ? 0 : 1)
        .compareTo(b['type'] == 'dir' ? 0 : 1));
    return items;
  }

  bool hasSession(String sessionId) => _sessions.containsKey(sessionId);

  String resolvePath(String sessionId, String path) {
    final session = _sessions[sessionId];
    if (session == null) throw Exception('Phiên SMB không còn tồn tại');
    return _resolve(session, path);
  }

  void disconnect(String sessionId) {
    final session = _sessions.remove(sessionId);
    if (session == null) return;
    try {
      Process.run('net', <String>['use', session.uncRoot, '/delete', '/yes']);
    } catch (_) {}
  }

  Future<void> uploadFile({
    required String sessionId,
    required String remoteDir,
    required String localPath,
  }) async {
    final source = File(localPath);
    if (!source.existsSync()) throw Exception('File local không tồn tại');
    final dir = Directory(resolvePath(sessionId, remoteDir));
    if (!dir.existsSync()) dir.createSync(recursive: true);
    final name = source.path.split(Platform.pathSeparator).last;
    final dest = File('${dir.path}${Platform.pathSeparator}$name');
    await source.copy(dest.path);
  }

  Future<void> remoteOp({
    required String sessionId,
    required String op,
    required String path,
    String? newPath,
  }) async {
    final session = _sessions[sessionId];
    if (session == null) throw Exception('Phiên SMB không còn tồn tại');
    final full = resolvePath(sessionId, path);
    switch (op) {
      case 'delete':
        final type = FileSystemEntity.typeSync(full);
        if (type == FileSystemEntityType.directory) {
          Directory(full).deleteSync(recursive: true);
        } else if (type == FileSystemEntityType.file) {
          File(full).deleteSync();
        } else {
          throw Exception('Không tìm thấy $full');
        }
        break;
      case 'mkdir':
        Directory(full).createSync(recursive: true);
        break;
      case 'rename':
        if (newPath == null || newPath.isEmpty) {
          throw Exception('Tên mới trống');
        }
        final dest = resolvePath(sessionId, newPath);
        if (File(full).existsSync()) {
          File(full).renameSync(dest);
        } else {
          Directory(full).renameSync(dest);
        }
        break;
      default:
        throw Exception('Thao tác không hỗ trợ: $op');
    }
  }

  String startDownload({
    required String sessionId,
    required String remotePath,
    required String name,
    required String saveDir,
  }) {
    final id = DateTime.now().microsecondsSinceEpoch.toString();
    final task = SmbDownloadTask(
      id: id,
      remotePath: _resolve(_sessions[sessionId]!, remotePath),
      name: name,
      saveDir: saveDir,
    );
    _tasks[id] = task;
    _queue.add(id);
    _pump();
    return id;
  }

  bool cancel(String id) {
    final task = _tasks[id];
    if (task == null) return false;
    _queue.remove(id);
    if (task.status == 'queued' || task.status == 'downloading') {
      task.status = 'cancelled';
    }
    return true;
  }

  void _pump() {
    while (_running < maxConcurrent && _queue.isNotEmpty) {
      final id = _queue.removeAt(0);
      final task = _tasks[id];
      if (task == null || task.status == 'cancelled') continue;
      _running++;
      _run(task).whenComplete(() {
        _running--;
        _pump();
      });
    }
  }

  Future<void> _run(SmbDownloadTask task) async {
    File? partFile;
    try {
      final source = File(task.remotePath);
      if (!source.existsSync()) throw Exception('File SMB không tồn tại');
      task.status = 'downloading';
      task.total = source.lengthSync();

      final target = File(
        '${task.saveDir}${Platform.pathSeparator}${task.name}',
      );
      await target.parent.create(recursive: true);
      partFile = File('${target.path}.part');
      if (partFile.existsSync()) partFile.deleteSync();
      final sink = partFile.openWrite();
      await for (final chunk in source.openRead()) {
        if (task.status == 'cancelled') break;
        sink.add(chunk);
        task.updateProgress(task.downloaded + chunk.length, task.total);
      }
      await sink.close();
      if (task.status == 'cancelled') {
        if (partFile.existsSync()) partFile.deleteSync();
        return;
      }
      if (task.total > 0 && task.downloaded < task.total) {
        if (partFile.existsSync()) partFile.deleteSync();
        throw Exception(
          'Sao chép không đủ: ${task.downloaded}/${task.total}',
        );
      }
      if (target.existsSync()) target.deleteSync();
      await partFile.rename(target.path);
      task.path = target.path;
      task.status = 'completed';
    } catch (e) {
      try {
        final part = partFile;
        if (part != null && part.existsSync()) part.deleteSync();
      } catch (_) {}
      if (task.status != 'cancelled') {
        task.status = 'failed';
        task.error = e.toString();
      }
    }
  }
}
