import 'logger.dart';
import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// FTP server thật, chạy ổn định: có idle timeout, dọn socket khi ngắt,
/// stream dữ liệu thay vì load toàn bộ file vào RAM, và retry bind cổng.
class FtpServer {
  final int port;
  final String root;
  final String localIp;
  final List<String> lanIps;
  final Duration idleTimeout;
  final int passivePortStart;
  final int passivePortEnd;
  final bool authEnabled;
  final String username;
  final String password;

  ServerSocket? _server;
  final Set<_FtpSession> _sessions = <_FtpSession>{};
  bool _stopping = false;

  FtpServer({
    required this.port,
    required this.root,
    required this.localIp,
    List<String>? lanIps,
    this.idleTimeout = const Duration(minutes: 5),
    this.passivePortStart = 2122,
    this.passivePortEnd = 2140,
    this.authEnabled = false,
    this.username = 'admin',
    this.password = '',
  }) : lanIps = lanIps ?? const <String>[];

  bool get isRunning => _server != null;
  int get clientCount => _sessions.length;
  int _passiveCursor = 0;

  int _nextPassivePort() {
    final span = passivePortEnd - passivePortStart + 1;
    if (span <= 0) return 0;
    final port = passivePortStart + (_passiveCursor % span);
    _passiveCursor = (_passiveCursor + 1) % span;
    return port;
  }

  Future<void> start() async {
    // Nếu vừa stop rồi start ngay, socket cũ có thể chưa kịp nhả cổng.
    for (var attempt = 0; attempt < 5; attempt++) {
      try {
        _server = await ServerSocket.bind(InternetAddress.anyIPv4, port);
        break;
      } on SocketException catch (e) {
        if (attempt == 4) rethrow;
        logPrint('[FTP] Cổng $port bận, thử lại lần ${attempt + 1}... ($e)');
        await Future<void>.delayed(Duration(milliseconds: 120 * (attempt + 1)));
      }
    }

    final server = _server!;
    server.listen(
      _onConnection,
      onError: (Object error) {
        logPrint('[FTP] Lỗi server socket: $error');
      },
    );
    logPrint('[FTP] Đang lắng nghe cổng $port (root: $root)');
  }

  Future<void> stop() async {
    _stopping = true;
    try {
      await _server?.close();
    } catch (_) {}
    _server = null;
    for (final session in _sessions.toList()) {
      session.forceClose();
    }
    _sessions.clear();
    _stopping = false;
    logPrint('[FTP] Đã dừng.');
  }

  void _onConnection(Socket socket) {
    if (_stopping) {
      socket.destroy();
      return;
    }
    logPrint(
      '[FTP] Client ${socket.remoteAddress.address}:${socket.remotePort} ket noi '
      '(tong ${_sessions.length + 1})',
    );
    late final _FtpSession session;
    session = _FtpSession(
      socket: socket,
      root: root,
      localIp: localIp,
      lanIps: lanIps,
      idleTimeout: idleTimeout,
      passivePortStart: passivePortStart,
      passivePortEnd: passivePortEnd,
      authEnabled: authEnabled,
      username: username,
      password: password,
      onReservePassivePort: () => _nextPassivePort(),
      onClosed: () => _sessions.remove(session),
    );
    _sessions.add(session);
    session.start();
  }
}

class _FtpSession {
  final Socket socket;
  final String root;
  final String localIp;
  final List<String> lanIps;
  final Duration idleTimeout;
  final int passivePortStart;
  final int passivePortEnd;
  final bool authEnabled;
  final String username;
  final String password;
  final int Function() onReservePassivePort;
  final void Function() onClosed;

  /// IP dùng trong PASV: chọn IP cùng subnet với client (WiFi hoặc Ethernet).
  late final String pasvAddress;

  String? _loginUser;
  late bool _authenticated;
  final List<String> _cwd = <String>[];
  ServerSocket? _passive;
  Socket? _data;
  String? _activeAddress;
  int? _activePort;
  String _buffer = '';
  bool _closed = false;
  Future<void> _pending = Future<void>.value();
  Timer? _idleTimer;

