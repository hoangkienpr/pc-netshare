import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// Phiên FTP tới server từ xa (dùng cho tab FTP Client của dashboard).
class RemoteFtpSession {
  final Socket socket;
  final String _host;
  String _buf = '';
  final List<Completer<String>> _waiters = <Completer<String>>[];
  final List<String> _multiline = <String>[];
  final List<String> _responses = <String>[];
  StreamSubscription<List<int>>? _subscription;

  RemoteFtpSession._(this.socket, this._host);

  static Future<RemoteFtpSession> connect({
    required String host,
    required int port,
    required String user,
    required String password,
  }) async {
    final socket = await Socket.connect(
      host,
      port,
      timeout: const Duration(seconds: 10),
    );
    final session = RemoteFtpSession._(socket, host);
    session._listen();
    await session._readResponse(); // 220 greeting
    await session.send('USER ${user.isEmpty ? 'anonymous' : user}');
    await session.send(
      'PASS ${password.isEmpty ? 'anonymous' : password}',
      expect: 230,
    );
    return session;
  }

  void _listen() {
    _subscription = socket.listen(
      (data) {
        _buf += utf8.decode(data, allowMalformed: true);
        while (_buf.contains('\r\n')) {
          final index = _buf.indexOf('\r\n');
          final line = _buf.substring(0, index);
          _buf = _buf.substring(index + 2);
          _dispatchLine(line.trimRight());
        }
      },
      onError: (_) => _closeWaiters(),
      onDone: _closeWaiters,
    );
  }

  void _closeWaiters() {
    for (final waiter in _waiters) {
      if (!waiter.isCompleted) waiter.completeError('Kết nối FTP đã đóng');
    }
    _waiters.clear();
  }

  Future<String> _readResponse() {
    if (_responses.isNotEmpty) {
      return Future<String>.value(_responses.removeAt(0));
    }
    final completer = Completer<String>();
    _waiters.add(completer);
    return completer.future.timeout(const Duration(seconds: 25));
  }

  void _dispatchLine(String line) {
    _multiline.add(line);
    if (line.length >= 4 && line[3] == ' ') {
      final response = _multiline.join('\n');
      _multiline.clear();
      if (_waiters.isNotEmpty) {
        final waiter = _waiters.removeAt(0);
        if (!waiter.isCompleted) waiter.complete(response);
      } else {
        // Response đến trước khi gọi _readResponse (vd 226 sau LIST) -> lưu lại.
        _responses.add(response);
      }
    }
  }

  Future<String> send(String command, {int? expect}) async {
    final future = _readResponse();
    socket.write('$command\r\n');
    await socket.flush();
    final response = await future;
    if (expect != null && !response.startsWith('$expect')) {
      throw Exception(response);
    }
    return response;
  }

  Future<Socket> _openDataConnection() async {
    final response = await send('PASV');
    final match = RegExp(r'\((\d+),(\d+),(\d+),(\d+),(\d+),(\d+)\)')
        .firstMatch(response);
    if (match == null) throw Exception('Không parse được PASV: $response');
    var host = '${match.group(1)}.${match.group(2)}.${match.group(3)}.${match.group(4)}';
    if (host == '0.0.0.0' || host == '127.0.0.1') host = _host;
    final port = (int.parse(match.group(5)!) << 8) + int.parse(match.group(6)!);
    return Socket.connect(host, port, timeout: const Duration(seconds: 10));
  }

  Future<List<Map<String, dynamic>>> list(String path) async {
    final target = path.isEmpty ? '/' : path;
    // Luôn gửi CWD (kể cả "/"): nếu bỏ qua, phiên vẫn đứng ở thư mục con
    // cũ -> nút "Thư mục cha" không có tác dụng.
    try {
      await send('CWD $target', expect: 250);
    } catch (_) {
      return <Map<String, dynamic>>[];
    }
    final data = await _openDataConnection();
    final response = await send('LIST');
    if (!response.startsWith('150') && !response.startsWith('125')) {
      data.destroy();
      throw Exception(response);
    }
    final bytes = await data
        .timeout(const Duration(seconds: 15))
        .expand((chunk) => chunk)
        .toList();
    data.destroy();
    await _readResponse(); // 226

    final listing = utf8.decode(bytes, allowMalformed: true);
    final items = <Map<String, dynamic>>[];
    for (final line in listing.split('\n')) {
      final trimmed = line.trimRight();
      if (!trimmed.startsWith('d') && !trimmed.startsWith('-')) continue;
      final parts = trimmed.trim().split(RegExp(r'\s+'));
      if (parts.length < 9) continue;
      final isDir = parts[0].startsWith('d');
      final size = int.tryParse(parts[4]) ?? 0;
      final name = parts.sublist(8).join(' ');
      if (name.isEmpty) continue;
      final child = target == '/'
          ? '/${Uri.encodeComponent(name)}'
          : '$target/${Uri.encodeComponent(name)}';
      items.add(<String, dynamic>{
        'name': name,
        'path': child,
        'type': isDir ? 'dir' : 'file',
        'size': size < 0 ? 0 : size,
      });
    }
    items.sort((a, b) => (a['type'] == 'dir' ? 0 : 1)
        .compareTo(b['type'] == 'dir' ? 0 : 1));
    return items;
  }

