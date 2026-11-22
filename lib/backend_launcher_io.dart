import 'dart:io';

import 'package:http/http.dart' as http;

Process? _backendProcess;

/// Thoát app desktop thì tắt luôn backend đi kèm.
void stopBackend() {
  try {
    _backendProcess?.kill();
  } catch (_) {}
  _backendProcess = null;
}

Future<bool> _backendReady() async {
  try {
    final response = await http
        .get(Uri.parse('http://localhost:8080/api/status'))
        .timeout(const Duration(seconds: 1));
    return response.statusCode == 200 &&
        response.body.contains('"httpRunning"');
  } catch (_) {
    return false;
  }
}

/// App desktop: tự khởi động backend pc_netshare.exe nếu nó chưa chạy.
/// Ẩn cửa sổ console và không mở dashboard Edge (desktop đã là UI thật).
Future<void> ensureBackendRunning() async {
  if (await _backendReady()) return;

  final appDir = File(Platform.resolvedExecutable).parent;
  final backend = File('${appDir.path}\\pc_netshare_backend.exe');
  if (!backend.existsSync()) return;

  try {
    _backendProcess = await Process.start(
      backend.path,
      <String>[],
      workingDirectory: appDir.path,
      environment: <String, String>{'PC_NETSHARE_NO_BROWSER': '1'},
    );
  } catch (_) {
    return;
  }

  for (var i = 0; i < 30; i++) {
    await Future<void>.delayed(const Duration(milliseconds: 500));
    if (await _backendReady()) return;
  }
}