  _FtpSession({
    required this.socket,
    required this.root,
    required this.localIp,
    required this.lanIps,
    required this.idleTimeout,
    required this.passivePortStart,
    required this.passivePortEnd,
    required this.authEnabled,
    required this.username,
    required this.password,
    required this.onReservePassivePort,
    required this.onClosed,
  }) {
    pasvAddress = _pickPasvAddress();
    _authenticated = !authEnabled;
  }

  String _pickPasvAddress() {
    // Ưu tiên IP đã chọn làm mặc định (WiFi) rồi mới tới các IP khác.
    final ordered = <String>[localIp, ...lanIps.where((ip) => ip != localIp)];
    final remote = socket.remoteAddress.address.split('.');
    if (remote.length == 4) {
      for (final ip in ordered) {
        final parts = ip.split('.');
        if (parts.length == 4 &&
            parts[0] == remote[0] &&
            parts[1] == remote[1] &&
            parts[2] == remote[2]) {
          return ip;
        }
      }
      // Cùng /16 (vd điện thoại 192.168.2.x, WiFi PC 192.168.1.4).
      for (final ip in ordered) {
        final parts = ip.split('.');
        if (parts.length == 4 &&
            parts[0] == remote[0] &&
            parts[1] == remote[1]) {
          return ip;
        }
      }
    }
    return localIp;
  }

  void start() {
    _resetIdle();
    _send('220 PC NetShare FTP Server ready');
    socket.listen(
      _onData,
      onError: (Object error) {
        logPrint('[FTP] Lỗi kết nối điều khiển: $error');
        _close();
      },
      onDone: _close,
    );
  }

  void forceClose() {
    _close();
    try {
      socket.destroy();
    } catch (_) {}
  }

  void _close() {
    if (_closed) return;
    _closed = true;
    _idleTimer?.cancel();
    _idleTimer = null;
    _passive?.close();
    _passive = null;
    _data?.destroy();
    _data = null;
    onClosed();
  }

  void _resetIdle() {
    _idleTimer?.cancel();
    _idleTimer = Timer(idleTimeout, () async {
      await _send('421 Connection idle for too long, closing.');
      _close();
      try {
        socket.destroy();
      } catch (_) {}
    });
  }

  Future<void> _send(String line) async {
    if (_closed) return;
    try {
      // FTP requires CRLF; writeln() chỉ gửi \n làm client không parse được.
      socket.write('$line\r\n');
      await socket.flush();
    } catch (_) {
      _close();
    }
  }

  void _onData(List<int> data) {
    if (_closed) return;
    _resetIdle();

    try {
      // Phải decode UTF-8: từng byte là một code point (Latin-1) sẽ làm méo
      // tên file tiếng Việt trong lệnh RETR/STOR/CWD.
      _buffer += utf8.decode(data, allowMalformed: true);
    } catch (_) {
      _buffer = '';
      return;
    }

    // Chống client gửi một dòng khổng lồ không có CRLF.
    if (_buffer.length > 16 * 1024 && !_buffer.contains('\n')) {
      _buffer = '';
      _send('500 Command line too long');
      return;
    }

    while (!_closed) {
      final crlf = _buffer.indexOf('\r\n');
      final lf = _buffer.indexOf('\n');
      final int end;
      final int next;
      if (crlf >= 0 && (lf < 0 || crlf <= lf)) {
        end = crlf;
        next = crlf + 2;
      } else if (lf >= 0) {
        end = lf;
        next = lf + 1;
      } else {
        break;
      }
      final line = _buffer.substring(0, end).trim();
      _buffer = _buffer.substring(next);
      if (line.isEmpty) continue;

      // Tuần tự hóa lệnh: tránh PASV/LIST bị xử lý đồng thời.
      _pending = _pending.then((_) => _handle(line)).catchError((Object error) async {
        await _send('451 Error: $error');
      });
    }
  }

