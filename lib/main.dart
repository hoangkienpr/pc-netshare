import 'dart:async';
import 'dart:convert';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:qr_flutter/qr_flutter.dart';

import 'adb_tools_panel.dart';

import 'backend_launcher_stub.dart'
    if (dart.library.io) 'backend_launcher_io.dart';
import 'system_tray_stub.dart'
    if (dart.library.io) 'system_tray_io.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await ensureBackendRunning();
  await initSystemTray();
  runApp(const PcNetShareApp());
}

class PcNetShareApp extends StatelessWidget {
  const PcNetShareApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'PC NetShare - Control Center',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: Colors.indigo,
          brightness: Brightness.dark,
        ),
        useMaterial3: true,
      ),
      home: const MainDashboardScreen(),
    );
  }
}

class ConnectionRecord {
  final String title;
  final String address;
  final String protocol;
  bool isFavorite;
  final String lastUsed;

  ConnectionRecord({
    required this.title,
    required this.address,
    required this.protocol,
    this.isFavorite = false,
    this.lastUsed = '',
  });

  Map<String, dynamic> toJson() => <String, dynamic>{
        'title': title,
        'address': address,
        'protocol': protocol,
        'isFavorite': isFavorite,
        'lastUsed': lastUsed,
      };

  static ConnectionRecord fromJson(Map<String, dynamic> json) => ConnectionRecord(
        title: json['title']?.toString() ?? json['address']?.toString() ?? 'Không tên',
        address: json['address']?.toString() ?? '',
        protocol: json['protocol']?.toString() ?? 'HTTP',
        isFavorite: json['isFavorite'] == true,
        lastUsed: json['lastUsed']?.toString() ?? '',
      );
}

class MainDashboardScreen extends StatefulWidget {
  const MainDashboardScreen({super.key});

  @override
  State<MainDashboardScreen> createState() => _MainDashboardScreenState();
}

class _MainDashboardScreenState extends State<MainDashboardScreen> {
  int _selectedIndex = 0;

  /// Có thể đổi lúc build bằng: --dart-define=PC_NETSHARE_BACKEND=http://192.168.1.5:8080
  static const String _baseUrl = String.fromEnvironment(
    'PC_NETSHARE_BACKEND',
    defaultValue: 'http://localhost:8080',
  );

  // Giá trị thật, lấy từ backend. Không còn giá trị giả định ở đây.
  String _localIp = '—';
  List<String> _lanIps = <String>[];
  String _hostname = '—';
  String _os = '—';
  int _cpuCount = 0;
  bool _backendOnline = false;

  bool _ftpRunning = false;
  bool _ftpAuthEnabled = false;
  String _ftpUser = 'admin';
  int _ftpPort = 2121;
  int _ftpClients = 0;
  String _ftpPath = '';

  bool _httpRunning = false;
  int _httpPort = 8080;
  int _httpHits = 0;
  String _httpPath = '';

  bool _pcLinkRunning = false;
  int _pcLinkPort = 445;
  String _pcLinkPath = '';
  String _pcLinkUnc = '';

  final TextEditingController _httpClientUrlController = TextEditingController();
  final TextEditingController _httpUserController = TextEditingController();
  final TextEditingController _httpPassController = TextEditingController();
  final TextEditingController _httpSaveDirController = TextEditingController();
  final TextEditingController _httpSearchController = TextEditingController();
  final Set<String> _httpBookmarks = <String>{};
  String _httpRemoteBase = '';
  String _httpRemotePath = '/';
  String _httpListSource = '';
  List<Map<String, dynamic>> _httpRemoteItems = <Map<String, dynamic>>[];
  bool _httpBrowsing = false;
  bool _httpScanning = false;
  List<Map<String, dynamic>> _httpScanResults = <Map<String, dynamic>>[];
  final Set<String> _httpSelected = <String>{};
  bool _httpDropHovering = false;
  List<Map<String, dynamic>> _httpTasks = <Map<String, dynamic>>[];
  Timer? _httpTaskTimer;
  final TextEditingController _ftpHostController = TextEditingController();
  final TextEditingController _ftpUserController =
      TextEditingController(text: 'anonymous');
  final TextEditingController _ftpPassController =
      TextEditingController(text: 'anonymous');
  final TextEditingController _ftpSaveDirController = TextEditingController();
  final TextEditingController _ftpSearchController = TextEditingController();
  final Set<String> _ftpBookmarks = <String>{};
  String _ftpSessionId = '';
  String _ftpRemotePath = '/';
  List<Map<String, dynamic>> _ftpRemoteItems = <Map<String, dynamic>>[];
  bool _ftpBrowsing = false;
  bool _ftpScanningServers = false;
  List<Map<String, dynamic>> _ftpScanResults = <Map<String, dynamic>>[];
  final Set<String> _ftpSelected = <String>{};
  List<Map<String, dynamic>> _ftpTasks = <Map<String, dynamic>>[];
  Timer? _ftpTaskTimer;
  final TextEditingController _smbHostController = TextEditingController();
  final TextEditingController _smbShareController = TextEditingController();
  final TextEditingController _smbUserController = TextEditingController();
  final TextEditingController _smbPassController = TextEditingController();
  final TextEditingController _smbSaveDirController = TextEditingController();
  final TextEditingController _smbSearchController = TextEditingController();
  final Set<String> _smbBookmarks = <String>{};
  String _smbSessionId = '';
  String _smbPath = '/';
  List<Map<String, dynamic>> _smbItems = <Map<String, dynamic>>[];
  List<String> _smbShares = <String>[];
  bool _smbBrowsing = false;
  bool _smbScanningServers = false;
  List<Map<String, dynamic>> _smbScanResults = <Map<String, dynamic>>[];
  final Set<String> _smbSelected = <String>{};
  List<Map<String, dynamic>> _smbTasks = <Map<String, dynamic>>[];
  Timer? _smbTaskTimer;
  final TextEditingController _adbHostController =
      TextEditingController(text: '192.168.1.3');
  final TextEditingController _adbPortController = TextEditingController(text: '5555');
  final TextEditingController _adbPairHostController = TextEditingController();
  final TextEditingController _adbPairPortController =
      TextEditingController(text: '4444');
  final TextEditingController _adbPairCodeController = TextEditingController();
  Map<String, dynamic> _adbStatus = <String, dynamic>{};
  List<Map<String, dynamic>> get _adbDevices {
    final raw = _adbStatus['devices'];
    if (raw is! List) return <Map<String, dynamic>>[];
    return raw.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList();
  }

  bool _adbBusy = false;
  String _adbSelectedSerial = '';
  final TextEditingController _clipboardController = TextEditingController();
  final TextEditingController _messageController = TextEditingController();
  final ScrollController _chatScrollController = ScrollController();
  bool _sendingAttachment = false;
  int _unreadCount = 0;
  String _replyToId = '';
  String _replyToText = '';
  bool _showClipboardPanel = false;

  bool _isScanning = false;
  bool _isConnecting = false;
  final List<ConnectionRecord> _discoveredServers = <ConnectionRecord>[];
  final List<ConnectionRecord> _history = <ConnectionRecord>[];
  final List<String> _logs = <String>[];

  String _remoteClipboard = '';
  String _clipboardUpdatedAt = '';
  final List<Map<String, dynamic>> _messages = <Map<String, dynamic>>[];

  Timer? _refreshTimer;

  @override
  void initState() {
    super.initState();
    _fetchServerStatus();
    _fetchHistory();
    _fetchClipboard(silent: true);
    _fetchMessages();
    _smbTaskTimer = Timer.periodic(const Duration(milliseconds: 700), (_) {
      if (mounted && _smbTasks.isNotEmpty) _fetchSmbTasks();
    });
    _ftpTaskTimer = Timer.periodic(const Duration(milliseconds: 700), (_) {
      if (mounted && _ftpTasks.isNotEmpty) _fetchFtpTasks();
    });
    _httpTaskTimer = Timer.periodic(const Duration(milliseconds: 700), (_) {
      if (mounted && _httpTasks.isNotEmpty) _fetchHttpTasks();
    });
    _refreshTimer = Timer.periodic(const Duration(seconds: 5), (_) {
      if (!mounted) return;
      _fetchServerStatus();
      _fetchClipboard(silent: true);
      _fetchMessages(silent: true);
    });
  }

  @override
  void dispose() {
    _smbTaskTimer?.cancel();
    _ftpTaskTimer?.cancel();
    _smbHostController.dispose();
    _smbShareController.dispose();
    _smbUserController.dispose();
    _smbPassController.dispose();
    _smbSaveDirController.dispose();
    _httpTaskTimer?.cancel();
    _ftpHostController.dispose();
    _ftpUserController.dispose();
    _ftpPassController.dispose();
    _ftpSaveDirController.dispose();
    _refreshTimer?.cancel();
    _httpClientUrlController.dispose();
    _httpUserController.dispose();
    _httpPassController.dispose();
    _httpSaveDirController.dispose();
    _clipboardController.dispose();
    _messageController.dispose();
    _chatScrollController.dispose();
    super.dispose();
  }

  // ---------------------------------------------------------------- API helpers

  Future<Map<String, dynamic>?> _api(
    String path, {
    String method = 'GET',
    Map<String, dynamic>? body,
    bool silent = false,
    Duration? timeout,
  }) async {
    try {
      final uri = Uri.parse('$_baseUrl$path');
      final http.Response res;
      if (method == 'GET') {
        res = await http
            .get(uri)
            .timeout(timeout ?? const Duration(seconds: 4));
      } else {
        res = await http
            .post(
              uri,
              headers: <String, String>{'content-type': 'application/json'},
              body: jsonEncode(body ?? <String, dynamic>{}),
            )
            .timeout(timeout ?? const Duration(seconds: 6));
      }
      if (res.statusCode == 200) {
        final decoded = jsonDecode(res.body);
        if (decoded is Map<String, dynamic>) return decoded;
      } else if (!silent) {
        _addLog('Backend trả về HTTP ${res.statusCode} cho $path');
      }
    } catch (e) {
      if (!silent) _addLog('Không kết nối được Backend ($path): $e');
    }
    return null;
  }

  void _addLog(String msg) {
    if (!mounted) return;
    setState(() {
      _logs.insert(
        0,
        '[${DateTime.now().toString().substring(11, 19)}] $msg',
      );
      if (_logs.length > 200) _logs.removeLast();
    });
  }

  Map<String, dynamic> get _httpAuth => <String, dynamic>{
        'user': _httpUserController.text.trim(),
        'password': _httpPassController.text,
      };

  // ------------------------------------------------------------------- fetching

  Future<void> _fetchServerStatus() async {
    final data = await _api('/api/status', silent: true);
    if (!mounted) return;
    if (data == null) {
      if (_backendOnline) _addLog('Mất kết nối tới Backend $_baseUrl');
      setState(() => _backendOnline = false);
      return;
    }

    if (!_backendOnline) _addLog('Đã kết nối Backend $_baseUrl');
    setState(() {
      _backendOnline = true;
      _localIp = data['ip']?.toString() ?? '—';
      final ips = data['lanIps'];
      _lanIps = ips is List ? ips.whereType<String>().toList() : <String>[_localIp];
      if (_httpClientUrlController.text.isEmpty) {
        _httpClientUrlController.text = 'http://$_localIp:$_httpPort';
      }
      if (_ftpHostController.text.isEmpty) {
        _ftpHostController.text = '$_localIp:$_ftpPort';
      }
      if (_httpSaveDirController.text.isEmpty &&
          data['downloadDir'] is String) {
        _httpSaveDirController.text = data['downloadDir'] as String;
      }
      if (_ftpSaveDirController.text.isEmpty && data['downloadDir'] is String) {
        _ftpSaveDirController.text = data['downloadDir'] as String;
      }
      if (_smbSaveDirController.text.isEmpty && data['downloadDir'] is String) {
        _smbSaveDirController.text = data['downloadDir'] as String;
      }
      _unreadCount = data['unreadMessages'] is int
          ? data['unreadMessages'] as int
          : 0;
      _hostname = data['hostname']?.toString() ?? '—';
      _os = '${data['os'] ?? ''} ${data['osVersion'] ?? ''}'.trim();
      _cpuCount = data['cpuCount'] is int ? data['cpuCount'] as int : 0;

      _ftpRunning = data['ftpRunning'] == true;
      _ftpAuthEnabled = data['ftpAuthEnabled'] == true;
      _ftpUser = data['ftpUser']?.toString() ?? 'admin';
      _ftpPort = data['ftpPort'] is int ? data['ftpPort'] as int : 2121;
      _ftpClients = data['ftpClients'] is int ? data['ftpClients'] as int : 0;
      _ftpPath = data['ftpPath']?.toString() ?? '';

      _httpRunning = data['httpRunning'] == true;
      _httpPort = data['httpPort'] is int ? data['httpPort'] as int : 8080;
      _httpHits = data['httpHits'] is int ? data['httpHits'] as int : 0;
      _httpPath = data['httpPath']?.toString() ?? '';

      _pcLinkRunning = data['pclinkRunning'] == true;
      _pcLinkPort = data['pclinkPort'] is int ? data['pclinkPort'] as int : 445;
      _pcLinkPath = data['pclinkPath']?.toString() ?? '';
      _pcLinkUnc = data['pclinkUnc']?.toString() ?? '';

    });
  }

  Future<void> _fetchHistory() async {
    final data = await _api('/api/history', silent: true);
    if (data == null || !mounted) return;
    final items = data['items'];
    if (items is List) {
      setState(() {
        _history
          ..clear()
          ..addAll(items.whereType<Map>().map(
                (e) => ConnectionRecord.fromJson(Map<String, dynamic>.from(e)),
              ));
      });
    }
  }

  Future<void> _fetchClipboard({bool silent = false}) async {
    final data = await _api('/api/clipboard', silent: true);
    if (data == null || !mounted) return;
    final content = data['content']?.toString() ?? '';
    final updated = data['updatedAt']?.toString() ?? '';
    if (!silent && content != _remoteClipboard) {
      _addLog('Đã nhận nội dung clipboard mới từ Backend.');
    }
    setState(() {
      _remoteClipboard = content;
      _clipboardUpdatedAt = updated;
    });
  }

