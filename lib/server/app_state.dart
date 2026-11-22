import 'logger.dart';
import 'dart:convert';
import 'dart:io';

import 'ftp_server.dart';
import 'smb_server.dart';

/// Single source of truth for everything the UI displays.
/// Configuration, history, messages and clipboard are persisted to disk so no
/// value in the app is a hard-coded placeholder.
class AppState {
  final String localIp;
  final int? boundHttpPort;
  late final File _configFile;

  final Map<String, dynamic> _config = <String, dynamic>{
    'ports': <String, dynamic>{
      'ftp': 2121,
      'http': 8080,
      'pclink': SmbServerManager.port,
    },
    'paths': <String, dynamic>{
      'ftp': Platform.isWindows ? 'C:\\' : (Platform.environment['HOME'] ?? '/'),
      'http': Platform.isWindows ? 'C:\\' : (Platform.environment['HOME'] ?? '/'),
      'pclink': Platform.isWindows ? 'C:\\' : (Platform.environment['HOME'] ?? '/'),
    },
    'running': <String, dynamic>{
      'ftp': true,
      'http': true,
      'pclink': false,
    },
  };

  final List<Map<String, dynamic>> _history = <Map<String, dynamic>>[];
  final List<Map<String, dynamic>> _messages = <Map<String, dynamic>>[];
  String _clipboard = '';
  String _clipboardUpdatedAt = '';
  int _httpHits = 0;
  int _unreadMessages = 0;

  FtpServer? _ftp;
  SmbServerManager? _pclink;

  late final List<String> _lanIps;
  String? _preferredIp;
  bool _ftpAuthEnabled = false;
  String _ftpUser = 'admin';
  String _ftpPassword = '';

  AppState({required this.localIp, this.boundHttpPort}) {
    _configFile = File(_configPath);
  }

  // ---------------------------------------------------------------- config IO

  String get _configPath {
    if (Platform.isWindows) {
      final appData = Platform.environment['APPDATA'];
      if (appData != null && appData.isNotEmpty) {
        return '$appData\\PCNetShare\\config.json';
      }
    }
    final home = Platform.environment['HOME'] ?? Directory.current.path;
    return '$home/.pc_netshare/config.json';
  }

  Map<String, dynamic> get _ports => _config['ports'] as Map<String, dynamic>;
  Map<String, dynamic> get _paths => _config['paths'] as Map<String, dynamic>;
  Map<String, dynamic> get _running => _config['running'] as Map<String, dynamic>;

  List<String> get lanIps => List<String>.unmodifiable(_lanIps);

  /// IP được dashboard dùng trong URL/QR (có thể do người dùng chọn).
  String get displayIp => _preferredIp ?? localIp;

  Future<Map<String, dynamic>> setFtpCredentials({
    required bool enabled,
    required String user,
    required String password,
  }) async {
    final trimmedUser = user.trim();
    if (enabled && trimmedUser.isEmpty) {
      return <String, dynamic>{
        'success': false,
        'error': 'Username không được trống khi bật xác thực',
      };
    }
    _ftpAuthEnabled = enabled;
    _ftpUser = trimmedUser.isEmpty ? 'admin' : trimmedUser;
    _ftpPassword = password;

    if (isRunning('ftp')) {
      try {
        await _stop('ftp');
        await _start('ftp');
      } catch (e) {
        await _save();
        return <String, dynamic>{
          'success': false,
          'error': 'Đã lưu nhưng không restart được FTP: $e',
        };
      }
    }
    await _save();
    return <String, dynamic>{
      'success': true,
      'ftpAuthEnabled': _ftpAuthEnabled,
      'ftpUser': _ftpUser,
      'message': enabled
          ? 'Đã bật xác thực. FTP yêu cầu $_ftpUser / ******'
          : 'Đã tắt xác thực (anonymous).',
    };
  }