  Future<void> _handle(String raw) async {
    final space = raw.indexOf(' ');
    final cmd = (space < 0 ? raw : raw.substring(0, space)).toUpperCase();
    final arg = space < 0 ? '' : raw.substring(space + 1).trim();

    if (cmd != 'PASS' &&
        const <String>{
          'USER', 'PASV', 'EPSV', 'PORT', 'EPRT', 'CWD', 'LIST', 'MLSD',
          'RETR', 'STOR', 'QUIT', 'AUTH',
        }.contains(cmd)) {
      logPrint('[FTP] ${socket.remoteAddress.address} > $cmd $arg');
    }

    const allowedBeforeLogin = <String>{
      'USER', 'PASS', 'QUIT', 'OPTS', 'SYST', 'FEAT', 'NOOP', 'CLNT',
    };
    if (!_authenticated && !allowedBeforeLogin.contains(cmd)) {
      await _send('530 Please login with USER and PASS.');
      return;
    }

    try {
      switch (cmd) {
        case 'USER':
          _loginUser = arg;
          await _send('331 Password required for $arg');
          break;
        case 'PASS':
          if (!authEnabled) {
            _authenticated = true;
            await _send('230 Logged in. Welcome to PC NetShare.');
          } else if (_loginUser == username && arg == password) {
            _authenticated = true;
            await _send('230 Logged in. Welcome to PC NetShare.');
          } else {
            _authenticated = false;
            await _send('530 Login incorrect. Wrong user or password.');
          }
          break;
        case 'SYST':
          await _send('215 UNIX Type: L8');
          break;
        case 'FEAT':
          await _send('211-Features:');
          await _send(' UTF8');
          await _send(' PASV');
          await _send(' EPSV');
          await _send(' MLST Type*;Size*;Modify*;');
          await _send(' MDTM');
          await _send(' SIZE');
          await _send('211 End');
          break;
        case 'OPTS':
        case 'NOOP':
        case 'CLNT':
          await _send('200 OK');
          break;
        case 'AUTH':
          await _send('502 FTPS/TLS khong duoc ho tro. Chon plain FTP.');
          break;
        case 'STAT':
          await _send('211 PC NetShare FTP server OK');
          break;
        case 'TYPE':
          await _send('200 Type set to ${arg.isEmpty ? 'I' : arg.toUpperCase()}');
          break;
        case 'PWD':
        case 'XPWD':
          await _send('257 "/${_cwd.join('/')}"');
          break;
        case 'CWD':
        case 'XCWD':
          final resolved = _resolve(arg);
          final dir = Directory(resolved);
          if (await dir.exists()) {
            final rootSegments = _segments(root);
            final relative = _segments(resolved).skip(rootSegments.length);
            _cwd
              ..clear()
              ..addAll(relative);
            await _send('250 Directory changed');
          } else {
            await _send('550 Directory not found');
          }
          break;
        case 'CDUP':
          if (_cwd.isNotEmpty) _cwd.removeLast();
          await _send('250 Directory changed to parent');
          break;
        case 'PASV':
          await _openPassive(extended: false);
          break;
        case 'EPSV':
          await _openPassive(extended: true);
          break;
        case 'PORT':
          if (_parsePort(arg)) {
            await _send('200 PORT command successful');
          } else {
            await _send('501 Invalid PORT');
          }
          break;
        case 'EPRT':
          if (_parseEprt(arg)) {
            await _send('200 EPRT command successful');
          } else {
            await _send('501 Invalid EPRT');
          }
          break;
        case 'ABOR':
          await _abortTransfer();
          break;
        case 'LIST':
        case 'NLST':
          await _list(arg, detailed: cmd == 'LIST');
          break;
        case 'MLSD':
          await _mlsd(arg);
          break;
        case 'MLST':
          await _mlst(arg);
          break;
        case 'RETR':
          await _retrieve(arg);
          break;
        case 'STOR':
          await _store(arg);
          break;
        case 'MKD':
          final dir = Directory(_resolve(arg));
          if (await dir.exists()) {
            await _send('550 Already exists');
          } else {
            await dir.create(recursive: true);
            await _send('257 "$arg" created');
          }
          break;
        case 'RMD':
          final dir = Directory(_resolve(arg));
          if (await dir.exists()) {
            await dir.delete(recursive: true);
            await _send('250 Directory removed');
          } else {
            await _send('550 Directory not found');
          }
          break;
        case 'DELE':
          final file = File(_resolve(arg));
          if (await file.exists()) {
            await file.delete();
            await _send('250 File deleted');
          } else {
            await _send('550 File not found');
          }
          break;
        case 'SIZE':
          final file = File(_resolve(arg));
          if (await file.exists()) {
            await _send('213 ${await file.length()}');
          } else {
            await _send('550 File not found');
          }
          break;
        case 'MDTM':
          final file = File(_resolve(arg));
          if (await file.exists()) {
            final modified = (await file.lastModified()).toUtc().toIso8601String();
            await _send('213 ${modified.substring(0, 15)}');
          } else {
            await _send('550 File not found');
          }
          break;
        case 'QUIT':
          await _send('221 Goodbye');
          _close();
          try {
            socket.destroy();
          } catch (_) {}
          break;
        default:
          await _send('502 Command "$cmd" not implemented');
      }
    } catch (e) {
      await _send('451 Error: $e');
    }
  }

