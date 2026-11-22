import 'dart:convert';
import 'dart:io';

/// Dùng adb thật từ Android SDK / platform-tools, không giả lập dữ liệu.
class AdbService {
  String? _exe;

  String? get executable {
    if (_exe != null) return _exe;
    final candidates = <String>[
      r'C:\platform-tools\adb.exe',
      '${Platform.environment['ANDROID_HOME']}\\platform-tools\\adb.exe',
      '${Platform.environment['ANDROID_SDK_ROOT']}\\platform-tools\\adb.exe',
      '${Platform.environment['LOCALAPPDATA']}\\Android\\Sdk\\platform-tools\\adb.exe',
      '${Platform.environment['ProgramFiles']}\\Android\\android-sdk\\platform-tools\\adb.exe',
    ];
    for (final path in candidates) {
      if (path.isNotEmpty && File(path).existsSync()) {
        _exe = path;
        return path;
      }
    }
    return null;
  }

  Future<Map<String, dynamic>> _run(
    List<String> args, {
    Duration timeout = const Duration(seconds: 20),
  }) async {
    final exe = executable;
    if (exe == null) {
      return <String, dynamic>{'success': false, 'error': 'Không tìm thấy adb.exe'};
    }
    try {
      final result = await Process.run(
        exe,
        args,
        runInShell: false,
      ).timeout(timeout);
      final out = (result.stdout as String?)?.trim() ?? '';
      final err = (result.stderr as String?)?.trim() ?? '';
      return <String, dynamic>{
        'success': result.exitCode == 0,
        'stdout': out,
        'stderr': err,
        'exitCode': result.exitCode,
      };
    } catch (e) {
      return <String, dynamic>{'success': false, 'error': e.toString()};
    }
  }

  List<Map<String, dynamic>> _parseDevices(String stdout) {
    final result = <Map<String, dynamic>>[];
    for (final line in stdout.split(RegExp(r'\r?\n')).skip(1)) {
      final parts = line.trim().split(RegExp(r'\s+'));
      if (parts.length < 2) continue;
      if (parts[0].isEmpty || parts[0] == 'daemon') continue;
      final serial = parts[0];
      final state = parts[1];
      final model = parts
          .where((p) => p.startsWith('model:'))
          .map((p) => p.substring(6))
          .join(', ');
      result.add(<String, dynamic>{
        'serial': serial,
        'state': state,
        'model': model,
        'wireless': serial.contains(':'),
      });
    }
    return result;
  }

  Future<Map<String, dynamic>> status() async {
    final exe = executable;
    if (exe == null) {
      return <String, dynamic>{'success': false, 'error': 'Không tìm thấy adb.exe'};
    }
    final version = await _run(<String>['version']);
    final devices = await _run(<String>['devices', '-l']);
    return <String, dynamic>{
      'success': true,
      'path': exe,
      'version': (version['stdout'] as String? ?? '')
          .split(RegExp(r'\r?\n'))
          .first,
      'devices': _parseDevices(devices['stdout'] as String? ?? ''),
    };
  }

  /// Cho phép nhập "IP:port" ngay trong ô host; port trong ô phụ chỉ là mặc định.
  String _target(String host, int port) {
    final value = host.trim();
    final colon = value.lastIndexOf(':');
    if (colon > 0) {
      final embedded = int.tryParse(value.substring(colon + 1));
      if (embedded != null) return '${value.substring(0, colon)}:$embedded';
    }
    return '$value:$port';
  }

  Future<Map<String, dynamic>> connect(String host, int port) async {
    if (host.trim().isEmpty) {
      return <String, dynamic>{'success': false, 'error': 'Thiếu địa chỉ IP'};
    }
    final result = await _run(<String>['connect', _target(host, port)]);
    final out = '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}';
    final ok = out.toLowerCase().contains('connected to') &&
        !out.toLowerCase().contains('unable to connect');
    return <String, dynamic>{
      'success': ok,
      'message': out.trim(),
      'error': ok ? null : out.trim(),
    };
  }

  Future<Map<String, dynamic>> pair(String host, int port, String code) async {
    if (host.trim().isEmpty) {
      return <String, dynamic>{'success': false, 'error': 'Thiếu địa chỉ IP ghép đôi'};
    }
    final cleanCode = code.trim().replaceAll(RegExp(r'\s+'), '');
    if (cleanCode.isEmpty) {
      return <String, dynamic>{'success': false, 'error': 'Thiếu mã ghép đôi'};
    }
    final result = await _run(<String>[
      'pair',
      _target(host, port),
      cleanCode,
    ]);
    final out = '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}';
    final lower = out.toLowerCase();
    final ok = lower.contains('successfully paired') ||
        lower.contains('paired to') ||
        lower.contains('pairing successful');
    return <String, dynamic>{
      'success': ok,
      'message': out.trim(),
      'error': ok ? null : out.trim(),
    };
  }