  Future<Map<String, dynamic>> setPreferredIp(String ip) async {
    if (!_lanIps.contains(ip)) {
      return <String, dynamic>{'success': false, 'error': 'IP không hợp lệ: $ip'};
    }
    _preferredIp = ip;
    await _save();
    return <String, dynamic>{'success': true, 'ip': displayIp};
  }

  int portOf(String key) => int.tryParse(_ports[key].toString()) ?? 0;
  String pathOf(String key) => _paths[key]?.toString() ?? '';
  bool isRunning(String key) => _running[key] == true;

  Future<void> init() async {
    _lanIps = await _detectLanIps();
    await _load();
    // Cổng HTTP thật là cổng backend đang bind, không phải giá trị trong file config.
    if (boundHttpPort != null) _ports['http'] = boundHttpPort;
    // SMB dùng cổng 445 cố định của Windows, không phải 9090 như PC Link cũ.
    _ports['pclink'] = SmbServerManager.port;
    // Mặc định chia sẻ ổ có thư mục Music (thường là D:) để FTP client thấy media.
    if (_paths['ftp'] == 'C:\\' && Directory('D:\\Music').existsSync()) {
      _paths['ftp'] = 'D:\\';
    }
    for (final key in const <String>['ftp', 'pclink']) {
      if (isRunning(key)) {
        try {
          await _start(key);
        } catch (e) {
          logPrint('[WARN] Không thể khởi động $key: $e');
          _running[key] = false;
        }
      }
    }
    await _save();
  }

  Future<void> _load() async {
    if (!_configFile.existsSync()) return;
    try {
      final data = jsonDecode(await _configFile.readAsString()) as Map<String, dynamic>;

      final ports = data['ports'];
      if (ports is Map) {
        for (final key in const <String>['ftp', 'http', 'pclink']) {
          final value = int.tryParse(ports[key]?.toString() ?? '');
          if (value != null && value > 0 && value < 65536) _ports[key] = value;
        }
      }

      final paths = data['paths'];
      if (paths is Map) {
        for (final key in const <String>['ftp', 'http', 'pclink']) {
          final value = paths[key]?.toString();
          if (value != null && value.isNotEmpty) _paths[key] = value;
        }
      }

      final running = data['running'];
      if (running is Map) {
        for (final key in const <String>['ftp', 'http', 'pclink']) {
          _running[key] = running[key] == true;
        }
      }

      final history = data['history'];
      if (history is List) {
        for (final item in history) {
          if (item is Map) _history.add(Map<String, dynamic>.from(item));
        }
      }

      final messages = data['messages'];
      if (messages is List) {
        for (final item in messages) {
          if (item is Map) _messages.add(Map<String, dynamic>.from(item));
        }
      }

      _clipboard = data['clipboard']?.toString() ?? '';
      _clipboardUpdatedAt = data['clipboardUpdatedAt']?.toString() ?? '';
      final preferred = data['preferredIp']?.toString();
      if (preferred != null && preferred.isNotEmpty) _preferredIp = preferred;
      _ftpAuthEnabled = data['ftpAuthEnabled'] == true;
      _ftpUser = data['ftpUser']?.toString() ?? 'admin';
      _ftpPassword = data['ftpPassword']?.toString() ?? '';
      _unreadMessages =
          int.tryParse(data['unreadMessages']?.toString() ?? '') ?? 0;
    } catch (e) {
      logPrint('[WARN] Không đọc được cấu hình cũ: $e');
    }
  }

  Future<void> _save() async {
    try {
      await _configFile.parent.create(recursive: true);
      await _configFile.writeAsString(jsonEncode(<String, dynamic>{
        'ports': _ports,
        'paths': _paths,
        'running': _running,
        'history': _history,
        'messages': _messages.take(100).toList(),
        'clipboard': _clipboard,
        'clipboardUpdatedAt': _clipboardUpdatedAt,
        'preferredIp': _preferredIp,
        'ftpAuthEnabled': _ftpAuthEnabled,
        'ftpUser': _ftpUser,
        'ftpPassword': _ftpPassword,
        'unreadMessages': _unreadMessages,
      }));
    } catch (e) {
      logPrint('[WARN] Không lưu được cấu hình: $e');
    }
  }