  /// Active mode: chấp nhận chính IP client hoặc cùng /24 (tránh FTP bounce).
  bool _isAllowedActiveHost(String host) {
    final remote = socket.remoteAddress.address;
    if (host == remote) return true;
    final a = remote.split('.');
    final b = host.split('.');
    return a.length == 4 &&
        b.length == 4 &&
        a[0] == b[0] &&
        a[1] == b[1] &&
        a[2] == b[2];
  }

  bool _parsePort(String arg) {
    final parts = arg.split(',');
    if (parts.length != 6) return false;
    final nums = parts.map((p) => int.tryParse(p)).toList();
    if (nums.any((n) => n == null || n < 0 || n > 255)) return false;
    final host = '${nums[0]}.${nums[1]}.${nums[2]}.${nums[3]}';
    final port = (nums[4]! << 8) | nums[5]!;
    if (port <= 0 || port > 65535) return false;
    if (!_isAllowedActiveHost(host)) return false;
    _activeAddress = host;
    _activePort = port;
    return true;
  }

  bool _parseEprt(String arg) {
    final parts = arg.split('|');
    if (parts.length < 5 || parts[1] != '1') return false;
    final host = parts[2];
    final port = int.tryParse(parts[3]);
    if (port == null || port <= 0 || port > 65535) return false;
    if (!_isAllowedActiveHost(host)) return false;
    _activeAddress = host;
    _activePort = port;
    return true;
  }

  Future<void> _openPassive({required bool extended}) async {
    try {
      await _passive?.close();
    } catch (_) {}
    _activeAddress = null;
    _activePort = null;

    ServerSocket? bound;
    final span = passivePortEnd - passivePortStart + 1;
    for (var i = 0; i < span && bound == null; i++) {
      final port = onReservePassivePort();
      if (port <= 0) break;
      try {
        bound = await ServerSocket.bind(InternetAddress.anyIPv4, port);
      } catch (_) {
        // Cổng đang bận (phiên khác) -> thử cổng tiếp theo.
      }
    }
    // Fallback nếu toàn bộ dải bận.
    bound ??= await ServerSocket.bind(InternetAddress.anyIPv4, 0);
    _passive = bound;
    final port = bound.port;
    logPrint(
      '[FTP] PASV cho ${socket.remoteAddress.address}: '
      'data qua $pasvAddress:$port',
    );

    if (extended) {
      await _send('229 Entering Extended Passive Mode (|||$port|)');
    } else {
      // Quan trọng: dùng IP của card mạng mà client đã kết nối tới,
      // không dùng IP cố định (máy có cả Ethernet 192.168.11.x và WiFi 192.168.1.x).
      final address = pasvAddress.replaceAll('.', ',');
      await _send('227 Entering Passive Mode ($address,${port >> 8},${port & 0xFF})');
    }
  }