  /// Mở kết nối dữ liệu RETR và trả về socket để stream trực tiếp.
  Future<Socket> openRetrieval(String remotePath) async {
    // Cả server FTP PC và điện thoại đều hiểu RETR đường dẫn tương đối tính
    // từ root. Gửi dạng "/dir/file" bị server điện thoại từ chối (550).
    final retrPath = remotePath
        .replaceAll('\\', '/')
        .replaceFirst(RegExp(r'^/+'), '');
    final data = await _openDataConnection();
    final response = await send('RETR $retrPath');
    if (!response.startsWith('150') && !response.startsWith('125')) {
      data.destroy();
      throw Exception(response);
    }
    return data;
  }

  Future<void> download({
    required String remotePath,
    required File targetFile,
    required void Function(int downloaded, int total) onProgress,
  }) async {
    final data = await openRetrieval(remotePath);
    await targetFile.parent.create(recursive: true);
    final sink = targetFile.openWrite();
    var downloaded = 0;
    try {
      await for (final chunk in data.timeout(const Duration(seconds: 120))) {
        sink.add(chunk);
        downloaded += chunk.length;
        onProgress(downloaded, downloaded);
      }
      await sink.close();
    } catch (e) {
      await sink.close();
      rethrow;
    }
    data.destroy();
    await _readResponse(); // 226
  }

  /// Upload file từ PC lên server FTP (STOR), stream trực tiếp không đọc hết RAM.
  Future<void> upload({
    required String remoteDir,
    required File file,
    required void Function(int sent, int total) onProgress,
  }) async {
    final target = remoteDir.isEmpty ? '/' : remoteDir;
    await send('CWD $target', expect: 250);
    final data = await _openDataConnection();
    final name = file.path.split(Platform.pathSeparator).last;
    final response = await send('STOR $name');
    if (!response.startsWith('150') && !response.startsWith('125')) {
      data.destroy();
      throw Exception(response);
    }
    final total = file.lengthSync();
    var sent = 0;
    try {
      await for (final chunk in file.openRead()) {
        data.add(chunk);
        sent += chunk.length;
        onProgress(sent, total);
      }
      await data.flush();
    } finally {
      data.destroy();
    }
    final done = await _readResponse();
    if (!done.startsWith('2')) throw Exception(done);
  }

  Future<void> deleteFile(String remotePath) async {
    final response = await send('DELE $remotePath');
    if (response.startsWith('2')) return;
    // DELE chỉ xóa file; thư mục cần RMD.
    final dirResponse = await send('RMD $remotePath');
    if (!dirResponse.startsWith('2')) throw Exception(dirResponse);
  }

  Future<void> makeDirectory(String remotePath) async {
    final response = await send('MKD $remotePath');
    if (!response.startsWith('2')) throw Exception(response);
  }

  Future<void> renameFile(String from, String to) async {
    final first = await send('RNFR $from');
    if (!first.startsWith('3')) throw Exception(first);
    final second = await send('RNTO $to');
    if (!second.startsWith('2')) throw Exception(second);
  }

  Future<void> finishTransfer() async {
    await _readResponse(); // 226
  }

  void dispose() {
    _subscription?.cancel();
    try {
      socket.destroy();
    } catch (_) {}
  }
}

/// Task tải FTP (cùng shape JSON với HTTP task để dùng chung UI).
class FtpDownloadTask {
  final String id;
  final String sessionId;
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