  // ------------------------------------------------------------------- status

  void recordHttpHit() => _httpHits++;

  Future<List<String>> _detectLanIps() async {
    final ips = <String>[];
    try {
      for (final interface in await NetworkInterface.list()) {
        for (final address in interface.addresses) {
          if (address.type == InternetAddressType.IPv4 &&
              !address.isLoopback &&
              !address.address.startsWith('169.254')) {
            ips.add(address.address);
          }
        }
      }
    } catch (_) {}
    if (ips.isEmpty) ips.add(localIp);
    return ips;
  }

  Map<String, dynamic> status() => <String, dynamic>{
        'ip': displayIp,
        'preferredIp': displayIp,
        'lanIps': _lanIps,
        'detectedIp': localIp,
        'ftpRunning': isRunning('ftp'),
        'httpRunning': isRunning('http'),
        'pclinkRunning': isRunning('pclink'),
        'ftpPort': portOf('ftp'),
        'httpPort': portOf('http'),
        'pclinkPort': portOf('pclink'),
        'ftpPath': pathOf('ftp'),
        'httpPath': pathOf('http'),
        'pclinkPath': pathOf('pclink'),
        'pclinkUnc': '\\\\$displayIp\\${SmbServerManager.shareName}',
        'pclinkShareName': SmbServerManager.shareName,
        'ftpClients': _ftp?.clientCount ?? 0,
        'ftpAuthEnabled': _ftpAuthEnabled,
        'ftpUser': _ftpUser,
        'httpHits': _httpHits,
        'unreadMessages': _unreadMessages,
        'os': Platform.operatingSystem,
        'osVersion': Platform.operatingSystemVersion,
        'hostname': Platform.localHostname,
        'cpuCount': Platform.numberOfProcessors,
        'configFile': _configFile.path,
        'downloadDir': Platform.isWindows
            ? '${Platform.environment['USERPROFILE'] ?? r'C:\Users'}\\Downloads'
            : '${Platform.environment['HOME'] ?? '/tmp'}/Downloads',
        'serverTime': DateTime.now().toIso8601String(),
      };

  /// Ổ đĩa thật đang tồn tại trên máy (không hard-code C:/D:/E:/F:).
  List<String> drives() {
    if (Platform.isWindows) {
      final result = <String>[];
      for (var code = 65; code <= 90; code++) {
        final root = '${String.fromCharCode(code)}:\\';
        if (Directory(root).existsSync()) result.add(root);
      }
      return result;
    }
    return <String>['/', Platform.environment['HOME'] ?? '/'];
  }

  Map<String, dynamic> systemInfo() => <String, dynamic>{
        'hostname': Platform.localHostname,
        'os': Platform.operatingSystem,
        'osVersion': Platform.operatingSystemVersion,
        'cpuCount': Platform.numberOfProcessors,
        'localIp': displayIp,
        'lanIps': _lanIps,
        'httpHits': _httpHits,
        'ftpClients': _ftp?.clientCount ?? 0,
        'servers': <String, dynamic>{
          'ftp': isRunning('ftp'),
          'http': isRunning('http'),
          'pclink': isRunning('pclink'),
        },
        'ports': Map<String, dynamic>.from(_ports),
        'paths': Map<String, dynamic>.from(_paths),
        'uptimeSeconds': _startedAt.difference(DateTime.now()).inSeconds.abs(),
      };

  final DateTime _startedAt = DateTime.now();

  // ------------------------------------------------------------- server control