  Future<void> _abortTransfer() async {
    try {
      await _data?.close();
    } catch (_) {}
    try {
      await _passive?.close();
    } catch (_) {}
    _data = null;
    _passive = null;
    await _send('226 Transfer aborted');
  }

  Future<Socket?> _openDataConnection() async {
    if (_passive == null) {
      if (_activeAddress != null && _activePort != null) {
        await _send('150 Opening data connection');
        try {
          final data = await Socket.connect(
            _activeAddress!,
            _activePort!,
            timeout: const Duration(seconds: 8),
          );
          _data = data;
          return data;
        } catch (_) {
          await _send('425 Cannot open active data connection');
          return null;
        }
      }
      await _send('425 Use PASV, EPSV, PORT or EPRT first');
      return null;
    }
    await _send('150 Opening data connection');
    try {
      final data = await _passive!.first.timeout(const Duration(seconds: 20));
      _data = data;
      return data;
    } catch (_) {
      await _closeDataQuietly();
      await _send('425 Cannot open data connection');
      return null;
    }
  }

  Future<void> _closeDataQuietly([Socket? data]) async {
    try {
      await (data ?? _data)?.close();
    } catch (_) {}
    try {
      await _passive?.close();
    } catch (_) {}
    _data = null;
    _passive = null;
    _activeAddress = null;
    _activePort = null;
  }

  Future<void> _finishData([Socket? data]) async {
    try {
      await (data ?? _data)?.close();
    } catch (_) {}
    try {
      await _passive?.close();
    } catch (_) {}
    _data = null;
    _passive = null;
    _activeAddress = null;
    _activePort = null;
    await _send('226 Transfer complete');
  }

  Future<void> _list(String arg, {required bool detailed}) async {
    final target = arg.isEmpty ? _resolve('') : _resolve(arg);
    final dir = FileSystemEntity.isDirectorySync(target) ? Directory(target) : File(target).parent;
    if (!dir.existsSync()) {
      await _send('550 Directory not found');
      return;
    }

    final lines = <String>[];
    try {
      for (final e in dir.listSync(followLinks: false)) {
        final name = e.uri.pathSegments.where((s) => s.isNotEmpty).last;
        if (detailed) {
          lines.add(_unixListLine(e, name));
        } else {
          lines.add(name);
        }
      }
    } catch (_) {}

    final data = await _openDataConnection();
    if (data == null) return;
    try {
      data.write('${lines.join('\r\n')}\r\n');
      await _finishData(data);
    } catch (e) {
      await _closeDataQuietly(data);
      await _send('550 List failed: $e');
    }
  }

  /// Dòng LIST theo chuẩn Unix: "drwxr-xr-x 1 owner group     0 Nov 21 20:00 name"
  /// (Windows Explorer / FileZilla chỉ parse được dạng này, không phải ISO date).
  String _unixListLine(FileSystemEntity entity, String name) {
    final isDir = _isDirectory(entity);
    final perms = isDir ? 'drwxr-xr-x' : '-rw-r--r--';
    var size = 0;
    var modified = DateTime.fromMillisecondsSinceEpoch(0);
    try {
      final stat = entity.statSync();
      size = isDir ? 0 : stat.size;
      if (size < 0) size = 0;
      modified = stat.modified;
    } catch (_) {}

    const months = <String>[
      'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
    ];
    final month = months[modified.month - 1];
    final day = modified.day.toString().padLeft(2);
    final hour = modified.hour.toString().padLeft(2, '0');
    final minute = modified.minute.toString().padLeft(2, '0');
    return '$perms 1 owner group ${size.toString().padLeft(8)} '
        '$month $day $hour:$minute $name';
  }

  /// Dòng MLSD (RFC 3659) cho client hiện đại.
  String _mlsdLine(FileSystemEntity entity, String name) {
    final isDir = _isDirectory(entity);
    var size = 0;
    var modified = DateTime.fromMillisecondsSinceEpoch(0);
    try {
      final stat = entity.statSync();
      size = isDir ? 0 : stat.size;
      if (size < 0) size = 0;
      modified = stat.modified;
    } catch (_) {}
    return 'type=${isDir ? 'dir' : 'file'};size=$size;modify=${_factTime(modified)}; $name';
  }