  Future<void> _fetchMessages({bool silent = false}) async {
    final data = await _api('/api/messages', silent: true);
    if (data == null || !mounted) return;
    final items = data['items'];
    if (items is List) {
      final incoming = items.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList();
      final changed = incoming.length != _messages.length ||
          (incoming.isNotEmpty &&
              incoming.last['id'] != (_messages.isEmpty ? null : _messages.last['id']));
      if (changed && !silent) _addLog('Có tin nhắn mới.');
      setState(() {
        _messages
          ..clear()
          ..addAll(incoming);
      });
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_chatScrollController.hasClients) {
          _chatScrollController.jumpTo(
            _chatScrollController.position.maxScrollExtent,
          );
        }
      });
    }
  }

  // ------------------------------------------------------------------- actions

  Future<void> _elevateApp() async {
    final data = await _api('/api/app/elevate', method: 'POST');
    if (data != null && data['success'] == true) {
      _addLog(data['message']?.toString() ?? 'Đang khởi động lại...');
    } else {
      _addLog('Không tự nâng quyền được: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Future<void> _saveFtpCredentials({
    required bool enabled,
    required String user,
    required String password,
  }) async {
    final data = await _api(
      '/api/ftp/credentials',
      method: 'POST',
      body: <String, dynamic>{
        'enabled': enabled,
        'user': user,
        'password': password,
      },
    );
    if (data != null && data['success'] == true) {
      _addLog(data['message']?.toString() ?? 'Đã cập nhật tài khoản FTP.');
    } else {
      _addLog('Lỗi đổi tài khoản FTP: ${data?['error'] ?? 'không rõ'}');
    }
    await _fetchServerStatus();
  }

  Future<void> _setPreferredIp(String ip) async {
    final data = await _api(
      '/api/preferred-ip',
      method: 'POST',
      body: <String, dynamic>{'ip': ip},
    );
    if (data != null && data['success'] == true) {
      _addLog('Đã dùng $ip cho URL và mã QR.');
    } else {
      _addLog('Lỗi đổi IP: ${data?['error'] ?? 'không rõ'}');
    }
    await _fetchServerStatus();
  }

  Future<void> _toggleServerApi(String serverKey, bool start) async {
    final data = await _api(
      '/api/server/toggle',
      method: 'POST',
      body: <String, dynamic>{'server': serverKey, 'start': start},
    );
    if (data?['success'] == true) {
      _addLog('$serverKey: ${start ? 'đã bật' : 'đã tắt'}');
    } else {
      _addLog('Lỗi đổi trạng thái $serverKey: ${data?['error'] ?? 'không rõ'}');
    }
    await _fetchServerStatus();
  }

  Future<void> _saveConfig(
    String serverKey,
    String serverName,
    int port,
    String path,
  ) async {
    final data = await _api(
      '/api/config',
      method: 'POST',
      body: <String, dynamic>{'server': serverKey, 'port': port, 'path': path},
    );
    if (data != null && data['success'] == true) {
      _addLog(data['message']?.toString() ?? 'Đã lưu cấu hình $serverName');
    } else {
      _addLog('Lỗi lưu cấu hình $serverName: ${data?['error'] ?? 'không rõ'}');
    }
    await _fetchServerStatus();
  }

  Future<void> _scanLanServers(String protocol) async {
    setState(() {
      _isScanning = true;
      _discoveredServers.clear();
    });
    _addLog('Đang quét mạng LAN ($subnetLabel) tìm server $protocol...');

    final data = await _api(
      '/api/scan?protocol=${Uri.encodeComponent(protocol)}',
      silent: true,
      timeout: const Duration(seconds: 30),
    );
    if (!mounted) return;

    final items = data?['items'];
    setState(() {
      _isScanning = false;
      if (items is List) {
        for (final raw in items.whereType<Map>()) {
          final item = Map<String, dynamic>.from(raw);
          var discoveredProtocol = item['protocol']?.toString() ?? protocol;
          // PC Link (SMB share) cũng được client truy bằng URL HTTP.
          if (discoveredProtocol == 'PC_LINK') {
            discoveredProtocol = 'HTTP';
          }
          _discoveredServers.add(ConnectionRecord(
            title: item['title']?.toString() ?? 'Thiết bị ${item['host']}',
            address: item['address']?.toString() ?? '',
            protocol: discoveredProtocol,
          ));
        }
      }
    });
    _addLog('Quét hoàn tất. Tìm thấy ${_discoveredServers.length} thiết bị thật.');
  }

  String get subnetLabel {
    final parts = _localIp.split('.');
    return parts.length == 4 ? '${parts[0]}.${parts[1]}.${parts[2]}.0/24' : _localIp;
  }

  Future<void> _connectClient(String title, String address, String protocol) async {
    setState(() => _isConnecting = true);
    _addLog('Đang kiểm tra kết nối tới [$protocol] $address...');

    final data = await _api(
      '/api/client/connect',
      method: 'POST',
      body: <String, dynamic>{'address': address, 'protocol': protocol},
    );
    if (!mounted) return;

    if (data != null && data['success'] == true) {
      final message = data['message']?.toString() ?? 'Kết nối thành công';
      _addLog('Thành công: $message');
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
      }
      await _fetchHistory();
    } else {
      final error = data?['error']?.toString() ?? 'Không rõ lỗi';
      _addLog('Kết nối thất bại tới $address: $error');
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Kết nối thất bại: $error'), backgroundColor: Colors.red),
        );
      }
    }
    if (mounted) setState(() => _isConnecting = false);
  }

  Future<void> _pushClipboard() async {
    final text = _clipboardController.text;
    final data = await _api(
      '/api/clipboard',
      method: 'POST',
      body: <String, dynamic>{'content': text},
    );
    if (data != null) {
      _addLog('Đã đẩy ${text.length} ký tự lên Backend.');
      await _fetchClipboard(silent: true);
    }
  }

  Future<void> _pullClipboard() async {
    await _fetchClipboard();
    if (_remoteClipboard.isEmpty) {
      _addLog('Backend chưa có nội dung clipboard.');
      return;
    }
    _clipboardController.text = _remoteClipboard;
    await Clipboard.setData(ClipboardData(text: _remoteClipboard));
    _addLog('Đã lấy nội dung từ Backend và ghi vào clipboard hệ thống.');
  }

  Future<void> _readSystemClipboard() async {
    final ClipboardData? data = await Clipboard.getData(Clipboard.kTextPlain);
    final text = data?.text ?? '';
    if (text.isNotEmpty) {
      setState(() => _clipboardController.text = text);
      _addLog('Đã đọc ${text.length} ký tự từ clipboard hệ thống.');
    } else {
      _addLog('Clipboard hệ thống đang trống.');
    }
  }

  Future<void> _markMessagesRead() async {
    if (_unreadCount == 0) return;
    await _api('/api/messages/read', method: 'POST');
    setState(() => _unreadCount = 0);
  }

  void _setReply(Map<String, dynamic> message) {
    setState(() {
      _replyToId = message['id']?.toString() ?? '';
      final text = message['text']?.toString() ?? '';
      _replyToText = text.isNotEmpty
          ? text
          : (message['attachmentName']?.toString() ?? 'file');
    });
  }

  Future<void> _toggleLike(Map<String, dynamic> message) async {
    final data = await _api(
      '/api/messages/react',
      method: 'POST',
      body: <String, dynamic>{
        'id': message['id']?.toString() ?? '',
        'sender': 'B',
      },
    );
    if (data?['success'] == true) {
      await _fetchMessages(silent: true);
    }
  }

  Future<void> _sendMessage() async {
    final text = _messageController.text.trim();
    if (text.isEmpty) return;
    final data = await _api(
      '/api/messages',
      method: 'POST',
      body: <String, dynamic>{
        'text': text,
        'sender': 'desktop',
        'replyTo': _replyToId,
      },
    );
    if (data?['success'] == true) {
      _messageController.clear();
      setState(() {
        _replyToId = '';
        _replyToText = '';
      });
      await _fetchMessages(silent: true);
    }
  }

  // -------------------------------------------------------------------- dialogs

  void _showQrDialog(String title, String data) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: SizedBox(
          width: 220,
          height: 220,
          child: Center(
            child: QrImageView(
              data: data,
              version: QrVersions.auto,
              backgroundColor: Colors.white,
            ),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Đóng')),
        ],
      ),
    );
  }

  void _showServerSettings({
    required String serverKey,
    required String serverName,
    required int port,
    required String path,
    bool showFtpAuth = false,
    bool ftpAuthEnabled = false,
    String ftpUser = 'admin',
  }) {
    final portCtrl = TextEditingController(text: port.toString());
    final pathCtrl = TextEditingController(text: path);
    final userCtrl = TextEditingController(text: ftpUser);
    final passCtrl = TextEditingController();
    var authEnabled = ftpAuthEnabled;

    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Cài đặt $serverName'),
        content: SizedBox(
          width: 420,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: portCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Port'),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: pathCtrl,
                  decoration: const InputDecoration(labelText: 'Thư mục gốc (Path)'),
                ),
                if (showFtpAuth) ...[
                  const SizedBox(height: 16),
                  const Divider(),
                  StatefulBuilder(
                    builder: (ctx, setDialogState) => SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Yêu cầu user / password'),
                      subtitle: const Text(
                        'Tắt = anonymous, điền gì cũng được',
                        style: TextStyle(fontSize: 11),
                      ),
                      value: authEnabled,
                      onChanged: (v) => setDialogState(() => authEnabled = v),
                    ),
                  ),
                  TextField(
                    controller: userCtrl,
                    enabled: authEnabled,
                    decoration: const InputDecoration(labelText: 'Username'),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: passCtrl,
                    enabled: authEnabled,
                    obscureText: true,
                    decoration: const InputDecoration(labelText: 'Password'),
                  ),
                ],
                if (serverKey == 'http') ...[
                  const SizedBox(height: 12),
                  const Text(
                    'Port HTTP được dùng bởi backend điều khiển. Đổi port cần khởi động lại backend.',
                    style: TextStyle(fontSize: 12, color: Colors.amber),
                  ),
                ],
                if (serverKey == 'pclink') ...[
                  const SizedBox(height: 12),
                  const Text(
                    'SMB dùng cổng 445 cố định của Windows. Chỉ cần đổi thư mục chia sẻ.',
                    style: TextStyle(fontSize: 12, color: Colors.amber),
                  ),
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    onPressed: () {
                      Navigator.pop(ctx);
                      _elevateApp();
                    },
                    icon: const Icon(Icons.admin_panel_settings, size: 16),
                    label: const Text('Chạy lại với quyền Admin'),
                  ),
                ],
              ],
            ),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Hủy')),
          FilledButton(
            onPressed: () {
              Navigator.pop(ctx);
              final p = int.tryParse(portCtrl.text.trim()) ?? port;
              _saveConfig(serverKey, serverName, p, pathCtrl.text.trim());
              if (showFtpAuth) {
                _saveFtpCredentials(
                  enabled: authEnabled,
                  user: userCtrl.text.trim(),
                  password: passCtrl.text,
                );
              }
            },
            child: const Text('Lưu'),
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------------- build

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Row(
        children: [
          NavigationRail(
            selectedIndex: _selectedIndex,
            onDestinationSelected: (int index) {
              setState(() => _selectedIndex = index);
              if (index == 4) _markMessagesRead();
            },
            labelType: NavigationRailLabelType.all,
            destinations: [
              const NavigationRailDestination(icon: Icon(Icons.dns), label: Text('Servers')),
              const NavigationRailDestination(icon: Icon(Icons.public), label: Text('HTTP Client')),
              const NavigationRailDestination(icon: Icon(Icons.storage), label: Text('FTP Client')),
              const NavigationRailDestination(icon: Icon(Icons.computer), label: Text('SMB Client')),
              NavigationRailDestination(
                icon: Badge(
                  isLabelVisible: _unreadCount > 0,
                  label: Text('$_unreadCount'),
                  child: const Icon(Icons.chat),
                ),
                label: Text(_unreadCount > 0 ? 'Tin nhắn ($_unreadCount)' : 'Tin nhắn'),
              ),
              const NavigationRailDestination(icon: Icon(Icons.history), label: Text('Lịch sử')),
              const NavigationRailDestination(
                icon: Icon(Icons.android),
                label: Text('ADB WiFi'),
              ),
            ],
          ),
          const VerticalDivider(thickness: 1, width: 1),
          Expanded(
            child: IndexedStack(
              index: _selectedIndex,
              children: [
                _buildServersDashboard(),
                _buildHttpClientTab(),
                _buildFtpClientTab(),
                _buildSmbClientTab(),
                _buildMessagesTab(),
                _buildClientScaffold(
                  title: 'Lịch sử kết nối',
                  protocol: 'ALL',
                  customInputCard: const Card(
                    child: Padding(
                      padding: EdgeInsets.all(16.0),
                      child: Text(
                        'Các kết nối HTTP/FTP thành công được lưu tự động tại đây.',
                        style: TextStyle(color: Colors.grey),
                      ),
                    ),
                  ),
                ),
                _buildAdbWifiTab(),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildServersDashboard() {
    return Padding(
      padding: const EdgeInsets.all(24.0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Text(
                'SERVERS',
                style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold, letterSpacing: 1.2),
              ),
              const SizedBox(width: 8),
              Container(
                width: 8,
                height: 8,
                decoration: BoxDecoration(
                  color: _backendOnline ? Colors.green : Colors.red,
                  shape: BoxShape.circle,
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  _backendOnline
                      ? 'Backend: $_hostname ($_localIp) • LAN: ${_lanIps.join(', ')} • $_os • $_cpuCount luồng'
                      : 'Backend chưa kết nối: $_baseUrl',
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12,
                    color: _backendOnline ? Colors.greenAccent : Colors.redAccent,
                  ),
                ),
              ),
              IconButton(
                icon: const Icon(Icons.refresh),
                onPressed: _fetchServerStatus,
                tooltip: 'Làm mới trạng thái',
              ),
            ],
          ),
          if (_lanIps.length > 1) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                const Text(
                  'IP cho điện thoại (URL/QR):',
                  style: TextStyle(fontSize: 12, color: Colors.grey),
                ),
                ..._lanIps.map(
                  (ip) => ChoiceChip(
                    label: Text(ip, style: const TextStyle(fontSize: 11)),
                    selected: ip == _localIp,
                    onSelected: (_) => _setPreferredIp(ip),
                  ),
                ),
              ],
            ),
          ],
          const SizedBox(height: 16),
          Expanded(
            child: ListView(
              children: [
                _buildServerCard(
                  title: 'FTP Server',
                  icon: Icons.folder_copy,
                  iconColor: Colors.green,
                  running: _ftpRunning,
                  statusText: 'Port $_ftpPort • $_ftpClients client(s) • '
                      '${_ftpAuthEnabled ? 'user $_ftpUser' : 'anonymous'} • $_ftpPath',
                  url: 'ftp://$_localIp:$_ftpPort',
                  onToggle: (v) => _toggleServerApi('ftp', v),
                  onSettings: () => _showServerSettings(
                    serverKey: 'ftp',
                    serverName: 'FTP Server',
                    port: _ftpPort,
                    path: _ftpPath,
                    showFtpAuth: true,
                    ftpAuthEnabled: _ftpAuthEnabled,
                    ftpUser: _ftpUser,
                  ),
                ),
                const SizedBox(height: 12),
                _buildServerCard(
                  title: 'HTTP Server',
                  icon: Icons.wifi,
                  iconColor: Colors.blue,
                  running: _httpRunning,
                  statusText: 'Port $_httpPort • $_httpHits requests • $_httpPath',
                  url: 'http://$_localIp:$_httpPort',
                  onToggle: (v) => _toggleServerApi('http', v),
                  onSettings: () => _showServerSettings(
                    serverKey: 'http',
                    serverName: 'HTTP Server',
                    port: _httpPort,
                    path: _httpPath,
                  ),
                ),
                const SizedBox(height: 12),
                _buildServerCard(
                  title: 'SMB Server',
                  icon: Icons.folder_shared,
                  iconColor: Colors.orange,
                  running: _pcLinkRunning,
                  statusText: _pcLinkRunning
                      ? 'Port $_pcLinkPort • Chia sẻ $_pcLinkPath'
                      : 'Đang tắt • Cần quyền Admin để bật',
                  url: _pcLinkUnc.isEmpty
                      ? '\\\\$_localIp\\PCNetShare'
                      : _pcLinkUnc,
                  onToggle: (v) => _toggleServerApi('pclink', v),
                  onSettings: () => _showServerSettings(
                    serverKey: 'pclink',
                    serverName: 'SMB Server',
                    port: _pcLinkPort,
                    path: _pcLinkPath,
                  ),
                ),
                const SizedBox(height: 20),
                _buildLogPanel(),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildLogPanel() {
    return Container(
      decoration: BoxDecoration(
        color: const Color(0xFF1E1E2C),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.white12),
      ),
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'NHẬT KÝ HOẠT ĐỘNG',
            style: TextStyle(fontSize: 14, fontWeight: FontWeight.bold, color: Colors.white70),
          ),
          const SizedBox(height: 8),
          if (_logs.isEmpty)
            const Text('Chưa có sự kiện nào.', style: TextStyle(color: Colors.grey, fontSize: 12))
          else
            ..._logs.take(30).map(
                  (log) => Padding(
                    padding: const EdgeInsets.symmetric(vertical: 2),
                    child: Text(log, style: const TextStyle(fontSize: 12, color: Colors.grey)),
                  ),
                ),
        ],
      ),
    );
  }

  Widget _buildServerCard({
    required String title,
    required IconData icon,
    required Color iconColor,
    required bool running,
    required String statusText,
    required String url,
    required Function(bool) onToggle,
    required VoidCallback onSettings,
  }) {
    return Container(
      decoration: BoxDecoration(
        color: const Color(0xFF1E1E2C),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.white12),
      ),
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: iconColor.withValues(alpha: 0.2),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Icon(icon, color: iconColor, size: 24),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold, color: Colors.white)),
                    const SizedBox(height: 2),
                    Text(
                      running ? statusText : 'Đang tắt',
                      style: TextStyle(fontSize: 12, color: running ? Colors.greenAccent : Colors.grey),
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
              ),
              IconButton(
                icon: const Icon(Icons.tune, size: 20, color: Colors.grey),
                onPressed: onSettings,
                tooltip: 'Cài đặt',
              ),
              Switch(value: running, onChanged: onToggle, activeThumbColor: Colors.green),
            ],
          ),
          if (running) ...[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              decoration: BoxDecoration(
                color: const Color(0xFF2A2A3D),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      url,
                      style: const TextStyle(fontSize: 13, color: Colors.lightBlueAccent, fontFamily: 'monospace'),
                    ),
                  ),
                  IconButton(
                    icon: const Icon(Icons.copy, size: 16, color: Colors.grey),
                    tooltip: 'Sao chép URL',
                    onPressed: () {
                      Clipboard.setData(ClipboardData(text: url));
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text('Đã sao chép URL!'), duration: Duration(seconds: 1)),
                      );
                    },
                  ),
                  IconButton(
                    icon: const Icon(Icons.qr_code, size: 16, color: Colors.grey),
                    tooltip: 'Mã QR',
                    onPressed: () => _showQrDialog(title, url),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildClientScaffold({
    required String title,
    required String protocol,
    required Widget customInputCard,
  }) {
    final filteredHistory = _history.where((e) => e.protocol == protocol).toList();
    final favs = filteredHistory.where((e) => e.isFavorite).toList();
    final recents = filteredHistory.where((e) => !e.isFavorite).toList();

    return Padding(
      padding: const EdgeInsets.all(24.0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(title, style: const TextStyle(fontSize: 28, fontWeight: FontWeight.bold)),
              const Spacer(),
              FilledButton.icon(
                onPressed: _isScanning ? null : () => _scanLanServers(protocol),
                icon: _isScanning
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                      )
                    : const Icon(Icons.radar),
                label: Text(_isScanning ? 'Đang quét LAN...' : 'Quét server cùng Wi-Fi'),
              ),
            ],
          ),
          const SizedBox(height: 16),
          customInputCard,
          const SizedBox(height: 20),
          if (_discoveredServers.where((e) => e.protocol == protocol).isNotEmpty) ...[
            Text(
              'Thiết bị tìm thấy trong mạng Wi-Fi (${_discoveredServers.where((e) => e.protocol == protocol).length}):',
              style: const TextStyle(fontSize: 14, fontWeight: FontWeight.bold, color: Colors.greenAccent),
            ),
            const SizedBox(height: 8),
            ..._discoveredServers.where((e) => e.protocol == protocol).map(
                  (s) => Card(
                    color: Colors.green.withValues(alpha: 0.1),
                    child: ListTile(
                      leading: const Icon(Icons.wifi_find, color: Colors.greenAccent),
                      title: Text(s.title),
                      subtitle: Text(s.address, style: const TextStyle(fontFamily: 'monospace')),
                      trailing: FilledButton(
                        onPressed: () => _connectClient(s.title, s.address, s.protocol),
                        child: const Text('Kết nối'),
                      ),
                    ),
                  ),
                ),
            const SizedBox(height: 12),
          ],
          const Text('Lịch sử kết nối & Yêu thích', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
          const SizedBox(height: 8),
          Expanded(
            child: ListView(
              children: [
                if (favs.isNotEmpty) ...[
                  const Text('⭐ Yêu thích (Favorites)', style: TextStyle(fontSize: 13, color: Colors.amber)),
                  ...favs.map(_buildHistoryTile),
                  const SizedBox(height: 12),
                ],
                const Text('🕒 Gần đây (Recent)', style: TextStyle(fontSize: 13, color: Colors.grey)),
                if (recents.isEmpty)
                  const Padding(
                    padding: EdgeInsets.all(12.0),
                    child: Text(
                      'Chưa có lịch sử kết nối nào. Kết nối thành công sẽ được lưu tự động.',
                      style: TextStyle(color: Colors.grey, fontSize: 13),
                    ),
                  ),
                ...recents.map(_buildHistoryTile),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildHistoryTile(ConnectionRecord e) {
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 4),
      child: ListTile(
        leading: Icon(
          e.protocol == 'FTP' ? Icons.folder_copy : (e.protocol == 'SMB' ? Icons.computer : Icons.public),
          color: Colors.indigoAccent,
        ),
        title: Text(e.title, style: const TextStyle(fontWeight: FontWeight.w500)),
        subtitle: Text(
          e.lastUsed.isEmpty ? e.address : '${e.address} • ${e.lastUsed.substring(0, 16)}',
          style: const TextStyle(fontFamily: 'monospace', fontSize: 12, color: Colors.grey),
        ),
        trailing: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            IconButton(
              icon: Icon(
                e.isFavorite ? Icons.star : Icons.star_border,
                color: e.isFavorite ? Colors.amber : Colors.grey,
              ),
              onPressed: () async {
                setState(() => e.isFavorite = !e.isFavorite);
                await _api(
                  '/api/history',
                  method: 'POST',
                  body: <String, dynamic>{
                    'action': 'favorite',
                    'address': e.address,
                    'isFavorite': e.isFavorite,
                  },
                );
              },
              tooltip: 'Đánh dấu yêu thích',
            ),
            FilledButton.tonal(
              onPressed: _isConnecting
                  ? null
                  : () => _connectClient(e.title, e.address, e.protocol),
              child: Text(_isConnecting ? 'Đang kết nối...' : 'Truy cập'),
            ),
          ],
        ),
      ),
    );
  }

  void _httpToggleSelect(String path) {
    setState(() {
      if (_httpSelected.contains(path)) {
        _httpSelected.remove(path);
      } else {
        _httpSelected.add(path);
      }
    });
  }

  void _httpSelectAll() {
    setState(() {
      _httpSelected.addAll(
        _httpRemoteItems.map((e) => e['path']?.toString() ?? ''),
      );
    });
  }

  void _httpUnselectAll() {
    setState(() => _httpSelected.clear());
  }

  Future<void> _httpCopyPath(String path) async {
    await Clipboard.setData(ClipboardData(text: '$_httpRemoteBase$path'));
    _addLog('Đã sao chép URL file.');
  }

  Future<void> _httpDownloadSelection() async {
    final items = _httpRemoteItems
        .where(
          (e) =>
              _httpSelected.contains(e['path']?.toString()) &&
              e['type'] != 'dir',
        )
        .toList();
    if (items.isEmpty) {
      _addLog('Chọn ít nhất 1 file để tải.');
      return;
    }
    for (final item in items) {
      await _httpDownload(item);
    }
    _addLog('Đã tải ${items.length} file về ${_httpSaveDirController.text}');
  }

  String? _httpThumbnailUrl(Map<String, dynamic> item) {
    final name = (item['name']?.toString() ?? '').toLowerCase();
    const exts = <String>[
      '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp',
      '.mp4', '.mkv', '.avi', '.mov', '.webm',
      '.mp3', '.m4a', '.flac', '.wav', '.aac', '.ogg',
    ];
    if (_httpRemoteBase.isEmpty ||
        !exts.any((ext) => name.endsWith(ext))) {
      return null;
    }
    final remotePath = item['path']?.toString() ?? '';
    return '$_httpRemoteBase/api/thumb?path=${Uri.encodeComponent(remotePath)}&size=160';
  }

  Future<String?> _askRemoteText(String title) async {
    final controller = TextEditingController();
    final value = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: TextField(controller: controller, autofocus: true),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Huỷ'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, controller.text.trim()),
            child: const Text('OK'),
          ),
        ],
      ),
    );
    return (value == null || value.isEmpty) ? null : value;
  }

  void _refreshRemote(String protocol) {
    switch (protocol) {
      case 'ftp':
        _ftpLoadList(_ftpRemotePath);
      case 'smb':
        _smbLoadList(_smbPath);
      default:
        _httpLoadList(_httpRemotePath);
    }
  }

  Future<void> _uploadToRemote(String protocol, String dir) async {
    final picked = await FilePicker.pickFiles();
    if (picked.isEmpty) return;
    final local = picked.first.path;
    final fileName = picked.first.name;
    if (local == null) return;
    final endpoint = switch (protocol) {
      'ftp' => '/api/ftp/upload',
      'smb' => '/api/smb/upload',
      _ => '/api/http/upload',
    };
    final body = <String, dynamic>{
      'localPath': local,
      if (protocol == 'ftp') 'sessionId': _ftpSessionId,
      if (protocol == 'ftp') 'remoteDir': dir,
      if (protocol == 'smb') 'sessionId': _smbSessionId,
      if (protocol == 'smb') 'remoteDir': dir,
      if (protocol == 'http') 'url': _httpRemoteBase,
      if (protocol == 'http') 'remotePath': dir,
      if (protocol == 'http') ..._httpAuth,
    };
    final data = await _api(endpoint, method: 'POST', body: body);
    if (data?['success'] == true) {
      _addLog('Đã tải lên $fileName');
      _refreshRemote(protocol);
    } else {
      _addLog('Lỗi tải lên: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Future<void> _remoteOp(
    String protocol,
    String op,
    String path,
    String currentDir,
  ) async {
    String? newValue;
    if (op == 'rename' || op == 'mkdir') {
      newValue = await _askRemoteText(
        op == 'rename' ? 'Tên mới' : 'Tên thư mục mới',
      );
      if (newValue == null) return;
    }
    String? fullNew;
    if (newValue != null) {
      fullNew = protocol == 'http'
          ? newValue
          : '$currentDir/${newValue.replaceFirst(RegExp(r'^/+'), '')}';
    }
    final body = <String, dynamic>{
      'op': op,
      'path': op == 'mkdir' ? currentDir : path,
      'newPath': ?fullNew,
      if (protocol == 'ftp') 'sessionId': _ftpSessionId,
      if (protocol == 'smb') 'sessionId': _smbSessionId,
      if (protocol == 'http') 'url': _httpRemoteBase,
      if (protocol == 'http') ..._httpAuth,
    };
    final data = await _api(
      '/api/$protocol/op',
      method: 'POST',
      body: body,
    );
    if (data?['success'] == true) {
      _addLog('Đã ${op == 'delete' ? 'xoá' : op == 'mkdir' ? 'tạo thư mục' : 'đổi tên'} thành công.');
      _refreshRemote(protocol);
    } else {
      _addLog('Lỗi thao tác: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Future<void> _httpShowMenu(
    Map<String, dynamic> item,
    TapDownDetails details,
  ) async {
    final path = item['path']?.toString() ?? '';
    final name = item['name']?.toString() ?? '';
    final isDir = item['type'] == 'dir';
    final choice = await showMenu<String>(
      context: context,
      position: RelativeRect.fromLTRB(
        details.globalPosition.dx,
        details.globalPosition.dy,
        details.globalPosition.dx,
        details.globalPosition.dy,
      ),
      items: const <PopupMenuEntry<String>>[
        PopupMenuItem<String>(value: 'open', child: Text('Mở')),
        PopupMenuItem<String>(value: 'download', child: Text('Tải xuống')),
        PopupMenuItem<String>(value: 'copy', child: Text('Sao chép URL')),
        PopupMenuDivider(),
        PopupMenuItem<String>(value: 'rename', child: Text('Đổi tên')),
        PopupMenuItem<String>(value: 'delete', child: Text('Xoá')),
        PopupMenuItem<String>(value: 'mkdir', child: Text('Tạo thư mục')),
        PopupMenuDivider(),
        PopupMenuItem<String>(value: 'selectall', child: Text('Chọn tất cả')),
        PopupMenuItem<String>(value: 'unselect', child: Text('Bỏ chọn')),
      ],
    );
    switch (choice) {
      case 'rename':
      case 'delete':
      case 'mkdir':
        await _remoteOp('http', choice!, path, _httpRemotePath);
        break;
      case 'open':
        if (isDir) {
          _httpLoadList(path);
        } else if (_isMediaName(name)) {
          _showMediaPreview(
            Uri.parse('$_baseUrl$path').toString(),
            name,
            user: _httpUserController.text.trim(),
            password: _httpPassController.text,
            streamUrl: Uri.parse(
              '$_baseUrl/api/stream/http?url=${Uri.encodeComponent('$_httpRemoteBase$path')}'
              '&user=${Uri.encodeComponent(_httpUserController.text.trim())}'
              '&password=${Uri.encodeComponent(_httpPassController.text)}',
            ).toString(),
          );
        } else {
          await _httpDownload(item);
        }
        break;
      case 'download':
        if (isDir) {
          await _httpDownloadSelection();
        } else {
          await _httpDownload(item);
        }
        break;
      case 'copy':
        await _httpCopyPath(path);
        break;
      case 'selectall':
        _httpSelectAll();
        break;
      case 'unselect':
        _httpUnselectAll();
        break;
    }
  }

  String _formatBytes(int bytes) {
    if (bytes <= 0) return '0 B';
    const units = <String>['B', 'KB', 'MB', 'GB', 'TB'];
    final index = (bytes.bitLength / 10).floor().clamp(0, units.length - 1);
    final value = bytes / (1 << (index * 10));
    return '${value.toStringAsFixed(index == 0 ? 0 : 1)} ${units[index]}';
  }

  List<Map<String, dynamic>> _filterItems(
    List<Map<String, dynamic>> items,
    String query,
  ) {
    final needle = query.trim().toLowerCase();
    if (needle.isEmpty) return items;
    return items
        .where((e) => (e['name']?.toString() ?? '').toLowerCase().contains(needle))
        .toList();
  }

  List<Map<String, dynamic>> get _httpVisibleItems =>
      _filterItems(_httpRemoteItems, _httpSearchController.text);
  List<Map<String, dynamic>> get _ftpVisibleItems =>
      _filterItems(_ftpRemoteItems, _ftpSearchController.text);
  List<Map<String, dynamic>> get _smbVisibleItems =>
      _filterItems(_smbItems, _smbSearchController.text);

  void _toggleBookmark(Set<String> bookmarks, String path) {
    setState(() {
      if (!bookmarks.add(path)) bookmarks.remove(path);
    });
  }

  Widget _buildPathBar(
    String path,
    void Function(String) onNavigate,
    Set<String> bookmarks,
  ) {
    final parts = path.split('/').where((s) => s.isNotEmpty).toList();
    return Row(
      children: [
        IconButton(
          icon: const Icon(Icons.home, size: 18),
          tooltip: 'Thư mục gốc',
          onPressed: () => onNavigate('/'),
        ),
        Expanded(
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: <Widget>[
                for (var i = 0; i < parts.length; i++) ...<Widget>[
                  if (i > 0) const Text('/'),
                  TextButton(
                    onPressed: () =>
                        onNavigate('/${parts.sublist(0, i + 1).join('/')}'),
                    child: Text(parts[i], style: const TextStyle(fontSize: 12)),
                  ),
                ],
              ],
            ),
          ),
        ),
        if (bookmarks.isNotEmpty)
          PopupMenuButton<String>(
            icon: const Icon(Icons.bookmark, size: 18),
            tooltip: 'Thư mục đã lưu',
            onSelected: onNavigate,
            itemBuilder: (ctx) => bookmarks
                .map((b) => PopupMenuItem<String>(value: b, child: Text(b)))
                .toList(),
          ),
        IconButton(
          icon: Icon(
            bookmarks.contains(path) ? Icons.star : Icons.star_border,
            size: 18,
          ),
          tooltip: 'Lưu thư mục này',
          onPressed: () => _toggleBookmark(bookmarks, path),
        ),
      ],
    );
  }

  Widget _buildSearchField(TextEditingController controller) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: TextField(
        controller: controller,
        onChanged: (_) => setState(() {}),
        decoration: const InputDecoration(
          prefixIcon: Icon(Icons.search, size: 18),
          hintText: 'Lọc theo tên file…',
          isDense: true,
          border: OutlineInputBorder(),
        ),
      ),
    );
  }

  String _taskInfo(Map<String, dynamic> task, String status) {
    final d = task['downloaded'] is int ? task['downloaded'] as int : 0;
    final t = task['total'] is int ? task['total'] as int : 0;
    final s = task['speed'] is int ? task['speed'] as int : 0;
    final eta = task['etaSeconds'] is int ? task['etaSeconds'] as int : 0;
    return '${_formatBytes(d)} / ${_formatBytes(t)}  •  $status'
        '${s > 0 ? '  •  ${_formatBytes(s)}/s' : ''}'
        '${eta > 0 ? '  •  ~${eta}s' : ''}';
  }

  Future<void> _scanHttpServers() async {
    setState(() {
      _httpScanning = true;
      _httpScanResults = <Map<String, dynamic>>[];
    });
    _addLog('Đang quét mạng LAN tìm HTTP server...');
    final data = await _api(
      '/api/scan?protocol=HTTP',
      silent: true,
      timeout: const Duration(seconds: 30),
    );
    if (!mounted) return;
    final items = data?['items'];
    setState(() {
      _httpScanning = false;
      if (items is List) {
        _httpScanResults = items
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList();
      }
    });
    _addLog('Tìm thấy ${_httpScanResults.length} HTTP server.');
  }

  Future<void> _httpConnect() async {
    final raw = _httpClientUrlController.text.trim();
    if (raw.isEmpty) {
      _addLog('Nhập địa chỉ server HTTP trước.');
      return;
    }
    setState(() => _httpBrowsing = true);
    final probe = await _api(
      '/api/http/probe',
      method: 'POST',
      body: <String, dynamic>{'url': raw, ..._httpAuth},
    );
    final probeData = probe;
    if (probeData == null || probeData['success'] != true) {
      _addLog(
        'Không kết nối được HTTP: ${probeData?['error'] ?? probeData?['status'] ?? 'không rõ'}',
      );
      if (mounted) setState(() => _httpBrowsing = false);
      return;
    }
    _httpRemoteBase = probeData['url']?.toString() ?? raw;
    _addLog('Đã kết nối $_httpRemoteBase (HTTP ${probeData['status']}).');
    await _httpLoadList('/');
  }

  Future<void> _httpLoadList(String path) async {
    if (_httpRemoteBase.isEmpty) return;
    setState(() => _httpBrowsing = true);
    final data = await _api(
      '/api/http/list',
      method: 'POST',
      body: <String, dynamic>{'url': _httpRemoteBase, 'path': path, ..._httpAuth},
    );
    if (!mounted) return;
    final result = data;
    if (result != null && result['success'] == true) {
      final rawItems = result['items'];
      setState(() {
        _httpRemoteItems = rawItems is List
            ? rawItems
                .whereType<Map>()
                .map((e) => Map<String, dynamic>.from(e))
                .toList()
            : <Map<String, dynamic>>[];
        _httpRemotePath = result['currentPath']?.toString() ?? path;
        _httpListSource = result['source']?.toString() ?? '';
        _httpBrowsing = false;
      });
    } else {
      _addLog('Lỗi lấy danh sách HTTP: ${data?['error'] ?? 'không rõ'}');
      setState(() => _httpBrowsing = false);
    }
  }

  Future<void> _fetchHttpTasks() async {
    final data = await _api('/api/http/tasks', silent: true);
    if (data == null || !mounted) return;
    final items = data['items'];
    setState(() {
      _httpTasks = items is List
          ? items
              .whereType<Map>()
              .map((e) => Map<String, dynamic>.from(e))
              .toList()
          : <Map<String, dynamic>>[];
    });
  }

  Future<void> _httpPauseTask(String id) async {
    final data = await _api(
      '/api/http/download/pause',
      method: 'POST',
      body: <String, dynamic>{'taskId': id},
    );
    if (data?['success'] == true) await _fetchHttpTasks();
  }

  Future<void> _httpResumeTask(String id) async {
    final data = await _api(
      '/api/http/download/resume',
      method: 'POST',
      body: <String, dynamic>{'taskId': id},
    );
    if (data?['success'] == true) await _fetchHttpTasks();
  }

  Future<void> _httpCancelTask(String id) async {
    final data = await _api(
      '/api/http/download/cancel',
      method: 'POST',
      body: <String, dynamic>{'taskId': id},
    );
    if (data != null && data['success'] == true) {
      _addLog('Đã hủy tác vụ tải $id.');
      await _fetchHttpTasks();
    }
  }

  Future<void> _httpDownload(Map<String, dynamic> item) async {
    final name = item['name']?.toString() ?? 'file';
    final url = Uri.parse('$_httpRemoteBase${item['path']}').toString();
    final saveDir = _httpSaveDirController.text.trim();
    final data = await _api(
      '/api/http/download/start',
      method: 'POST',
      body: <String, dynamic>{'url': url, 'saveDir': saveDir, ..._httpAuth},
    );
    if (data != null && data['success'] == true) {
      _addLog('Đã bắt đầu tải $name (song song, tối đa 6 luồng).');
      await _fetchHttpTasks();
    } else {
      _addLog('Tải $name thất bại: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Widget _buildHttpClientTab() {
    return Padding(
      padding: const EdgeInsets.all(24.0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'HTTP Client',
            style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16.0),
              child: Column(
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _httpClientUrlController,
                          decoration: InputDecoration(
                            border: const OutlineInputBorder(),
                            hintText: 'http://$_localIp:$_httpPort',
                            labelText: 'Địa chỉ server HTTP',
                          ),
                          onSubmitted: (_) => _httpConnect(),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton.icon(
                        onPressed: _httpScanning ? null : _scanHttpServers,
                        icon: _httpScanning
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Icon(Icons.radar),
                        label: Text(
                          _httpScanning ? 'Đang quét...' : 'Quét HTTP',
                        ),
                      ),
                      const SizedBox(width: 8),
                      FilledButton.icon(
                        onPressed: _httpBrowsing ? null : _httpConnect,
                        icon: const Icon(Icons.login),
                        label: Text(
                          _httpBrowsing ? 'Đang tải...' : 'Kết nối',
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _httpSaveDirController,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Thư mục lưu file tải về',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 120,
                        child: TextField(
                          controller: _httpUserController,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'User (nếu có)',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 150,
                        child: TextField(
                          controller: _httpPassController,
                          obscureText: true,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Password',
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          if (_httpScanResults.isNotEmpty) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              children: _httpScanResults.map((result) {
                final address = result['address']?.toString() ?? '';
                final host = result['host']?.toString() ?? address;
                final port = result['port']?.toString() ?? '';
                return ActionChip(
                  avatar: const Icon(Icons.wifi_find, size: 15),
                  label: Text(
                    '$host:$port',
                    style: const TextStyle(fontSize: 12),
                  ),
                  onPressed: () {
                    _httpClientUrlController.text = address;
                    _httpConnect();
                  },
                );
              }).toList(),
            ),
          ],
          const SizedBox(height: 16),
          if (_httpRemoteBase.isNotEmpty) ...[
            Row(
              children: [
                IconButton(
                  icon: const Icon(Icons.arrow_upward),
                  tooltip: 'Thư mục cha',
                  onPressed: () {
                    final parts = _httpRemotePath.split('/')
                        .where((s) => s.isNotEmpty)
                        .toList();
                    if (parts.isNotEmpty) parts.removeLast();
                    _httpLoadList('/${parts.join('/')}');
                  },
                ),
                IconButton(
                  icon: const Icon(Icons.upload_file),
                  tooltip: 'Tải lên thư mục này',
                  onPressed: () => _uploadToRemote('http', _httpRemotePath),
                ),
                Expanded(
                  child: _buildPathBar(
                    _httpRemotePath,
                    _httpLoadList,
                    _httpBookmarks,
                  ),
                ),
                TextButton.icon(
                  onPressed: _httpUnselectAll,
                  icon: const Icon(Icons.deselect, size: 16),
                  label: Text('Bỏ chọn (${_httpSelected.length})'),
                ),
                TextButton.icon(
                  onPressed: _httpSelectAll,
                  icon: const Icon(Icons.select_all, size: 16),
                  label: const Text('Chọn tất cả'),
                ),
                IconButton(
                  icon: const Icon(Icons.refresh),
                  tooltip: 'Làm mới',
                  onPressed: () => _httpLoadList(_httpRemotePath),
                ),
              ],
            ),
            _buildSearchField(_httpSearchController),
            if (_httpListSource.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text(
                  'Nguồn: $_httpListSource',
                  style: const TextStyle(fontSize: 10, color: Colors.grey),
                ),
              ),
            DragTarget<Map<String, dynamic>>(
              onWillAcceptWithDetails: (_) => true,
              onAcceptWithDetails: (details) {
                final data = details.data;
                if (_httpSelected.length > 1 &&
                    _httpSelected.contains(data['path']?.toString())) {
                  _httpDownloadSelection();
                } else {
                  _httpDownload(data);
                }
              },
              onMove: (_) {
                if (!_httpDropHovering) {
                  setState(() => _httpDropHovering = true);
                }
              },
              onLeave: (_) {
                if (_httpDropHovering) {
                  setState(() => _httpDropHovering = false);
                }
              },
              builder: (context, candidate, rejected) {
                final active = candidate.isNotEmpty || _httpDropHovering;
                return Container(
                  height: 52,
                  decoration: BoxDecoration(
                    color: active
                        ? Colors.green.withValues(alpha: 0.12)
                        : Colors.grey.withValues(alpha: 0.06),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(
                      color: active ? Colors.green : Colors.grey.shade400,
                      width: 2,
                    ),
                  ),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(
                        Icons.cloud_download,
                        color: active ? Colors.green : Colors.grey,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          'Kéo file/thư mục vào đây để tải về: '
                          '${_httpSaveDirController.text}',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 12,
                            color: active ? Colors.green : Colors.grey.shade700,
                          ),
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
            const SizedBox(height: 8),
          ],
          if (_httpTasks.isNotEmpty) ...[
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 170),
              child: Card(
                child: ListView.builder(
                  shrinkWrap: true,
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  itemCount: _httpTasks.length,
                  itemBuilder: (context, index) {
                    final task = _httpTasks[index];
                    final status = task['status']?.toString() ?? '';
                    final downloaded = task['downloaded'] is int
                        ? task['downloaded'] as int
                        : 0;
                    final total = task['total'] is int
                        ? task['total'] as int
                        : 0;
                    final active = status == 'queued' || status == 'downloading';
                    final speed = task['speed'] is int ? task['speed'] as int : 0;
                    final eta = task['etaSeconds'] is int
                        ? task['etaSeconds'] as int
                        : 0;
                    final value = total > 0
                        ? (downloaded / total).clamp(0.0, 1.0)
                        : null;
                    return ListTile(
                      dense: true,
                      leading: Icon(
                        status == 'completed'
                            ? Icons.check_circle
                            : status == 'failed'
                                ? Icons.error
                                : status == 'cancelled'
                                    ? Icons.cancel
                                    : Icons.download,
                        color: status == 'completed'
                            ? Colors.green
                            : status == 'failed'
                                ? Colors.red
                                : Colors.indigoAccent,
                      ),
                      title: Text(
                        task['name']?.toString() ?? '',
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontSize: 12),
                      ),
                      subtitle: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            status == 'failed'
                                ? (task['error']?.toString() ?? 'Lỗi')
                                : '${_formatBytes(downloaded)} / ${_formatBytes(total)}'
                                    '  •  $status'
                                    '${speed > 0 ? '  •  ${_formatBytes(speed)}/s' : ''}'
                                    '${eta > 0 ? '  •  ~${eta}s' : ''}',
                            style: const TextStyle(fontSize: 10),
                          ),
                          const SizedBox(height: 4),
                          LinearProgressIndicator(
                            value: value,
                            minHeight: 4,
                          ),
                        ],
                      ),
                      trailing: SizedBox(
                        width: (active || status == 'paused') ? 84 : 40,
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (status == 'downloading')
                              IconButton(
                                icon: const Icon(Icons.pause, size: 16),
                                tooltip: 'Tạm dừng',
                                onPressed: () => _httpPauseTask(
                                  task['id']?.toString() ?? '',
                                ),
                              ),
                            if (status == 'paused')
                              IconButton(
                                icon: const Icon(Icons.play_arrow, size: 16),
                                tooltip: 'Tải tiếp',
                                onPressed: () => _httpResumeTask(
                                  task['id']?.toString() ?? '',
                                ),
                              ),
                            if (active || status == 'paused')
                              IconButton(
                                icon: const Icon(Icons.close, size: 16),
                                tooltip: 'Hủy',
                                onPressed: () => _httpCancelTask(
                                  task['id']?.toString() ?? '',
                                ),
                              ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
              ),
            ),
            const SizedBox(height: 8),
          ],
          Expanded(
            child: _httpBrowsing && _httpRemoteItems.isEmpty
                ? const Center(child: CircularProgressIndicator())
                : Card(
                    child: _httpRemoteItems.isEmpty
                        ? const Center(
                            child: Text(
                              'Nhập địa chỉ server HTTP rồi bấm Kết nối để duyệt/tải file.',
                              style: TextStyle(color: Colors.grey),
                            ),
                          )
                        : GridView.builder(
                            padding: const EdgeInsets.all(8),
                            gridDelegate:
                                const SliverGridDelegateWithMaxCrossAxisExtent(
                              maxCrossAxisExtent: 150,
                              mainAxisSpacing: 12,
                              crossAxisSpacing: 12,
                              childAspectRatio: 0.82,
                            ),
                            itemCount: _httpVisibleItems.length,
                            itemBuilder: (context, index) {
                              final item = _httpVisibleItems[index];
                              final isDir = item['type'] == 'dir';
                              final name = item['name']?.toString() ?? '';
                              final size = item['size'] is int
                                  ? item['size'] as int
                                  : 0;
                              final path = item['path']?.toString() ?? '';
                              final selected = _httpSelected.contains(path);
                              final thumbUrl = _httpThumbnailUrl(item);
                              final fallbackIcon = Icon(
                                isDir ? Icons.folder : Icons.insert_drive_file,
                                size: 40,
                                color: isDir ? Colors.amber : Colors.indigoAccent,
                              );
                              Widget preview = fallbackIcon;
                              if (thumbUrl != null) {
                                preview = Image.network(
                                  thumbUrl,
                                  width: 56,
                                  height: 56,
                                  fit: BoxFit.cover,
                                  errorBuilder: (_, _, _) => fallbackIcon,
                                  loadingBuilder: (ctx, child, progress) =>
                                      progress == null
                                          ? child
                                          : const SizedBox(
                                              width: 56,
                                              height: 56,
                                              child: Center(
                                                child: CircularProgressIndicator(
                                                  strokeWidth: 2,
                                                ),
                                              ),
                                            ),
                                );
                              }

                              return Draggable<Map<String, dynamic>>(
                                data: item,
                                feedback: Material(
                                  elevation: 8,
                                  borderRadius: BorderRadius.circular(8),
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 12,
                                      vertical: 8,
                                    ),
                                    color: Theme.of(context).cardColor,
                                    child: Text(
                                      '${isDir ? '📁' : '📄'} $name',
                                      style: const TextStyle(fontSize: 12),
                                    ),
                                  ),
                                ),
                                childWhenDragging: const Opacity(
                                  opacity: 0.35,
                                  child: SizedBox.expand(),
                                ),
                                child: Card(
                                  clipBehavior: Clip.antiAlias,
                                  color: selected
                                      ? Colors.blue.withValues(alpha: 0.12)
                                      : null,
                                  shape: selected
                                      ? RoundedRectangleBorder(
                                          borderRadius: BorderRadius.circular(10),
                                          side: const BorderSide(
                                            color: Colors.blue,
                                            width: 2,
                                          ),
                                        )
                                      : null,
                                  child: InkWell(
                                    onTap: () => _httpToggleSelect(path),
                                    onDoubleTap: isDir
                                        ? () => _httpLoadList(path)
                                        : () {
                                            if (_isMediaName(name)) {
                                              _showMediaPreview(
                                                '$_baseUrl${Uri.parse(path).toString()}',
                                                name,
                                                user: _httpUserController.text.trim(),
                                                password: _httpPassController.text,
                                                streamUrl: Uri.parse(
                                                  '$_baseUrl/api/stream/http?url='
                                                  '${Uri.encodeComponent('$_httpRemoteBase$path')}'
                                                  '&user=${Uri.encodeComponent(_httpUserController.text.trim())}'
                                                  '&password=${Uri.encodeComponent(_httpPassController.text)}',
                                                ).toString(),
                                              );
                                            } else {
                                              _httpDownload(item);
                                            }
                                          },
                                    onSecondaryTapDown: (details) =>
                                        _httpShowMenu(item, details),
                                    onLongPress: () => _httpToggleSelect(path),
                                    child: Stack(
                                      children: [
                                        Padding(
                                          padding: const EdgeInsets.all(8),
                                          child: Column(
                                            mainAxisAlignment:
                                                MainAxisAlignment.center,
                                            children: [
                                              SizedBox(
                                                height: 56,
                                                child: Center(child: preview),
                                              ),
                                              const SizedBox(height: 6),
                                              Text(
                                                name,
                                                maxLines: 2,
                                                textAlign: TextAlign.center,
                                                overflow: TextOverflow.ellipsis,
                                                style: const TextStyle(
                                                  fontSize: 12,
                                                ),
                                              ),
                                              const SizedBox(height: 4),
                                              Text(
                                                isDir
                                                    ? 'Thư mục'
                                                    : _formatBytes(size),
                                                style: const TextStyle(
                                                  fontSize: 10,
                                                  color: Colors.grey,
                                                ),
                                              ),
                                              if (!isDir) ...[
                                                const SizedBox(height: 8),
                                                SizedBox(
                                                  width: double.infinity,
                                                  child: FilledButton.tonal(
                                                    onPressed: () =>
                                                        _httpDownload(item),
                                                    child: const Text(
                                                      'Tải xuống',
                                                      style: TextStyle(
                                                        fontSize: 11,
                                                      ),
                                                    ),
                                                  ),
                                                ),
                                              ],
                                            ],
                                          ),
                                        ),
                                        Positioned(
                                          top: 2,
                                          left: 2,
                                          child: GestureDetector(
                                            onTap: () =>
                                                _httpToggleSelect(path),
                                            child: IgnorePointer(
                                              child: Checkbox(
                                                value: selected,
                                                onChanged: null,
                                                materialTapTargetSize:
                                                    MaterialTapTargetSize
                                                        .shrinkWrap,
                                                visualDensity:
                                                    VisualDensity.compact,
                                              ),
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                              );
                            },
                          ),
                  ),
          ),
        ],
      ),
    );
  }

  Future<void> _fetchFtpTasks() async {
    final data = await _api('/api/ftp/tasks', silent: true);
    if (data == null || !mounted) return;
    final items = data['items'];
    setState(() {
      _ftpTasks = items is List
          ? items
              .whereType<Map>()
              .map((e) => Map<String, dynamic>.from(e))
              .toList()
          : <Map<String, dynamic>>[];
    });
  }

  Future<void> _ftpCancelTask(String id) async {
    final data = await _api(
      '/api/ftp/download/cancel',
      method: 'POST',
      body: <String, dynamic>{'taskId': id},
    );
    if (data != null && data['success'] == true) {
      _addLog('Đã hủy tác vụ FTP $id.');
      await _fetchFtpTasks();
    }
  }

  Future<void> _ftpScanServers() async {
    setState(() {
      _ftpScanningServers = true;
      _ftpScanResults = <Map<String, dynamic>>[];
    });
    _addLog('Đang quét mạng LAN tìm FTP server...');
    final data = await _api(
      '/api/scan?protocol=FTP',
      silent: true,
      timeout: const Duration(seconds: 30),
    );
    if (!mounted) return;
    final items = data?['items'];
    setState(() {
      _ftpScanningServers = false;
      if (items is List) {
        _ftpScanResults = items
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList();
      }
    });
    _addLog('Tìm thấy ${_ftpScanResults.length} FTP server.');
  }

  Future<void> _ftpConnect() async {
    final raw = _ftpHostController.text.trim();
    if (raw.isEmpty) {
      _addLog('Nhập host FTP trước.');
      return;
    }
    var host = raw.replaceFirst('ftp://', '');
    var port = 21;
    final colon = host.lastIndexOf(':');
    if (colon > 0) {
      port = int.tryParse(host.substring(colon + 1)) ?? 21;
      host = host.substring(0, colon);
    }
    setState(() => _ftpBrowsing = true);
    final data = await _api(
      '/api/ftp/connect',
      method: 'POST',
      body: <String, dynamic>{
        'host': host,
        'port': port,
        'user': _ftpUserController.text.trim(),
        'password': _ftpPassController.text,
      },
    );
    if (!mounted) return;
    if (data == null || data['success'] != true) {
      _addLog('FTP kết nối thất bại: ${data?['error'] ?? 'không rõ'}');
      setState(() => _ftpBrowsing = false);
      return;
    }
    _ftpSessionId = data['sessionId']?.toString() ?? '';
    _ftpRemotePath = '/';
    _ftpSelected.clear();
    _addLog('FTP đã đăng nhập $host:$port.');
    await _ftpLoadList('/');
  }

  Future<void> _ftpLoadList(String path) async {
    if (_ftpSessionId.isEmpty) return;
    setState(() => _ftpBrowsing = true);
    final data = await _api(
      '/api/ftp/list',
      method: 'POST',
      body: <String, dynamic>{'sessionId': _ftpSessionId, 'path': path},
    );
    if (!mounted) return;
    if (data != null && data['success'] == true) {
      final rawItems = data['items'];
      setState(() {
        _ftpRemoteItems = rawItems is List
            ? rawItems
                .whereType<Map>()
                .map((e) => Map<String, dynamic>.from(e))
                .toList()
            : <Map<String, dynamic>>[];
        _ftpRemotePath = path;
        _ftpSelected.clear();
        _ftpBrowsing = false;
      });
    } else {
      _addLog('FTP list lỗi: ${data?['error'] ?? 'không rõ'}');
      setState(() => _ftpBrowsing = false);
    }
  }

  Future<void> _ftpDownload(Map<String, dynamic> item) async {
    final name = item['name']?.toString() ?? 'file';
    final saveDir = _ftpSaveDirController.text.trim();
    final data = await _api(
      '/api/ftp/download/start',
      method: 'POST',
      body: <String, dynamic>{
        'sessionId': _ftpSessionId,
        'path': item['path']?.toString() ?? '',
        'name': name,
        'saveDir': saveDir,
      },
    );
    if (data != null && data['success'] == true) {
      _addLog('Đã bắt đầu tải FTP $name.');
      await _fetchFtpTasks();
    } else {
      _addLog('Tải FTP $name thất bại: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Future<void> _ftpDownloadSelection() async {
    final items = _ftpRemoteItems
        .where(
          (e) =>
              _ftpSelected.contains(e['path']?.toString()) &&
              e['type'] != 'dir',
        )
        .toList();
    if (items.isEmpty) {
      _addLog('Chọn ít nhất 1 file FTP để tải.');
      return;
    }
    for (final item in items) {
      await _ftpDownload(item);
    }
    _addLog('Đã bắt đầu tải ${items.length} file FTP.');
  }

  void _ftpToggleSelect(String path) {
    setState(() {
      if (_ftpSelected.contains(path)) {
        _ftpSelected.remove(path);
      } else {
        _ftpSelected.add(path);
      }
    });
  }

  void _ftpSelectAll() {
    setState(() {
      _ftpSelected.addAll(
        _ftpRemoteItems.map((e) => e['path']?.toString() ?? ''),
      );
    });
  }

  void _ftpUnselectAll() {
    setState(() => _ftpSelected.clear());
  }

  Future<void> _ftpCopyPath(String path) async {
    await Clipboard.setData(
      ClipboardData(text: 'ftp://${_ftpHostController.text}$path'),
    );
    _addLog('Đã sao chép URL FTP.');
  }

  Future<void> _ftpShowMenu(
    Map<String, dynamic> item,
    TapDownDetails details,
  ) async {
    final path = item['path']?.toString() ?? '';
    final name = item['name']?.toString() ?? '';
    final isDir = item['type'] == 'dir';
    final choice = await showMenu<String>(
      context: context,
      position: RelativeRect.fromLTRB(
        details.globalPosition.dx,
        details.globalPosition.dy,
        details.globalPosition.dx,
        details.globalPosition.dy,
      ),
      items: const <PopupMenuEntry<String>>[
        PopupMenuItem<String>(value: 'open', child: Text('Mở')),
        PopupMenuItem<String>(value: 'download', child: Text('Tải xuống')),
        PopupMenuItem<String>(value: 'copy', child: Text('Sao chép URL')),
        PopupMenuDivider(),
        PopupMenuItem<String>(value: 'rename', child: Text('Đổi tên')),
        PopupMenuItem<String>(value: 'delete', child: Text('Xoá')),
        PopupMenuItem<String>(value: 'mkdir', child: Text('Tạo thư mục')),
        PopupMenuDivider(),
        PopupMenuItem<String>(value: 'selectall', child: Text('Chọn tất cả')),
        PopupMenuItem<String>(value: 'unselect', child: Text('Bỏ chọn')),
      ],
    );
    switch (choice) {
      case 'rename':
      case 'delete':
      case 'mkdir':
        await _remoteOp('ftp', choice!, path, _ftpRemotePath);
        break;
      case 'open':
        if (isDir) {
          _ftpLoadList(path);
        } else if (_isMediaName(name)) {
          final preview = Uri.parse(
            '$_baseUrl/api/ftp/preview?sessionId=$_ftpSessionId'
            '&path=${Uri.encodeComponent(path)}',
          ).toString();
          final stream = Uri.parse(
            '$_baseUrl/api/stream/ftp?sessionId=$_ftpSessionId'
            '&path=${Uri.encodeComponent(path)}',
          ).toString();
          _showMediaPreview(preview, name, streamUrl: stream);
        } else {
          await _ftpDownload(item);
        }
        break;
      case 'download':
        if (isDir) {
          await _ftpDownloadSelection();
        } else {
          await _ftpDownload(item);
        }
        break;
      case 'copy':
        await _ftpCopyPath(path);
        break;
      case 'selectall':
        _ftpSelectAll();
        break;
      case 'unselect':
        _ftpUnselectAll();
        break;
    }
  }

  Widget _buildFtpClientTab() {
    return Padding(
      padding: const EdgeInsets.all(24.0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'FTP Client',
            style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16.0),
              child: Column(
                children: [
                  Row(
                    children: [
                      Expanded(
                        flex: 2,
                        child: TextField(
                          controller: _ftpHostController,
                          decoration: InputDecoration(
                            border: const OutlineInputBorder(),
                            labelText: 'Host FTP',
                            hintText: '$_localIp:$_ftpPort',
                          ),
                          onSubmitted: (_) => _ftpConnect(),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 90,
                        child: TextField(
                          controller: _ftpUserController,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'User',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 130,
                        child: TextField(
                          controller: _ftpPassController,
                          obscureText: true,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Password',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton.icon(
                        onPressed: _ftpScanningServers ? null : _ftpScanServers,
                        icon: _ftpScanningServers
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Icon(Icons.radar),
                        label: Text(_ftpScanningServers ? 'Đang quét...' : 'Quét FTP'),
                      ),
                      const SizedBox(width: 8),
                      FilledButton.icon(
                        onPressed: _ftpBrowsing ? null : _ftpConnect,
                        icon: const Icon(Icons.login),
                        label: Text(_ftpBrowsing ? 'Đang tải...' : 'Kết nối'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _ftpSaveDirController,
                    decoration: const InputDecoration(
                      border: OutlineInputBorder(),
                      labelText: 'Thư mục lưu file tải về',
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (_ftpScanResults.isNotEmpty) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              children: _ftpScanResults.map((result) {
                final host = result['host']?.toString() ?? '';
                final port = result['port']?.toString() ?? '';
                return ActionChip(
                  avatar: const Icon(Icons.wifi_find, size: 15),
                  label: Text('$host:$port', style: const TextStyle(fontSize: 12)),
                  onPressed: () {
                    _ftpHostController.text = '$host:$port';
                    _ftpConnect();
                  },
                );
              }).toList(),
            ),
          ],
          if (_ftpSessionId.isNotEmpty) ...[
            const SizedBox(height: 8),
            Row(
              children: [
                IconButton(
                  icon: const Icon(Icons.arrow_upward),
                  tooltip: 'Thư mục cha',
                  onPressed: () {
                    final parts = _ftpRemotePath.split('/')
                        .where((s) => s.isNotEmpty)
                        .toList();
                    if (parts.isNotEmpty) parts.removeLast();
                    _ftpLoadList('/${parts.join('/')}');
                  },
                ),
                IconButton(
                  icon: const Icon(Icons.upload_file),
                  tooltip: 'Tải lên thư mục này',
                  onPressed: () => _uploadToRemote('ftp', _ftpRemotePath),
                ),
                Expanded(
                  child: _buildPathBar(
                    _ftpRemotePath,
                    _ftpLoadList,
                    _ftpBookmarks,
                  ),
                ),
                TextButton.icon(
                  onPressed: _ftpUnselectAll,
                  icon: const Icon(Icons.deselect, size: 16),
                  label: Text('Bỏ chọn (${_ftpSelected.length})'),
                ),
                TextButton.icon(
                  onPressed: _ftpSelectAll,
                  icon: const Icon(Icons.select_all, size: 16),
                  label: const Text('Chọn tất cả'),
                ),
                IconButton(
                  icon: const Icon(Icons.refresh),
                  tooltip: 'Làm mới',
                  onPressed: () => _ftpLoadList(_ftpRemotePath),
                ),
              ],
            ),
            _buildSearchField(_ftpSearchController),
            DragTarget<Map<String, dynamic>>(
              onWillAcceptWithDetails: (_) => true,
              onAcceptWithDetails: (details) {
                final data = details.data;
                if (_ftpSelected.length > 1 &&
                    _ftpSelected.contains(data['path']?.toString())) {
                  _ftpDownloadSelection();
                } else {
                  _ftpDownload(data);
                }
              },
              builder: (context, candidate, rejected) {
                final active = candidate.isNotEmpty;
                return Container(
                  height: 52,
                  decoration: BoxDecoration(
                    color: active
                        ? Colors.green.withValues(alpha: 0.12)
                        : Colors.grey.withValues(alpha: 0.06),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(
                      color: active ? Colors.green : Colors.grey.shade400,
                      width: 2,
                    ),
                  ),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(Icons.cloud_download,
                          color: active ? Colors.green : Colors.grey),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          'Kéo file/thư mục vào đây để tải về: '
                          '${_ftpSaveDirController.text}',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 12,
                            color: active ? Colors.green : Colors.grey.shade700,
                          ),
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
            const SizedBox(height: 8),
          ],
          if (_ftpTasks.isNotEmpty) ...[
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 150),
              child: Card(
                child: ListView.builder(
                  shrinkWrap: true,
                  itemCount: _ftpTasks.length,
                  itemBuilder: (context, index) {
                    final task = _ftpTasks[index];
                    final status = task['status']?.toString() ?? '';
                    final active = status == 'queued' || status == 'downloading';
                    return ListTile(
                      dense: true,
                      leading: Icon(
                        status == 'completed'
                            ? Icons.check_circle
                            : status == 'failed'
                                ? Icons.error
                                : Icons.download,
                        color: status == 'completed' ? Colors.green : null,
                      ),
                      title: Text(
                        task['name']?.toString() ?? '',
                        style: const TextStyle(fontSize: 12),
                      ),
                      subtitle: Text(
                        _taskInfo(task, status),
                        style: const TextStyle(fontSize: 10),
                      ),
                      trailing: active
                          ? IconButton(
                              icon: const Icon(Icons.close, size: 16),
                              tooltip: 'Hủy',
                              onPressed: () => _ftpCancelTask(
                                task['id']?.toString() ?? '',
                              ),
                            )
                          : const SizedBox.shrink(),
                    );
                  },
                ),
              ),
            ),
            const SizedBox(height: 8),
          ],
          Expanded(
            child: _ftpBrowsing && _ftpRemoteItems.isEmpty
                ? const Center(child: CircularProgressIndicator())
                : Card(
                    child: _ftpRemoteItems.isEmpty
                        ? const Center(
                            child: Text(
                              'Nhập host FTP, user/pass rồi bấm Kết nối để duyệt file.',
                              style: TextStyle(color: Colors.grey),
                            ),
                          )
                        : GridView.builder(
                            padding: const EdgeInsets.all(8),
                            gridDelegate:
                                const SliverGridDelegateWithMaxCrossAxisExtent(
                              maxCrossAxisExtent: 150,
                              mainAxisSpacing: 12,
                              crossAxisSpacing: 12,
                              childAspectRatio: 0.82,
                            ),
                            itemCount: _ftpVisibleItems.length,
                            itemBuilder: (context, index) {
                              final item = _ftpVisibleItems[index];
                              final isDir = item['type'] == 'dir';
                              final name = item['name']?.toString() ?? '';
                              final size = item['size'] is int
                                  ? item['size'] as int
                                  : 0;
                              final path = item['path']?.toString() ?? '';
                              final selected = _ftpSelected.contains(path);
                              return Draggable<Map<String, dynamic>>(
                                data: item,
                                feedback: Material(
                                  elevation: 8,
                                  borderRadius: BorderRadius.circular(8),
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 12,
                                      vertical: 8,
                                    ),
                                    color: Theme.of(context).cardColor,
                                    child: Text('${isDir ? '📁' : '📄'} $name'),
                                  ),
                                ),
                                childWhenDragging: const Opacity(
                                  opacity: 0.35,
                                  child: SizedBox.expand(),
                                ),
                                child: Card(
                                  color: selected
                                      ? Colors.blue.withValues(alpha: 0.12)
                                      : null,
                                  shape: selected
                                      ? RoundedRectangleBorder(
                                          borderRadius: BorderRadius.circular(10),
                                          side: const BorderSide(
                                            color: Colors.blue,
                                            width: 2,
                                          ),
                                        )
                                      : null,
                                  child: InkWell(
                                    onTap: () => _ftpToggleSelect(path),
                                    onDoubleTap: isDir
                                        ? () => _ftpLoadList(path)
                                        : () {
                                            if (_isMediaName(name)) {
                                              final preview = Uri.parse(
                                                '$_baseUrl/api/ftp/preview'
                                                '?sessionId=$_ftpSessionId'
                                                '&path=${Uri.encodeComponent(path)}',
                                              ).toString();
                                              final stream = Uri.parse(
                                                '$_baseUrl/api/stream/ftp'
                                                '?sessionId=$_ftpSessionId'
                                                '&path=${Uri.encodeComponent(path)}',
                                              ).toString();
                                              _showMediaPreview(preview, name,
                                                  streamUrl: stream);
                                            } else {
                                              _ftpDownload(item);
                                            }
                                          },
                                    onSecondaryTapDown: (details) =>
                                        _ftpShowMenu(item, details),
                                    onLongPress: () => _ftpToggleSelect(path),
                                    child: Stack(
                                      children: [
                                        Padding(
                                          padding: const EdgeInsets.all(8),
                                          child: Column(
                                            mainAxisAlignment:
                                                MainAxisAlignment.center,
                                            children: [
                                              Icon(
                                                isDir
                                                    ? Icons.folder
                                                    : Icons.insert_drive_file,
                                                size: 40,
                                                color: isDir
                                                    ? Colors.amber
                                                    : Colors.indigoAccent,
                                              ),
                                              const SizedBox(height: 8),
                                              Text(
                                                name,
                                                maxLines: 2,
                                                textAlign: TextAlign.center,
                                                overflow: TextOverflow.ellipsis,
                                                style: const TextStyle(fontSize: 12),
                                              ),
                                              const SizedBox(height: 4),
                                              Text(
                                                isDir
                                                    ? 'Thư mục'
                                                    : _formatBytes(size),
                                                style: const TextStyle(
                                                  fontSize: 10,
                                                  color: Colors.grey,
                                                ),
                                              ),
                                              if (!isDir) ...[
                                                const SizedBox(height: 8),
                                                SizedBox(
                                                  width: double.infinity,
                                                  child: FilledButton.tonal(
                                                    onPressed: () =>
                                                        _ftpDownload(item),
                                                    child: const Text(
                                                      'Tải xuống',
                                                      style: TextStyle(fontSize: 11),
                                                    ),
                                                  ),
                                                ),
                                              ],
                                            ],
                                          ),
                                        ),
                                        Positioned(
                                          top: 2,
                                          left: 2,
                                          child: GestureDetector(
                                            onTap: () => _ftpToggleSelect(path),
                                            child: IgnorePointer(
                                              child: Checkbox(
                                                value: selected,
                                                onChanged: null,
                                                materialTapTargetSize:
                                                    MaterialTapTargetSize.shrinkWrap,
                                                visualDensity: VisualDensity.compact,
                                              ),
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                              );
                            },
                          ),
                  ),
          ),
        ],
      ),
    );
  }

  Future<void> _fetchSmbTasks() async {
    final data = await _api('/api/smb/tasks', silent: true);
    if (data == null || !mounted) return;
    final items = data['items'];
    setState(() {
      _smbTasks = items is List
          ? items
              .whereType<Map>()
              .map((e) => Map<String, dynamic>.from(e))
              .toList()
          : <Map<String, dynamic>>[];
    });
  }

  Future<void> _smbCancelTask(String id) async {
    final data = await _api(
      '/api/smb/download/cancel',
      method: 'POST',
      body: <String, dynamic>{'taskId': id},
    );
    if (data != null && data['success'] == true) {
      await _fetchSmbTasks();
    }
  }

  Future<void> _smbScanServers() async {
    setState(() {
      _smbScanningServers = true;
      _smbScanResults = <Map<String, dynamic>>[];
    });
    final data = await _api(
      '/api/scan?protocol=SMB',
      silent: true,
      timeout: const Duration(seconds: 30),
    );
    if (!mounted) return;
    final items = data?['items'];
    setState(() {
      _smbScanningServers = false;
      if (items is List) {
        _smbScanResults = items
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList();
      }
    });
    _addLog('Tìm thấy ${_smbScanResults.length} máy SMB.');
  }

  Future<void> _smbLoadShares() async {
    final host = _smbHostController.text.trim();
    if (host.isEmpty) {
      _addLog('Nhập host trước khi lấy share.');
      return;
    }
    final data = await _api(
      '/api/smb/shares',
      method: 'POST',
      body: <String, dynamic>{
        'host': host,
        'user': _smbUserController.text.trim(),
        'password': _smbPassController.text,
      },
    );
    if (data != null && data['success'] == true) {
      final raw = data['items'];
      setState(() {
        _smbShares = raw is List
            ? raw.whereType<String>().toList()
            : <String>[];
      });
      _addLog('Tìm thấy ${_smbShares.length} share trên $host.');
    } else {
      _addLog('Lấy share lỗi: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Future<void> _smbConnect() async {
    final raw = _smbHostController.text.trim();
    if (raw.isEmpty) {
      _addLog('Nhập host SMB trước.');
      return;
    }
    var host = raw.replaceFirst('smb://', '');
    final slash = host.indexOf('/');
    var share = _smbShareController.text.trim();
    if (slash > 0) {
      final parts = host.substring(slash + 1).split('/');
      if (share.isEmpty && parts.isNotEmpty) share = parts.first;
      host = host.substring(0, slash);
    }
    setState(() => _smbBrowsing = true);
    final data = await _api(
      '/api/smb/connect',
      method: 'POST',
      body: <String, dynamic>{
        'host': host,
        'share': share,
        'user': _smbUserController.text.trim(),
        'password': _smbPassController.text,
      },
    );
    if (!mounted) return;
    if (data == null || data['success'] != true) {
      _addLog('SMB kết nối thất bại: ${data?['error'] ?? 'không rõ'}');
      setState(() => _smbBrowsing = false);
      return;
    }
    _smbSessionId = data['sessionId']?.toString() ?? '';
    _smbPath = '/';
    _smbSelected.clear();
    _addLog('SMB đã kết nối \\\\$host\\$share.');
    await _smbLoadList('/');
  }

  Future<void> _smbLoadList(String path) async {
    if (_smbSessionId.isEmpty) return;
    setState(() => _smbBrowsing = true);
    final data = await _api(
      '/api/smb/list',
      method: 'POST',
      body: <String, dynamic>{'sessionId': _smbSessionId, 'path': path},
    );
    if (!mounted) return;
    if (data != null && data['success'] == true) {
      final raw = data['items'];
      setState(() {
        _smbItems = raw is List
            ? raw
                .whereType<Map>()
                .map((e) => Map<String, dynamic>.from(e))
                .toList()
            : <Map<String, dynamic>>[];
        _smbPath = path;
        _smbSelected.clear();
        _smbBrowsing = false;
      });
    } else {
      _addLog('SMB list lỗi: ${data?['error'] ?? 'không rõ'}');
      setState(() => _smbBrowsing = false);
    }
  }

  Future<void> _smbDownload(Map<String, dynamic> item) async {
    final name = item['name']?.toString() ?? 'file';
    final data = await _api(
      '/api/smb/download/start',
      method: 'POST',
      body: <String, dynamic>{
        'sessionId': _smbSessionId,
        'path': item['path']?.toString() ?? '',
        'name': name,
        'saveDir': _smbSaveDirController.text.trim(),
      },
    );
    if (data != null && data['success'] == true) {
      _addLog('Đã bắt đầu tải SMB $name.');
      await _fetchSmbTasks();
    } else {
      _addLog('Tải SMB $name lỗi: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Future<void> _smbDownloadSelection() async {
    final items = _smbItems
        .where(
          (e) =>
              _smbSelected.contains(e['path']?.toString()) &&
              e['type'] != 'dir',
        )
        .toList();
    if (items.isEmpty) {
      _addLog('Chọn ít nhất 1 file SMB để tải.');
      return;
    }
    for (final item in items) {
      await _smbDownload(item);
    }
  }

  void _smbToggleSelect(String path) {
    setState(() {
      if (_smbSelected.contains(path)) {
        _smbSelected.remove(path);
      } else {
        _smbSelected.add(path);
      }
    });
  }

  void _smbSelectAll() {
    setState(() {
      _smbSelected.addAll(_smbItems.map((e) => e['path']?.toString() ?? ''));
    });
  }

  void _smbUnselectAll() {
    setState(() => _smbSelected.clear());
  }

  Future<void> _smbShowMenu(
    Map<String, dynamic> item,
    TapDownDetails details,
  ) async {
    final choice = await showMenu<String>(
      context: context,
      position: RelativeRect.fromLTRB(
        details.globalPosition.dx,
        details.globalPosition.dy,
        details.globalPosition.dx,
        details.globalPosition.dy,
      ),
      items: const <PopupMenuEntry<String>>[
        PopupMenuItem<String>(value: 'open', child: Text('Mở')),
        PopupMenuItem<String>(value: 'download', child: Text('Tải xuống')),
        PopupMenuDivider(),
        PopupMenuItem<String>(value: 'rename', child: Text('Đổi tên')),
        PopupMenuItem<String>(value: 'delete', child: Text('Xoá')),
        PopupMenuItem<String>(value: 'mkdir', child: Text('Tạo thư mục')),
        PopupMenuDivider(),
        PopupMenuItem<String>(value: 'selectall', child: Text('Chọn tất cả')),
        PopupMenuItem<String>(value: 'unselect', child: Text('Bỏ chọn')),
      ],
    );
    final path = item['path']?.toString() ?? '';
    final name = item['name']?.toString() ?? '';
    final isDir = item['type'] == 'dir';
    switch (choice) {
      case 'rename':
      case 'delete':
      case 'mkdir':
        await _remoteOp('smb', choice!, path, _smbPath);
        break;
      case 'open':
        if (isDir) {
          _smbLoadList(path);
        } else if (_isMediaName(name)) {
          final preview = Uri.parse(
            '$_baseUrl/api/smb/preview?sessionId=$_smbSessionId'
            '&path=${Uri.encodeComponent(path)}',
          ).toString();
          final stream = Uri.parse(
            '$_baseUrl/api/stream/smb?sessionId=$_smbSessionId'
            '&path=${Uri.encodeComponent(path)}',
          ).toString();
          _showMediaPreview(preview, name, streamUrl: stream);
        } else {
          await _smbDownload(item);
        }
        break;
      case 'download':
        if (isDir) {
          await _smbDownloadSelection();
        } else {
          await _smbDownload(item);
        }
        break;
      case 'selectall':
        _smbSelectAll();
        break;
      case 'unselect':
        _smbUnselectAll();
        break;
    }
  }

  Widget _buildSmbClientTab() {
    return Padding(
      padding: const EdgeInsets.all(24.0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'SMB Client',
            style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16.0),
              child: Column(
                children: [
                  Row(
                    children: [
                      Expanded(
                        flex: 2,
                        child: TextField(
                          controller: _smbHostController,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Host / IP',
                            hintText: '192.168.1.100',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: TextField(
                          controller: _smbShareController,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Thư mục / Share',
                            hintText: 'Shared',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 120,
                        child: TextField(
                          controller: _smbUserController,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Username',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 140,
                        child: TextField(
                          controller: _smbPassController,
                          obscureText: true,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Password',
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _smbSaveDirController,
                          decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Thư mục lưu file tải về',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton.icon(
                        onPressed: _smbScanningServers ? null : _smbScanServers,
                        icon: const Icon(Icons.radar),
                        label: const Text('Quét SMB'),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton.icon(
                        onPressed: _smbLoadShares,
                        icon: const Icon(Icons.folder_shared),
                        label: const Text('Lấy share'),
                      ),
                      const SizedBox(width: 8),
                      FilledButton.icon(
                        onPressed: _smbBrowsing ? null : _smbConnect,
                        icon: const Icon(Icons.login),
                        label: Text(_smbBrowsing ? 'Đang tải...' : 'Kết nối'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          if (_smbScanResults.isNotEmpty) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              children: _smbScanResults.map((r) {
                final host = r['host']?.toString() ?? '';
                return ActionChip(
                  label: Text(host, style: const TextStyle(fontSize: 12)),
                  onPressed: () {
                    _smbHostController.text = host;
                    _smbLoadShares();
                  },
                );
              }).toList(),
            ),
          ],
          if (_smbShares.isNotEmpty) ...[
            const SizedBox(height: 6),
            Wrap(
              spacing: 8,
              children: _smbShares
                  .map(
                    (share) => ActionChip(
                      avatar: const Icon(Icons.folder, size: 15),
                      label: Text(share, style: const TextStyle(fontSize: 12)),
                      onPressed: () => _smbShareController.text = share,
                    ),
                  )
                  .toList(),
            ),
          ],
          if (_smbSessionId.isNotEmpty) ...[
            const SizedBox(height: 8),
            Row(
              children: [
                IconButton(
                  icon: const Icon(Icons.arrow_upward),
                  onPressed: () {
                    final parts = _smbPath.split('/')
                        .where((s) => s.isNotEmpty)
                        .toList();
                    if (parts.isNotEmpty) parts.removeLast();
                    _smbLoadList('/${parts.join('/')}');
                  },
                ),
                IconButton(
                  icon: const Icon(Icons.upload_file),
                  tooltip: 'Tải lên thư mục này',
                  onPressed: () => _uploadToRemote('smb', _smbPath),
                ),
                Expanded(
                  child: _buildPathBar(
                    _smbPath,
                    _smbLoadList,
                    _smbBookmarks,
                  ),
                ),
                TextButton.icon(
                  onPressed: _smbUnselectAll,
                  icon: const Icon(Icons.deselect, size: 16),
                  label: Text('Bỏ chọn (${_smbSelected.length})'),
                ),
                TextButton.icon(
                  onPressed: _smbSelectAll,
                  icon: const Icon(Icons.select_all, size: 16),
                  label: const Text('Chọn tất cả'),
                ),
                IconButton(
                  icon: const Icon(Icons.refresh),
                  onPressed: () => _smbLoadList(_smbPath),
                ),
              ],
            ),
            _buildSearchField(_smbSearchController),
            DragTarget<Map<String, dynamic>>(
              onWillAcceptWithDetails: (_) => true,
              onAcceptWithDetails: (details) {
                final data = details.data;
                if (_smbSelected.length > 1 &&
                    _smbSelected.contains(data['path']?.toString())) {
                  _smbDownloadSelection();
                } else {
                  _smbDownload(data);
                }
              },
              builder: (context, candidate, rejected) {
                final active = candidate.isNotEmpty;
                return Container(
                  height: 50,
                  decoration: BoxDecoration(
                    color: active
                        ? Colors.green.withValues(alpha: 0.12)
                        : Colors.grey.withValues(alpha: 0.06),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(
                      color: active ? Colors.green : Colors.grey.shade400,
                      width: 2,
                    ),
                  ),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(Icons.cloud_download,
                          color: active ? Colors.green : Colors.grey),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          'Kéo file/thư mục vào đây để tải về: '
                          '${_smbSaveDirController.text}',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 12,
                            color: active ? Colors.green : Colors.grey.shade700,
                          ),
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
            const SizedBox(height: 8),
          ],
          if (_smbTasks.isNotEmpty) ...[
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 140),
              child: Card(
                child: ListView.builder(
                  shrinkWrap: true,
                  itemCount: _smbTasks.length,
                  itemBuilder: (context, index) {
                    final task = _smbTasks[index];
                    final status = task['status']?.toString() ?? '';
                    final active = status == 'queued' || status == 'downloading';
                    return ListTile(
                      dense: true,
                      leading: Icon(
                        status == 'completed' ? Icons.check_circle : Icons.download,
                        color: status == 'completed' ? Colors.green : null,
                      ),
                      title: Text(
                        task['name']?.toString() ?? '',
                        style: const TextStyle(fontSize: 12),
                      ),
                      subtitle: Text(
                        _taskInfo(task, status),
                        style: const TextStyle(fontSize: 10),
                      ),
                      trailing: active
                          ? IconButton(
                              icon: const Icon(Icons.close, size: 16),
                              onPressed: () => _smbCancelTask(
                                task['id']?.toString() ?? '',
                              ),
                            )
                          : const SizedBox.shrink(),
                    );
                  },
                ),
              ),
            ),
            const SizedBox(height: 8),
          ],
          Expanded(
            child: _smbBrowsing && _smbItems.isEmpty
                ? const Center(child: CircularProgressIndicator())
                : Card(
                    child: _smbItems.isEmpty
                        ? const Center(
                            child: Text(
                              'Nhập host, thư mục/share, user/pass rồi bấm Kết nối.',
                              style: TextStyle(color: Colors.grey),
                            ),
                          )
                        : GridView.builder(
                            padding: const EdgeInsets.all(8),
                            gridDelegate:
                                const SliverGridDelegateWithMaxCrossAxisExtent(
                              maxCrossAxisExtent: 150,
                              mainAxisSpacing: 12,
                              crossAxisSpacing: 12,
                              childAspectRatio: 0.82,
                            ),
                            itemCount: _smbVisibleItems.length,
                            itemBuilder: (context, index) {
                              final item = _smbVisibleItems[index];
                              final isDir = item['type'] == 'dir';
                              final name = item['name']?.toString() ?? '';
                              final size = item['size'] is int
                                  ? item['size'] as int
                                  : 0;
                              final path = item['path']?.toString() ?? '';
                              final selected = _smbSelected.contains(path);
                              return Draggable<Map<String, dynamic>>(
                                data: item,
                                feedback: Material(
                                  elevation: 8,
                                  borderRadius: BorderRadius.circular(8),
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 12,
                                      vertical: 8,
                                    ),
                                    color: Theme.of(context).cardColor,
                                    child: Text('${isDir ? '📁' : '📄'} $name'),
                                  ),
                                ),
                                childWhenDragging: const Opacity(
                                  opacity: 0.35,
                                  child: SizedBox.expand(),
                                ),
                                child: Card(
                                  color: selected
                                      ? Colors.blue.withValues(alpha: 0.12)
                                      : null,
                                  shape: selected
                                      ? RoundedRectangleBorder(
                                          borderRadius: BorderRadius.circular(10),
                                          side: const BorderSide(
                                            color: Colors.blue,
                                            width: 2,
                                          ),
                                        )
                                      : null,
                                  child: InkWell(
                                    onTap: () => _smbToggleSelect(path),
                                    onDoubleTap: isDir
                                        ? () => _smbLoadList(path)
                                        : () {
                                            if (_isMediaName(name)) {
                                              final preview = Uri.parse(
                                                '$_baseUrl/api/smb/preview'
                                                '?sessionId=$_smbSessionId'
                                                '&path=${Uri.encodeComponent(path)}',
                                              ).toString();
                                              final stream = Uri.parse(
                                                '$_baseUrl/api/stream/smb'
                                                '?sessionId=$_smbSessionId'
                                                '&path=${Uri.encodeComponent(path)}',
                                              ).toString();
                                              _showMediaPreview(preview, name,
                                                  streamUrl: stream);
                                            } else {
                                              _smbDownload(item);
                                            }
                                          },
                                    onSecondaryTapDown: (details) =>
                                        _smbShowMenu(item, details),
                                    onLongPress: () => _smbToggleSelect(path),
                                    child: Stack(
                                      children: [
                                        Padding(
                                          padding: const EdgeInsets.all(8),
                                          child: Column(
                                            mainAxisAlignment:
                                                MainAxisAlignment.center,
                                            children: [
                                              Icon(
                                                isDir
                                                    ? Icons.folder
                                                    : Icons.insert_drive_file,
                                                size: 40,
                                                color: isDir
                                                    ? Colors.amber
                                                    : Colors.indigoAccent,
                                              ),
                                              const SizedBox(height: 8),
                                              Text(
                                                name,
                                                maxLines: 2,
                                                textAlign: TextAlign.center,
                                                overflow: TextOverflow.ellipsis,
                                                style: const TextStyle(fontSize: 12),
                                              ),
                                              const SizedBox(height: 4),
                                              Text(
                                                isDir
                                                    ? 'Thư mục'
                                                    : _formatBytes(size),
                                                style: const TextStyle(
                                                  fontSize: 10,
                                                  color: Colors.grey,
                                                ),
                                              ),
                                              if (!isDir) ...[
                                                const SizedBox(height: 8),
                                                SizedBox(
                                                  width: double.infinity,
                                                  child: FilledButton.tonal(
                                                    onPressed: () =>
                                                        _smbDownload(item),
                                                    child: const Text(
                                                      'Tải xuống',
                                                      style: TextStyle(fontSize: 11),
                                                    ),
                                                  ),
                                                ),
                                              ],
                                            ],
                                          ),
                                        ),
                                        Positioned(
                                          top: 2,
                                          left: 2,
                                          child: GestureDetector(
                                            onTap: () => _smbToggleSelect(path),
                                            child: IgnorePointer(
                                              child: Checkbox(
                                                value: selected,
                                                onChanged: null,
                                                materialTapTargetSize:
                                                    MaterialTapTargetSize.shrinkWrap,
                                                visualDensity: VisualDensity.compact,
                                              ),
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                              );
                            },
                          ),
                  ),
          ),
        ],
      ),
    );
  }

  Widget _buildClipboardTab() {
    return Padding(
      padding: const EdgeInsets.all(24.0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('Clipboard & Text Sync 2 chiều', style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold)),
          const SizedBox(height: 6),
          Text(
            'Nội dung được lưu trên Backend và đồng bộ với PC Link Portal. Cập nhật lần cuối: ${_clipboardUpdatedAt.isEmpty ? 'chưa có' : _clipboardUpdatedAt.substring(0, 19).replaceAll('T', ' ')}',
            style: const TextStyle(fontSize: 12, color: Colors.grey),
          ),
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(20.0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Soạn nội dung gửi đi', style: TextStyle(color: Colors.grey)),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _clipboardController,
                    maxLines: 6,
                    decoration: const InputDecoration(
                      border: OutlineInputBorder(),
                      labelText: 'Nội dung chia sẻ',
                    ),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 12,
                    children: [
                      FilledButton.icon(
                        onPressed: _pushClipboard,
                        icon: const Icon(Icons.send),
                        label: const Text('Đẩy nội dung đi'),
                      ),
                      FilledButton.tonal(
                        onPressed: _pullClipboard,
                        child: const Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(Icons.download, size: 18),
                            SizedBox(width: 8),
                            Text('Lấy từ Backend'),
                          ],
                        ),
                      ),
                      OutlinedButton.icon(
                        onPressed: _readSystemClipboard,
                        icon: const Icon(Icons.content_paste),
                        label: const Text('Đọc clipboard hệ thống'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(20.0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Nội dung hiện có trên Backend (đồng bộ tự động mỗi 5 giây):',
                    style: TextStyle(fontSize: 13, color: Colors.greenAccent),
                  ),
                  const SizedBox(height: 8),
                  SelectableText(
                    _remoteClipboard.isEmpty ? '(trống)' : _remoteClipboard,
                    style: const TextStyle(fontSize: 13, color: Colors.white70),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _sendAttachment() async {
    if (_sendingAttachment) return;
    try {
      final pickedFiles = await FilePicker.pickFiles();
      if (pickedFiles.isEmpty) return;
      final picked = pickedFiles.first;
      setState(() => _sendingAttachment = true);
      final bytes = await picked.xFile.readAsBytes();
      final text = _messageController.text.trim();
      final uri = Uri.parse(
        '$_baseUrl/api/messages/file?name=${Uri.encodeComponent(picked.name)}'
        '&text=${Uri.encodeComponent(text)}&sender=desktop'
        '&replyTo=${Uri.encodeComponent(_replyToId)}',
      );
      final response = await http
          .post(
            uri,
            headers: <String, String>{'content-type': 'application/octet-stream'},
            body: bytes,
          )
          .timeout(const Duration(seconds: 60));
      if (response.statusCode == 200) {
        _messageController.clear();
        setState(() {
          _replyToId = '';
          _replyToText = '';
        });
        await _fetchMessages(silent: true);
        _addLog('Đã gửi đính kèm ${picked.name}.');
      } else {
        _addLog('Gửi file lỗi: HTTP ${response.statusCode}');
      }
    } catch (e) {
      _addLog('Gửi file lỗi: $e');
    } finally {
      if (mounted) setState(() => _sendingAttachment = false);
    }
  }

  Future<void> _openAttachment(String name) async {
    final data = await _api(
      '/api/messages/open',
      method: 'POST',
      body: <String, dynamic>{'name': name},
    );
    if (data?['success'] != true) {
      _addLog('Mở file lỗi: ${data?['error'] ?? 'không rõ'}');
    }
  }

  Future<void> _saveAttachment(String name, String url) async {
    final fullUrl = Uri.parse('$_baseUrl$url').toString();
    final data = await _api(
      '/api/http/download/start',
      method: 'POST',
      body: <String, dynamic>{
        'url': fullUrl,
        'saveDir': _httpSaveDirController.text.trim(),
      },
    );
    if (data != null && data['success'] == true) {
      _addLog('Đã lưu $name về thư mục tải xuống.');
    } else {
      _addLog('Lưu file lỗi: ${data?['error'] ?? 'không rõ'}');
    }
  }

  void _previewAttachment(Map<String, dynamic> message) {
    final name = message['attachmentName']?.toString() ?? 'file';
    final url = message['attachmentUrl']?.toString() ?? '';
    final realPath = message['attachmentPath']?.toString() ?? '';
    final lower = name.toLowerCase();
    final isImage = <String>[
      '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp',
    ].any(lower.endsWith);
    final isMedia = <String>[
      '.mp4', '.mkv', '.avi', '.mov', '.webm', '.mp3', '.m4a', '.wav', '.flac',
    ].any(lower.endsWith);
    final thumbUrl = isMedia && realPath.isNotEmpty
        ? '$_baseUrl/api/thumb?path=${Uri.encodeComponent(realPath)}&size=400'
        : '';

    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(name, overflow: TextOverflow.ellipsis),
        content: SizedBox(
          width: 480,
          height: isImage || isMedia ? 380 : 140,
          child: isImage
              ? Image.network('$_baseUrl$url', fit: BoxFit.contain)
              : isMedia
                  ? GestureDetector(
                      onTap: () {
                        Navigator.pop(ctx);
                        // Attachment là file trên PC: phát trong popup bằng URL
                        // preview có Range, không mở Edge.
                        _showMediaPreview('$_baseUrl$url', name,
                            streamUrl: '$_baseUrl$url');
                      },
                      child: Stack(
                        alignment: Alignment.center,
                        children: [
                          Image.network(thumbUrl, fit: BoxFit.contain),
                          Container(
                            padding: const EdgeInsets.all(14),
                            decoration: const BoxDecoration(
                              color: Colors.black54,
                              shape: BoxShape.circle,
                            ),
                            child: const Icon(Icons.play_arrow,
                                color: Colors.white, size: 36),
                          ),
                        ],
                      ),
                    )
                  : Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.insert_drive_file, size: 48),
                          const SizedBox(height: 12),
                          Text(
                            '${message['attachmentSize'] ?? 0} bytes',
                            style: const TextStyle(color: Colors.grey),
                          ),
                        ],
                      ),
                    ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Đóng'),
          ),
          TextButton(
            onPressed: () {
              Navigator.pop(ctx);
              _saveAttachment(name, url);
            },
            child: const Text('Lưu về máy'),
          ),
          if (!isImage)
            TextButton(
              onPressed: () {
                Navigator.pop(ctx);
                if (isMedia) {
                  _showMediaPreview('$_baseUrl$url', name,
                      streamUrl: '$_baseUrl$url');
                } else {
                  _openAttachment(name);
                }
              },
              child: Text(isMedia ? 'Phát trong app' : 'Mở bằng app'),
            ),
        ],
      ),
    );
  }

  bool _isMediaName(String name) {
    final lower = name.toLowerCase();
    return <String>[
      '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp',
      '.mp4', '.mkv', '.avi', '.mov', '.webm',
      '.mp3', '.m4a', '.wav', '.flac', '.aac', '.ogg',
    ].any(lower.endsWith);
  }

  Map<String, dynamic> _playlistFor(String streamUrl, String name) {
    final isFtp = streamUrl.contains('/api/stream/ftp');
    final isSmb = streamUrl.contains('/api/stream/smb');
    final items = isFtp
        ? _ftpVisibleItems
        : isSmb
            ? _smbVisibleItems
            : _httpVisibleItems;
    final result = <Map<String, dynamic>>[];
    var index = 0;
    for (final item in items) {
      final n = item['name']?.toString() ?? '';
      final p = item['path']?.toString() ?? '';
      if (!_isMediaName(n)) continue;
      late final String url;
      if (isFtp) {
        url = '$_baseUrl/api/stream/ftp?sessionId=$_ftpSessionId'
            '&path=${Uri.encodeComponent(p)}';
      } else if (isSmb) {
        url = '$_baseUrl/api/stream/smb?sessionId=$_smbSessionId'
            '&path=${Uri.encodeComponent(p)}';
      } else {
        url = '$_baseUrl/api/stream/http?url='
            '${Uri.encodeComponent('$_httpRemoteBase$p')}'
            '&user=${Uri.encodeComponent(_httpUserController.text.trim())}'
            '&password=${Uri.encodeComponent(_httpPassController.text)}';
      }
      if (n == name) index = result.length;
      result.add(<String, dynamic>{'name': n, 'url': url});
    }
    return <String, dynamic>{'items': result, 'index': index};
  }

  void _showMediaPreview(
    String url,
    String name, {
    String user = '',
    String password = '',
    String streamUrl = '',
  }) {
    final lower = name.toLowerCase();
    final isImage = <String>[
      '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp',
    ].any(lower.endsWith);

    if (!isImage) {
      // Mở cửa sổ app-mode riêng: không tab/thanh địa chỉ, để nổi được.
      final src = streamUrl.isNotEmpty ? streamUrl : url;
      final pl = _playlistFor(src, name);
      final plItems = (pl['items'] as List).cast<Map<String, dynamic>>();
      _api(
        '/api/media/open-window',
        method: 'POST',
        body: <String, dynamic>{
          'streamUrl': src,
          'name': name,
          'playlist': plItems,
          'index': pl['index'] as int,
        },
      ).then((data) {
        if (data?['success'] != true) {
          _addLog('Mở cửa sổ phát lỗi: ${data?['error'] ?? 'không rõ'}');
        }
      }).catchError((e) {
        _addLog('Mở cửa sổ phát lỗi: $e');
      });
      return;
    }

    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(name, overflow: TextOverflow.ellipsis),
        content: SizedBox(
          width: 640,
          height: 480,
          child: Image.network(
            url,
            fit: BoxFit.contain,
            errorBuilder: (_, _, _) => const Center(
              child: Icon(Icons.broken_image, size: 48),
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Đóng'),
          ),
        ],
      ),
    );
  }

  Widget _buildAttachmentPreview(Map<String, dynamic> message) {
    final name = message['attachmentName']?.toString() ?? 'file';
    final url = message['attachmentUrl']?.toString() ?? '';
    final realPath = message['attachmentPath']?.toString() ?? '';
    final lower = name.toLowerCase();
    final isImage = <String>[
      '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp',
    ].any(lower.endsWith);
    final isMedia = <String>[
      '.mp4', '.mkv', '.avi', '.mov', '.webm', '.mp3', '.m4a', '.wav', '.flac',
    ].any(lower.endsWith);

    Widget preview;
    if (isImage) {
      preview = ClipRRect(
        borderRadius: BorderRadius.circular(10),
        child: Image.network(
          '$_baseUrl$url',
          height: 170,
          fit: BoxFit.cover,
          errorBuilder: (_, _, _) => const Icon(Icons.image, size: 48),
        ),
      );
    } else if (isMedia && realPath.isNotEmpty) {
      preview = ClipRRect(
        borderRadius: BorderRadius.circular(10),
        child: Stack(
          alignment: Alignment.center,
          children: [
            Image.network(
              '$_baseUrl/api/thumb?path=${Uri.encodeComponent(realPath)}&size=300',
              height: 150,
              fit: BoxFit.cover,
              errorBuilder: (_, _, _) => Container(
                width: 180,
                height: 110,
                color: Colors.black26,
                child: const Icon(Icons.play_circle_fill, size: 48),
              ),
            ),
            const Icon(Icons.play_circle_fill, color: Colors.white, size: 44),
          ],
        ),
      );
    } else {
      preview = Container(
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: Colors.black26,
          borderRadius: BorderRadius.circular(10),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.insert_drive_file),
            const SizedBox(width: 8),
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 180),
              child: Text(
                name,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontSize: 12),
              ),
            ),
          ],
        ),
      );
    }

    return GestureDetector(
      onTap: () => _previewAttachment(message),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          preview,
          const SizedBox(height: 4),
          Text(
            name,
            style: const TextStyle(fontSize: 10, color: Colors.white70),
            overflow: TextOverflow.ellipsis,
          ),
        ],
      ),
    );
  }

  Future<void> _adbRefresh() async {
    final data = await _api('/api/adb/status', silent: true);
    if (data == null || !mounted) return;
    setState(() => _adbStatus = data);
    final devices = (data['devices'] as List?) ?? const <dynamic>[];
    final serials = devices
        .whereType<Map>()
        .map((e) => e['serial']?.toString() ?? '')
        .where((s) => s.isNotEmpty)
        .toList();
    if (serials.isEmpty && _adbSelectedSerial.isNotEmpty) {
      setState(() => _adbSelectedSerial = '');
    } else if (serials.isNotEmpty && !serials.contains(_adbSelectedSerial)) {
      setState(() => _adbSelectedSerial = serials.first);
    }
  }

  Future<void> _adbAction(
    String path,
    Map<String, dynamic> body, {
    String? okLog,
  }) async {
    if (!mounted) return;
    setState(() => _adbBusy = true);
    try {
      final data = await _api(path, method: 'POST', body: body);
      if (data?['success'] == true) {
        _addLog(okLog ?? data?['message']?.toString() ?? 'ADB: thành công');
      } else {
        _addLog('Lỗi ADB: ${data?['error'] ?? data?['message'] ?? 'không rõ'}');
      }
      await _adbRefresh();
    } catch (e) {
      _addLog('Lỗi ADB: $e');
    } finally {
      if (mounted) setState(() => _adbBusy = false);
    }
  }

  Future<void> _adbConnect() async {
    await _adbAction(
      '/api/adb/connect',
      <String, dynamic>{
        'host': _adbHostController.text.trim(),
        'port': int.tryParse(_adbPortController.text.trim()) ?? 5555,
      },
      okLog: 'Đã gửi lệnh adb connect',
    );
    if (_adbPairHostController.text.trim().isEmpty) {
      _adbPairHostController.text = _adbHostController.text.trim();
    }
  }

  Future<void> _adbPair() async {
    final host = _adbPairHostController.text.trim().isEmpty
        ? _adbHostController.text.trim()
        : _adbPairHostController.text.trim();
    await _adbAction(
      '/api/adb/pair',
      <String, dynamic>{
        'host': host,
        'port': int.tryParse(_adbPairPortController.text.trim()) ?? 4444,
        'code': _adbPairCodeController.text.replaceAll(RegExp(r'\s'), ''),
      },
      okLog: 'Đã gửi lệnh adb pair',
    );
  }

  Widget _buildAdbWifiTab() {
    final adbPath = _adbStatus['path']?.toString() ?? '';
    final version = _adbStatus['version']?.toString() ?? '';
    final devices = _adbDevices;
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.android, size: 26, color: Colors.greenAccent),
              const SizedBox(width: 10),
              const Text(
                'ADB WiFi',
                style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
              ),
              const Spacer(),
              if (_adbBusy)
                const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
              IconButton(
                icon: const Icon(Icons.refresh),
                tooltip: 'Làm mới',
                onPressed: _adbRefresh,
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            adbPath.isEmpty
                ? 'Chưa tìm thấy adb.exe (cần Android SDK / platform-tools).'
                : 'adb: $adbPath${version.isEmpty ? '' : '  •  $version'}',
            style: TextStyle(
              fontSize: 12,
              color: adbPath.isEmpty ? Colors.orangeAccent : Colors.grey,
            ),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            children: [
              OutlinedButton.icon(
                icon: const Icon(Icons.play_arrow, size: 16),
                label: const Text('ADB server: Start'),
                onPressed: _adbBusy
                    ? null
                    : () => _adbAction(
                          '/api/adb/server',
                          <String, dynamic>{'action': 'start'},
                          okLog: 'Đã khởi động adb server',
                        ),
              ),
              OutlinedButton.icon(
                icon: const Icon(Icons.stop, size: 16),
                label: const Text('Stop server'),
                onPressed: _adbBusy
                    ? null
                    : () => _adbAction(
                          '/api/adb/server',
                          <String, dynamic>{'action': 'stop'},
                          okLog: 'Đã dừng adb server',
                        ),
              ),
              OutlinedButton.icon(
                icon: const Icon(Icons.usb, size: 16),
                label: const Text('USB → tcpip 5555'),
                onPressed: _adbBusy
                    ? null
                    : () => _adbAction(
                          '/api/adb/tcpip',
                          <String, dynamic>{'port': 5555},
                          okLog: 'Đã chuyển thiết bị USB sang tcpip 5555',
                        ),
              ),
              ...devices.map((d) {
                final serial = d['serial']?.toString() ?? '';
                final model = d['model']?.toString() ?? '';
                final state = d['state']?.toString() ?? '';
                return FilterChip(
                  avatar: const Icon(Icons.smartphone, size: 14),
                  label: Text(
                    serial.length > 26 ? '${serial.substring(0, 26)}…' : serial,
                    style: const TextStyle(fontSize: 11),
                  ),
                  tooltip: '$model • $state',
                  selected: serial == _adbSelectedSerial,
                  onSelected: (_) {
                    setState(() => _adbSelectedSerial = serial);
                  },
                );
              }),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Kết nối WiFi',
                          style: TextStyle(fontWeight: FontWeight.bold),
                        ),
                        const SizedBox(height: 8),
                        Row(
                          children: [
                            Expanded(
                              child: TextField(
                                controller: _adbHostController,
                                decoration: const InputDecoration(
                                  labelText: 'IP điện thoại',
                                  isDense: true,
                                  border: OutlineInputBorder(),
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            SizedBox(
                              width: 90,
                              child: TextField(
                                controller: _adbPortController,
                                keyboardType: TextInputType.number,
                                decoration: const InputDecoration(
                                  labelText: 'Port',
                                  isDense: true,
                                  border: OutlineInputBorder(),
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            FilledButton(
                              onPressed: _adbBusy ? null : _adbConnect,
                              child: const Text('Connect'),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Ghép đôi (Android 11+)',
                          style: TextStyle(fontWeight: FontWeight.bold),
                        ),
                        const SizedBox(height: 4),
                        const Text(
                          'Điện thoại: Wireless debugging → Pair devices using Wi‑Fi. '
                          'Nhập đúng IP:port đang hiện + mã 6 số (port thay đổi mỗi lần).',
                          style: TextStyle(fontSize: 10, color: Colors.grey),
                        ),
                        const SizedBox(height: 8),
                        Row(
                          children: [
                            Expanded(
                              child: TextField(
                                controller: _adbPairHostController,
                                decoration: const InputDecoration(
                                  labelText: 'IP hoặc IP:port ghép đôi',
                                  isDense: true,
                                  border: OutlineInputBorder(),
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            SizedBox(
                              width: 100,
                              child: TextField(
                                controller: _adbPairCodeController,
                                decoration: const InputDecoration(
                                  labelText: 'Mã 6 số',
                                  isDense: true,
                                  border: OutlineInputBorder(),
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            FilledButton(
                              onPressed: _adbBusy ? null : _adbPair,
                              child: const Text('Pair'),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            _adbSelectedSerial.isEmpty
                ? 'Công cụ ADB — chọn thiết bị ở hàng trên'
                : 'Công cụ ADB • $_adbSelectedSerial',
            style: const TextStyle(fontSize: 14, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 6),
          Expanded(
            child: AdbToolPanels(
              serial: _adbSelectedSerial,
              saveDir: _httpSaveDirController.text.trim(),
              api: (path, body) => _api(path, method: 'POST', body: body),
              pickFile: (extensions) async {
                final picked =
                    await FilePicker.pickFiles(allowedExtensions: extensions);
                if (picked.isEmpty) return null;
                return picked.first.path;
              },
              log: _addLog,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildMessagesTab() {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(24, 20, 24, 8),
          child: Row(
            children: [
              const Text(
                'Tin nhắn',
                style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold),
              ),
              const Spacer(),
              Text(
                'A = điện thoại • B = PC   •   ${_messages.length} tin nhắn',
                style: const TextStyle(color: Colors.grey, fontSize: 12),
              ),
              const SizedBox(width: 8),
              IconButton(
                icon: Icon(
                  _showClipboardPanel ? Icons.content_paste_go : Icons.content_paste,
                ),
                tooltip: 'Clipboard đồng bộ',
                onPressed: () => setState(
                  () => _showClipboardPanel = !_showClipboardPanel,
                ),
              ),
            ],
          ),
        ),
        if (_showClipboardPanel) ...[
          Container(
            height: 230,
            decoration: BoxDecoration(
              border: Border(
                bottom: BorderSide(color: Colors.white12),
              ),
            ),
            child: SingleChildScrollView(
              child: _buildClipboardTab(),
            ),
          ),
        ],
        Expanded(
          child: LayoutBuilder(
            builder: (context, constraints) {
              final maxBubble = (constraints.maxWidth * 0.7).clamp(220.0, 620.0);
              return ListView.builder(
                controller: _chatScrollController,
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 10),
                itemCount: _messages.length,
                itemBuilder: (context, index) {
                  final message = _messages[index];
                  final sender = message['sender']?.toString() ?? '?';
                  final isB = sender == 'desktop' || sender == 'B';
                  final text = message['text']?.toString() ?? '';
                  final hasAttachment =
                      (message['attachmentUrl']?.toString() ?? '').isNotEmpty;
                  final replyText = message['replyText']?.toString() ?? '';
                  final replySender = message['replySender']?.toString() ?? '';
                  final likes = (message['likes'] as List?)
                          ?.map((e) => e.toString())
                          .toList() ??
                      <String>[];
                  final liked = likes.contains('B');

                  return Padding(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    child: Row(
                      mainAxisAlignment: isB
                          ? MainAxisAlignment.end
                          : MainAxisAlignment.start,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (!isB)
                          CircleAvatar(
                            radius: 14,
                            backgroundColor: Colors.grey.shade700,
                            child: const Text(
                              'A',
                              style: TextStyle(fontSize: 11, color: Colors.white),
                            ),
                          ),
                        const SizedBox(width: 6),
                        ConstrainedBox(
                          constraints: BoxConstraints(maxWidth: maxBubble),
                          child: Column(
                            crossAxisAlignment: isB
                                ? CrossAxisAlignment.end
                                : CrossAxisAlignment.start,
                            children: [
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                  vertical: 10,
                                ),
                                decoration: BoxDecoration(
                                  color: isB
                                      ? const Color(0xFF0B84F3)
                                      : const Color(0xFF2A2A3D),
                                  borderRadius: BorderRadius.only(
                                    topLeft: const Radius.circular(16),
                                    topRight: const Radius.circular(16),
                                    bottomLeft:
                                        Radius.circular(isB ? 16 : 4),
                                    bottomRight:
                                        Radius.circular(isB ? 4 : 16),
                                  ),
                                ),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    if (replyText.isNotEmpty)
                                      Container(
                                        margin: const EdgeInsets.only(bottom: 6),
                                        padding: const EdgeInsets.all(6),
                                        decoration: BoxDecoration(
                                          color: Colors.black26,
                                          borderRadius: BorderRadius.circular(6),
                                        ),
                                        child: Text(
                                          '$replySender: $replyText',
                                          maxLines: 2,
                                          overflow: TextOverflow.ellipsis,
                                          style: const TextStyle(
                                            fontSize: 11,
                                            color: Colors.white70,
                                          ),
                                        ),
                                      ),
                                    if (text.isNotEmpty)
                                      Text(
                                        text,
                                        style: const TextStyle(
                                          color: Colors.white,
                                        ),
                                      ),
                                    if (hasAttachment) ...[
                                      if (text.isNotEmpty)
                                        const SizedBox(height: 8),
                                      _buildAttachmentPreview(message),
                                    ],
                                    const SizedBox(height: 6),
                                    Row(
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        InkWell(
                                          onTap: () => _toggleLike(message),
                                          child: Row(
                                            children: [
                                              Icon(
                                                liked
                                                    ? Icons.favorite
                                                    : Icons.favorite_border,
                                                size: 14,
                                                color: liked
                                                    ? Colors.pinkAccent
                                                    : Colors.white70,
                                              ),
                                              if (likes.isNotEmpty) ...[
                                                const SizedBox(width: 3),
                                                Text(
                                                  '${likes.length}',
                                                  style: const TextStyle(
                                                    fontSize: 10,
                                                    color: Colors.white70,
                                                  ),
                                                ),
                                              ],
                                            ],
                                          ),
                                        ),
                                        const SizedBox(width: 14),
                                        InkWell(
                                          onTap: () => _setReply(message),
                                          child: const Row(
                                            children: [
                                              Icon(Icons.reply,
                                                  size: 14,
                                                  color: Colors.white70),
                                              SizedBox(width: 3),
                                              Text(
                                                'Trả lời',
                                                style: TextStyle(
                                                  fontSize: 10,
                                                  color: Colors.white70,
                                                ),
                                              ),
                                            ],
                                          ),
                                        ),
                                      ],
                                    ),
                                  ],
                                ),
                              ),
                              Padding(
                                padding:
                                    const EdgeInsets.symmetric(horizontal: 6),
                                child: Text(
                                  '$sender • ${message['time']}',
                                  style: const TextStyle(
                                    fontSize: 10,
                                    color: Colors.grey,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 6),
                        if (isB)
                          CircleAvatar(
                            radius: 14,
                            backgroundColor: Colors.blue.shade700,
                            child: const Text(
                              'B',
                              style:
                                  TextStyle(fontSize: 11, color: Colors.white),
                            ),
                          ),
                      ],
                    ),
                  );
                },
              );
            },
          ),
        ),
        if (_replyToId.isNotEmpty)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
            color: Colors.blue.withValues(alpha: 0.15),
            child: Row(
              children: [
                const Icon(Icons.reply, size: 16, color: Colors.blueAccent),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Đang trả lời: $_replyToText',
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 12, color: Colors.blueAccent),
                  ),
                ),
                IconButton(
                  icon: const Icon(Icons.close, size: 16),
                  onPressed: () => setState(() {
                    _replyToId = '';
                    _replyToText = '';
                  }),
                ),
              ],
            ),
          ),
        Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: Theme.of(context).cardColor,
            border: Border(top: BorderSide(color: Colors.white12)),
          ),
          child: Row(
            children: [
              IconButton(
                icon: _sendingAttachment
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.attach_file),
                tooltip: 'Đính kèm file',
                onPressed: _sendingAttachment ? null : _sendAttachment,
              ),
              Expanded(
                child: TextField(
                  controller: _messageController,
                  decoration: const InputDecoration(
                    border: OutlineInputBorder(),
                    hintText: 'Tin nhắn...',
                  ),
                  onSubmitted: (_) => _sendMessage(),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton(
                onPressed: _sendMessage,
                child: const Icon(Icons.send),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