  FtpDownloadTask({
    required this.id,
    required this.sessionId,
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

/// Quản lý phiên + tải song song FTP.
class FtpClientService {
  static const int maxConcurrent = 4;

  final Map<String, RemoteFtpSession> _sessions =
      <String, RemoteFtpSession>{};
  final Map<String, Map<String, dynamic>> _credentials =
      <String, Map<String, dynamic>>{};
  final Map<String, FtpDownloadTask> _tasks = <String, FtpDownloadTask>{};
  final List<String> _queue = <String>[];
  int _running = 0;

  Future<Map<String, dynamic>> connect({
    required String host,
    required int port,
    required String user,
    required String password,
  }) async {
    final session = await RemoteFtpSession.connect(
      host: host,
      port: port,
      user: user,
      password: password,
    );
    final id = DateTime.now().microsecondsSinceEpoch.toString();
    _sessions[id] = session;
    _credentials[id] = <String, dynamic>{
      'host': host,
      'port': port,
      'user': user,
      'password': password,
    };
    return <String, dynamic>{'sessionId': id, 'currentPath': '/'};
  }

  String _decodePath(String path) {
    try {
      return Uri.decodeComponent(path);
    } catch (_) {
      return path;
    }
  }

  Future<List<Map<String, dynamic>>> list(String sessionId, String path) async {
    final session = _sessions[sessionId];
    if (session == null) throw Exception('Phiên FTP không còn tồn tại');
    return session.list(_decodePath(path));
  }

  /// Tải file FTP về một file tạm (dùng để xem media inline).
  Future<File> downloadToTemp(String sessionId, String remotePath) async {
    final credentials = _credentials[sessionId];
    if (credentials == null) throw Exception('Phiên FTP không còn tồn tại');
    final session = await RemoteFtpSession.connect(
      host: credentials['host'] as String,
      port: credentials['port'] as int,
      user: credentials['user'] as String,
      password: credentials['password'] as String,
    );
    try {
      final remoteName = remotePath.split('/').where((s) => s.isNotEmpty).last;
      final ext = remoteName.contains('.')
          ? '.${remoteName.split('.').last}'
          : '.bin';
      final file = File(
        '${Directory.systemTemp.path}${Platform.pathSeparator}'
        'pcnetshare_ftp_preview_${DateTime.now().microsecondsSinceEpoch}$ext',
      );
      await session.download(
        remotePath: _decodePath(remotePath),
        targetFile: file,
        onProgress: (_, _) {},
      );
      return file;
    } finally {
      session.dispose();
    }
  }

  void disconnect(String sessionId) {
    _sessions[sessionId]?.dispose();
    _sessions.remove(sessionId);
    _credentials.remove(sessionId);
  }

  List<Map<String, dynamic>> get tasks =>
      _tasks.values.map((t) => t.toJson()).toList();

  Map<String, dynamic>? credentialsFor(String id) => _credentials[id];

  /// Tạo phiên mới để stream file (dùng cho trình phát video).
  Future<RemoteFtpSession> sessionFor(String id) async {
    final credentials = _credentials[id];
    if (credentials == null) throw Exception('Phiên FTP không còn tồn tại');
    return RemoteFtpSession.connect(
      host: credentials['host'] as String,
      port: credentials['port'] as int,
      user: credentials['user'] as String,
      password: credentials['password'] as String,
    );
  }

  /// Upload dùng phiên riêng để không xen lệnh với phiên đang duyệt.
  Future<void> uploadFile({
    required String sessionId,
    required String remoteDir,
    required String localPath,
    void Function(int, int)? onProgress,
  }) async {
    final file = File(localPath);
    if (!file.existsSync()) throw Exception('File local không tồn tại');
    final session = await sessionFor(sessionId);
    try {
      await session.upload(
        remoteDir: _decodePath(remoteDir),
        file: file,
        onProgress: onProgress ?? (_, _) {},
      );
    } finally {
      session.dispose();
    }
  }

  Future<void> remoteOp({
    required String sessionId,
    required String op,
    required String path,
    String? newPath,
  }) async {
    final session = await sessionFor(sessionId);
    try {
      final p = _decodePath(path);
      switch (op) {
        case 'delete':
          await session.deleteFile(p);
          break;
        case 'mkdir':
          await session.makeDirectory(p);
          break;
        case 'rename':
          if (newPath == null || newPath.isEmpty) {
            throw Exception('Tên mới trống');
          }
          await session.renameFile(p, _decodePath(newPath));
          break;
        default:
          throw Exception('Thao tác không hỗ trợ: $op');
      }
    } finally {
      session.dispose();
    }
  }

  String startDownload({
    required String sessionId,
    required String remotePath,
    required String name,
    required String saveDir,
  }) {
    final id = DateTime.now().microsecondsSinceEpoch.toString();
    final task = FtpDownloadTask(
      id: id,
      sessionId: sessionId,
      remotePath: _decodePath(remotePath),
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

  Future<void> _run(FtpDownloadTask task) async {
    final credentials = _credentials[task.sessionId];
    if (credentials == null) {
      task.status = 'failed';
      task.error = 'Phiên FTP đã đóng';
      return;
    }
    RemoteFtpSession? session;
    File? partFile;
    try {
      // Mỗi task dùng một phiên riêng để lệnh PASV/RETR không bị xen kẽ.
      session = await RemoteFtpSession.connect(
        host: credentials['host'] as String,
        port: credentials['port'] as int,
        user: credentials['user'] as String,
        password: credentials['password'] as String,
      );
      task.status = 'downloading';
      final finalFile = File(
        '${task.saveDir}${Platform.pathSeparator}${task.name}',
      );
      partFile = File('${finalFile.path}.part');
      if (partFile.existsSync()) partFile.deleteSync();
      await session.download(
        remotePath: task.remotePath,
        targetFile: partFile,
        onProgress: task.updateProgress,
      );
      if (task.status == 'cancelled') {
        if (partFile.existsSync()) partFile.deleteSync();
        return;
      }
      if (finalFile.existsSync()) finalFile.deleteSync();
      await partFile.rename(finalFile.path);
      task.path = finalFile.path;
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
    } finally {
      session?.dispose();
    }
  }
}