  Future<Map<String, dynamic>> toggle(String key, bool start) async {
    if (!_running.containsKey(key)) {
      return <String, dynamic>{'success': false, 'error': 'Server không hợp lệ: $key'};
    }
    try {
      if (key == 'http') {
        _running[key] = start;
      } else if (start) {
        await _start(key);
      } else {
        await _stop(key);
      }
      await _save();
      return <String, dynamic>{
        'success': true,
        'server': key,
        'running': isRunning(key),
      };
    } catch (e) {
      return <String, dynamic>{'success': false, 'error': e.toString()};
    }
  }

  Future<Map<String, dynamic>> updateConfig({
    required String server,
    int? port,
    String? path,
  }) async {
    if (!_ports.containsKey(server)) {
      return <String, dynamic>{'success': false, 'error': 'Server không hợp lệ: $server'};
    }
    if (port != null && (port < 1 || port > 65535)) {
      return <String, dynamic>{'success': false, 'error': 'Port không hợp lệ'};
    }
    if (server == 'http' &&
        port != null &&
        boundHttpPort != null &&
        port != boundHttpPort) {
      return <String, dynamic>{
        'success': false,
        'error': 'Backend đang bind cổng $boundHttpPort. Đổi PC_NETSHARE_PORT=$port rồi khởi động lại backend.',
      };
    }

    if (port != null) _ports[server] = port;
    if (path != null && path.trim().isNotEmpty) {
      final dir = Directory(path.trim());
      if (!dir.existsSync()) {
        return <String, dynamic>{'success': false, 'error': 'Thư mục không tồn tại: $path'};
      }
      _paths[server] = dir.path;
    }

    final wasRunning = isRunning(server);
    if (server != 'http' && wasRunning) {
      try {
        await _stop(server);
        await _start(server);
      } catch (e) {
        return <String, dynamic>{
          'success': false,
          'error': 'Đã lưu cấu hình nhưng không thể khởi động lại: $e',
        };
      }
    }
    await _save();
    return <String, dynamic>{
      'success': true,
      'message': server == 'http'
          ? 'Đã cập nhật thư mục gốc HTTP.'
          : 'Đã áp dụng cấu hình $server.',
      'status': status(),
    };
  }

  Future<void> _start(String key) async {
    switch (key) {
      case 'ftp':
        final server = FtpServer(
          port: portOf('ftp'),
          root: pathOf('ftp'),
          localIp: localIp,
          lanIps: lanIps,
          authEnabled: _ftpAuthEnabled,
          username: _ftpUser,
          password: _ftpPassword,
        );
        await server.start();
        _ftp = server;
        break;
      case 'pclink':
        final server = SmbServerManager(pathOf('pclink'));
        await server.start();
        _pclink = server;
        break;
    }
    _running[key] = true;
  }

  Future<void> _stop(String key) async {
    switch (key) {
      case 'ftp':
        await _ftp?.stop();
        _ftp = null;
        break;
      case 'pclink':
        await _pclink?.stop();
        _pclink = null;
        break;
    }
    _running[key] = false;
  }

  // ------------------------------------------------------------------- history

  List<Map<String, dynamic>> get history => List<Map<String, dynamic>>.unmodifiable(_history);

  Future<Map<String, dynamic>> mutateHistory(Map<String, dynamic> data) async {
    final action = data['action']?.toString() ?? 'replace';
    switch (action) {
      case 'replace':
        final items = data['items'];
        if (items is List) {
          _history.clear();
          for (final item in items) {
            if (item is Map) _history.add(Map<String, dynamic>.from(item));
          }
        }
        break;
      case 'add':
        final record = data['record'];
        if (record is Map) {
          final item = Map<String, dynamic>.from(record);
          _history.removeWhere((e) => e['address'] == item['address']);
          _history.insert(0, item);
        }
        break;
      case 'favorite':
        final address = data['address']?.toString();
        for (final item in _history) {
          if (item['address'] == address) item['isFavorite'] = data['isFavorite'] == true;
        }
        break;
      case 'clear':
        _history.clear();
        break;
    }
    await _save();
    return <String, dynamic>{'items': _history};
  }