  Future<Map<String, dynamic>> disconnect(String target) async {
    final result = await _run(<String>['disconnect', target]);
    return <String, dynamic>{
      'success': result['success'] == true,
      'message': '${result['stdout'] ?? ''}'.trim(),
    };
  }

  Future<Map<String, dynamic>> install(String serial, String localPath) async {
    final file = File(localPath);
    if (!file.existsSync()) {
      return <String, dynamic>{'success': false, 'error': 'File APK không tồn tại'};
    }
    final result = await _run(
      <String>['-s', serial, 'install', '-r', file.path],
      timeout: const Duration(minutes: 3),
    );
    final out = '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}';
    return <String, dynamic>{
      'success': result['success'] == true && !out.contains('Failure'),
      'message': out.trim(),
      'error': out.trim(),
    };
  }

  Future<Map<String, dynamic>> reboot(String serial, String mode) async {
    final args = <String>['-s', serial, 'reboot'];
    if (mode.isNotEmpty && mode != 'normal') args.add(mode);
    final result = await _run(args);
    return <String, dynamic>{
      'success': result['success'] == true,
      'message': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  /// Chạy lệnh shell tùy ý trên thiết bị (dùng cho nhiều tác vụ ADB).
  Future<Map<String, dynamic>> shell(String serial, String command) async {
    if (command.trim().isEmpty) {
      return <String, dynamic>{'success': false, 'error': 'Lệnh trống'};
    }
    final result = await _run(
      <String>['-s', serial, 'shell', command.trim()],
      timeout: const Duration(seconds: 30),
    );
    final out = '${result['stdout'] ?? ''}';
    final err = '${result['stderr'] ?? ''}';
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': out.trim().isEmpty ? err.trim() : out.trim(),
      'error': err.trim(),
    };
  }

  /// Điều khiển adb server: start-server / kill-server.
  Future<Map<String, dynamic>> server(String action) async {
    final cmd = action == 'stop' ? 'kill-server' : 'start-server';
    final result = await _run(<String>[cmd]);
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  /// Chuyển thiết bị đang nối USB sang chế độ TCP/IP (để connect WiFi).
  Future<Map<String, dynamic>> tcpip(int port) async {
    final result = await _run(<String>['tcpip', '$port']);
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  Future<Map<String, dynamic>> push(
    String serial,
    String localPath,
    String remotePath,
  ) async {
    final file = File(localPath);
    if (!file.existsSync()) {
      return <String, dynamic>{'success': false, 'error': 'File local không tồn tại'};
    }
    final result = await _run(
      <String>['-s', serial, 'push', file.path, remotePath],
      timeout: const Duration(minutes: 3),
    );
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  Future<Map<String, dynamic>> pull(
    String serial,
    String remotePath,
    String localDir,
  ) async {
    final dir = Directory(localDir);
    if (!dir.existsSync()) dir.createSync(recursive: true);
    final result = await _run(
      <String>['-s', serial, 'pull', remotePath, dir.path],
      timeout: const Duration(minutes: 3),
    );
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  Future<Map<String, dynamic>> logcat(String serial, int lines) async {
    final count = lines.clamp(20, 2000);
    final result = await _run(
      <String>['-s', serial, 'shell', 'logcat', '-d', '-t', '$count'],
      timeout: const Duration(seconds: 30),
    );
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  /// Ghi màn hình trên thiết bị rồi kéo file về PC.
  Future<Map<String, dynamic>> screenrecord(
    String serial,
    int seconds,
    String localDir,
  ) async {
    final limit = seconds.clamp(1, 180);
    final remote = '/sdcard/pcnetshare_record_${DateTime.now().millisecondsSinceEpoch}.mp4';
    final record = await _run(
      <String>[
        '-s', serial, 'shell', 'screenrecord', '--time-limit', '$limit', remote,
      ],
      timeout: Duration(seconds: limit + 20),
    );
    if (record['success'] != true) {
      return <String, dynamic>{
        'success': false,
        'error': '${record['stdout'] ?? ''} ${record['stderr'] ?? ''}'.trim(),
      };
    }
    final dir = Directory(localDir);
    if (!dir.existsSync()) dir.createSync(recursive: true);
    final local = '${dir.path}${Platform.pathSeparator}'
        'pcnetshare_record_${DateTime.now().millisecondsSinceEpoch}.mp4';
    final pullResult = await _run(
      <String>['-s', serial, 'pull', remote, local],
      timeout: const Duration(minutes: 3),
    );
    await _run(<String>['-s', serial, 'shell', 'rm', remote]);
    return <String, dynamic>{
      'success': pullResult['success'] == true,
      'path': local,
      'output': '${pullResult['stdout'] ?? ''} ${pullResult['stderr'] ?? ''}'.trim(),
    };
  }

  Future<Map<String, dynamic>> packages(String serial) async {
    final result = await _run(<String>['-s', serial, 'shell', 'pm', 'list', 'packages', '-3']);
    final lines = (result['stdout'] as String? ?? '')
        .split(RegExp(r'\r?\n'))
        .where((l) => l.startsWith('package:'))
        .map((l) => l.substring(8).trim())
        .where((l) => l.isNotEmpty)
        .toList();
    return <String, dynamic>{
      'success': result['success'] == true,
      'packages': lines,
      'error': result['error'] ?? result['stderr'],
    };
  }

  Future<Map<String, dynamic>> forward(
    String serial,
    String local,
    String remote,
  ) async {
    final result = await _run(<String>[
      '-s', serial, 'forward', local.trim(), remote.trim(),
    ]);
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  Future<Map<String, dynamic>> reverse(
    String serial,
    String remote,
    String local,
  ) async {
    final result = await _run(<String>[
      '-s', serial, 'reverse', remote.trim(), local.trim(),
    ]);
    return <String, dynamic>{
      'success': result['success'] == true,
      'output': '${result['stdout'] ?? ''} ${result['stderr'] ?? ''}'.trim(),
    };
  }

  /// Chạy nội dung file .sh trên PC như một lệnh shell gửi tới thiết bị.
  Future<Map<String, dynamic>> script(String serial, String localPath) async {
    final file = File(localPath);
    if (!file.existsSync()) {
      return <String, dynamic>{'success': false, 'error': 'File script không tồn tại'};
    }
    final command = await file.readAsString();
    return shell(serial, command);
  }

  /// Mở scrcpy nếu có; trả lỗi rõ ràng nếu chưa cài.
  Future<Map<String, dynamic>> scrcpy(String serial, bool audio) async {
    final candidates = <String>[
      '${Platform.environment['LOCALAPPDATA']}\\Programs\\scrcpy\\scrcpy.exe',
      r'C:\scrcpy\scrcpy.exe',
      r'C:\platform-tools\scrcpy.exe',
    ];
    String? exe;
    for (final path in candidates) {
      if (path.isNotEmpty && File(path).existsSync()) {
        exe = path;
        break;
      }
    }
    if (exe == null) {
      return <String, dynamic>{
        'success': false,
        'error': 'Không tìm thấy scrcpy.exe. Tải từ github.com/Genymobile/scrcpy '
            'và giải nén vào C:\\scrcpy (hoặc dùng chế độ Screen record).',
      };
    }
    try {
      final args = <String>['-s', serial];
      if (!audio) args.add('--no-audio');
      await Process.start(exe, args, runInShell: false);
      return <String, dynamic>{
        'success': true,
        'output': 'Đã khởi động scrcpy: $exe',
      };
    } catch (e) {
      return <String, dynamic>{'success': false, 'error': e.toString()};
    }
  }

  /// screencap trả bytes nhị phân -> dùng Process.start, không Process.run.
  Future<Map<String, dynamic>> screenshot(String serial) async {
    final exe = executable;
    if (exe == null) {
      return <String, dynamic>{'success': false, 'error': 'Không tìm thấy adb.exe'};
    }
    try {
      final process = await Process.start(
        exe,
        <String>['-s', serial, 'exec-out', 'screencap', '-p'],
        runInShell: false,
      );
      final bytes = await process.stdout.toList();
      final stderrBytes = await process.stderr.toList();
      final code = await process.exitCode.timeout(const Duration(seconds: 20));
      if (code != 0 || bytes.isEmpty) {
        return <String, dynamic>{
          'success': false,
          'error': utf8
              .decode(stderrBytes.expand((chunk) => chunk).toList(), allowMalformed: true)
              .trim(),
        };
      }
      final flat = bytes.expand((chunk) => chunk).toList();
      return <String, dynamic>{
        'success': true,
        'image': 'data:image/png;base64,${base64.encode(flat)}',
        'bytes': flat.length,
      };
    } catch (e) {
      return <String, dynamic>{'success': false, 'error': e.toString()};
    }
  }
}