  String _factTime(DateTime time) {
    String two(int value) => value.toString().padLeft(2, '0');
    return '${time.year}${two(time.month)}${two(time.day)}'
        '${two(time.hour)}${two(time.minute)}${two(time.second)}';
  }

  bool _isDirectory(FileSystemEntity entity) =>
      entity is Directory || FileSystemEntity.isDirectorySync(entity.path);

  Future<void> _mlsd(String arg) async {
    final target = arg.isEmpty ? _resolve('') : _resolve(arg);
    final dir = FileSystemEntity.isDirectorySync(target)
        ? Directory(target)
        : File(target).parent;
    if (!dir.existsSync()) {
      await _send('550 Directory not found');
      return;
    }
    final lines = <String>[];
    try {
      for (final e in dir.listSync(followLinks: false)) {
        final name = e.uri.pathSegments.where((s) => s.isNotEmpty).last;
        lines.add(_mlsdLine(e, name));
      }
    } catch (_) {}

    final data = await _openDataConnection();
    if (data == null) return;
    try {
      data.write('${lines.join('\r\n')}\r\n');
      await _finishData(data);
    } catch (e) {
      await _closeDataQuietly(data);
      await _send('550 List failed: $e');
    }
  }

  Future<void> _mlst(String arg) async {
    final path = arg.isEmpty ? _resolve('') : _resolve(arg);
    final type = FileSystemEntity.typeSync(path);
    if (type == FileSystemEntityType.notFound) {
      await _send('550 Not found');
      return;
    }
    final entity = type == FileSystemEntityType.directory
        ? Directory(path)
        : File(path) as FileSystemEntity;
    final name = path.split(RegExp(r'[\\/]+')).where((s) => s.isNotEmpty).last;
    await _send('250-Listing $arg');
    await _send(' ${_mlsdLine(entity, name)}');
    await _send('250 End');
  }

  Future<void> _retrieve(String arg) async {
    final file = File(_resolve(arg));
    if (!file.existsSync()) {
      await _send('550 File not found');
      return;
    }
    final data = await _openDataConnection();
    if (data == null) return;
    try {
      await file.openRead().pipe(data);
      await _finishData(null);
    } catch (e) {
      await _closeDataQuietly(data);
      await _send('550 Transfer failed: $e');
    }
  }

  Future<void> _store(String arg) async {
    final target = File(_resolve(arg));
    final data = await _openDataConnection();
    if (data == null) return;
    try {
      await target.parent.create(recursive: true);
      final sink = target.openWrite();
      try {
        // Stream trực tiếp vào đĩa, không giữ cả file trong RAM.
        await sink.addStream(data);
        await sink.close();
      } catch (_) {
        await sink.close();
        rethrow;
      }
      await _finishData(data);
    } catch (e) {
      await _closeDataQuietly(data);
      await _send('550 Transfer failed: $e');
    }
  }

  List<String> _segments(String path) =>
      path.split(RegExp(r'[\\/]+')).where((s) => s.isNotEmpty).toList();

  String _resolve(String arg) {
    final rootSegments = _segments(root);
    final parts = <String>[...rootSegments, ..._cwd];

    if (arg.isNotEmpty) {
      if (arg.startsWith('/') || arg.startsWith('\\')) {
        parts
          ..clear()
          ..addAll(rootSegments);
      }
      for (final segment in _segments(arg)) {
        if (segment == '.') continue;
        if (segment == '..') {
          if (parts.length > rootSegments.length) parts.removeLast();
        } else {
          parts.add(segment);
        }
      }
    }

    final normalized = parts.join('/');
    if (!normalized.startsWith(rootSegments.join('/'))) return root;
    if (parts.isEmpty) return root;
    if (Platform.isWindows) {
      return '${parts.first}${Platform.pathSeparator}${parts.skip(1).join(Platform.pathSeparator)}';
    }
    return '${Platform.pathSeparator}${parts.join(Platform.pathSeparator)}';
  }
}