  void recordConnection(String address, String protocol) {
    _history.removeWhere((e) => e['address'] == address);
    _history.insert(0, <String, dynamic>{
      'title': '$protocol • $address',
      'address': address,
      'protocol': protocol,
      'isFavorite': false,
      'lastUsed': DateTime.now().toIso8601String(),
    });
    _save();
  }

  // ----------------------------------------------------------------- clipboard

  Map<String, dynamic> getClipboard() => <String, dynamic>{
        'content': _clipboard,
        'updatedAt': _clipboardUpdatedAt,
      };

  Future<Map<String, dynamic>> setClipboard(String content) async {
    _clipboard = content;
    _clipboardUpdatedAt = DateTime.now().toIso8601String();
    await _save();
    return getClipboard();
  }

  // ------------------------------------------------------------------ messages

  List<Map<String, dynamic>> get messages => List<Map<String, dynamic>>.unmodifiable(_messages);

  /// Thêm URL xem nội bộ cho tin nhắn có đính kèm.
  Map<String, dynamic> publicMessage(Map<String, dynamic> message) {
    final copy = Map<String, dynamic>.from(message);
    final path = message['attachmentPath']?.toString();
    if (path != null && path.isNotEmpty) {
      final fileName = path.split(Platform.pathSeparator).last;
      copy['attachmentUrl'] =
          '/api/messages/file?name=${Uri.encodeComponent(fileName)}';
    }
    return copy;
  }

  List<Map<String, dynamic>> get publicMessages =>
      _messages.map(publicMessage).toList();

  Map<String, dynamic> _replyInfo(String replyTo) {
    if (replyTo.isEmpty) return <String, dynamic>{};
    for (final message in _messages.reversed) {
      if (message['id']?.toString() == replyTo) {
        return <String, dynamic>{
          'replyTo': replyTo,
          'replySender': message['sender']?.toString() ?? '',
          'replyText': (message['text']?.toString() ?? '').isNotEmpty
              ? message['text'].toString()
              : (message['attachmentName']?.toString() ?? ''),
        };
      }
    }
    return <String, dynamic>{};
  }

  void _pushMessage(Map<String, dynamic> message) {
    _messages.add(message);
    if (_messages.length > 100) _messages.removeAt(0);
    if (message['sender'] != 'desktop' && message['sender'] != 'B') {
      _unreadMessages++;
    }
  }

  Future<Map<String, dynamic>> addMessage(
    String text, {
    String sender = 'web',
    String replyTo = '',
  }) async {
    final now = DateTime.now();
    final message = <String, dynamic>{
      'id': now.microsecondsSinceEpoch,
      'sender': sender,
      'text': text,
      'time': now.toIso8601String().substring(11, 19),
      'likes': <String>[],
      ..._replyInfo(replyTo),
    };
    _pushMessage(message);
    await _save();
    return <String, dynamic>{
      'message': publicMessage(message),
      'items': publicMessages,
    };
  }

  /// Lưu file đính kèm vàoattachments rồi tạo tin nhắn tương ứng.
  Future<Map<String, dynamic>> addAttachmentMessage({
    required String name,
    required List<int> bytes,
    required String text,
    required String sender,
    String replyTo = '',
  }) async {
    final now = DateTime.now();
    final dir = Directory(
      '${_configFile.parent.path}${Platform.pathSeparator}attachments',
    );
    await dir.create(recursive: true);
    final safe = name.replaceAll(RegExp(r'[<>:"/\\|?*]'), '_');
    final file = File(
      '${dir.path}${Platform.pathSeparator}${now.microsecondsSinceEpoch}_$safe',
    );
    await file.writeAsBytes(bytes);

    final message = <String, dynamic>{
      'id': now.microsecondsSinceEpoch,
      'sender': sender,
      'text': text,
      'time': now.toIso8601String().substring(11, 19),
      'attachmentName': name,
      'attachmentPath': file.path,
      'attachmentSize': bytes.length,
      'likes': <String>[],
      ..._replyInfo(replyTo),
    };
    _pushMessage(message);
    await _save();
    return <String, dynamic>{
      'message': publicMessage(message),
      'items': publicMessages,
    };
  }

  Future<Map<String, dynamic>> toggleLike(String id, String sender) async {
    for (final message in _messages) {
      if (message['id']?.toString() != id) continue;
      final likes = (message['likes'] as List?)?.map((e) => e.toString()).toList() ??
          <String>[];
      if (likes.contains(sender)) {
        likes.remove(sender);
      } else {
        likes.add(sender);
      }
      message['likes'] = likes;
      await _save();
      return <String, dynamic>{'success': true, 'message': publicMessage(message)};
    }
    return <String, dynamic>{'success': false, 'error': 'Không tìm thấy tin nhắn'};
  }

  Future<Map<String, dynamic>> markMessagesRead() async {
    _unreadMessages = 0;
    await _save();
    return <String, dynamic>{'success': true, 'unreadMessages': 0};
  }

  File? attachmentFile(String name) {
    final dir = Directory(
      '${_configFile.parent.path}${Platform.pathSeparator}attachments',
    );
    final safe = name.replaceAll(RegExp(r'[<>:"/\\|?*]'), '_');
    final file = File('${dir.path}${Platform.pathSeparator}$safe');
    return file.existsSync() ? file : null;
  }

  // --------------------------------------------------------------- real LAN scan

  Future<List<Map<String, dynamic>>> scanLan(String protocol) async {
    final dot = localIp.lastIndexOf('.');
    final subnet = dot > 0 ? localIp.substring(0, dot) : '192.168.1';

    final portsByProtocol = <String, List<int>>{
      'HTTP': <int>[portOf('http'), 80, 8080],
      'FTP': <int>[portOf('ftp'), 21, 2121],
      'SMB': <int>[445],
      'PC_LINK': <int>[445],
      'ALL': <int>[portOf('http'), portOf('ftp'), portOf('pclink'), 445],
    };
    final probes = (portsByProtocol[protocol.toUpperCase()] ?? portsByProtocol['ALL']!)
        .where((p) => p > 0)
        .toSet()
        .toList();

    final found = <Map<String, dynamic>>[];
    final hosts = List<int>.generate(254, (i) => i + 1);

    for (var i = 0; i < hosts.length; i += 32) {
      final batch = hosts.skip(i).take(32);
      await Future.wait(batch.map((hostNumber) async {
        final host = '$subnet.$hostNumber';
        for (final port in probes) {
          Socket? socket;
          try {
            socket = await Socket.connect(host, port, timeout: const Duration(milliseconds: 220));
            found.add(<String, dynamic>{
              'host': host,
              'port': port,
              'protocol': protocol == 'ALL' ? _guessProtocol(port) : protocol,
              'title': 'Thiết bị $host',
              'address': _formatAddress(protocol, host, port),
            });
            return;
          } catch (_) {
            // Host does not expose this port.
          } finally {
            socket?.destroy();
          }
        }
      }));
    }

    found.sort((a, b) => (a['host'] as String).compareTo(b['host'] as String));
    return found;
  }

  String _guessProtocol(int port) {
    if (port == portOf('ftp') || port == 21) return 'FTP';
    if (port == 445) return 'SMB';
    if (port == portOf('pclink')) return 'PC_LINK';
    return 'HTTP';
  }

  String _formatAddress(String protocol, String host, int port) {
    switch (protocol.toUpperCase()) {
      case 'FTP':
        return 'ftp://$host:$port';
      case 'SMB':
        return 'smb://$host';
      default:
        return 'http://$host:$port';
    }
  }
}
