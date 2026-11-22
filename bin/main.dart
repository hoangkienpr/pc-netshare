import 'dart:async';
import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:pc_netshare/server/app_state.dart';
import 'package:pc_netshare/server/http_server.dart';
import 'package:pc_netshare/server/logger.dart';

Future<String> detectLocalIp() async {
  String? wireless;
  String? fallback;
  try {
    for (final interface in await NetworkInterface.list()) {
      final name = interface.name.toLowerCase();
      final isWireless = name.contains('wi-fi') ||
          name.contains('wifi') ||
          name.contains('wireless') ||
          name.contains('wlan');
      for (final addr in interface.addresses) {
        if (addr.type != InternetAddressType.IPv4 ||
            addr.isLoopback ||
            addr.address.startsWith('169.254')) {
          continue;
        }
        if (isWireless && wireless == null) wireless = addr.address;
        fallback ??= addr.address;
      }
    }
  } catch (_) {}
  // Ưu tiên WiFi vì điện thoại thường nối WiFi; nếu không có thì lấy IP đầu tiên.
  return wireless ?? fallback ?? '127.0.0.1';
}

Future<void> allowThroughFirewall(List<int> ports) async {
  if (!Platform.isWindows) return;
  for (final port in ports) {
    try {
      await Process.run(
        'netsh',
        <String>[
          'advfirewall', 'firewall', 'add', 'rule',
          'name=PC NetShare ($port)', 'dir=in', 'action=allow',
          'protocol=TCP', 'localport=$port',
        ],
      );
    } catch (_) {}
  }
}

/// Ẩn cửa sổ console của chính pc_netshare.exe khi chạy từ Explorer.
/// Đặt PC_NETSHARE_SHOW_CONSOLE=1 để hiện lại (xem log khi debug).
void hideConsoleWindow() {
  if (!Platform.isWindows) return;
  if (Platform.environment['PC_NETSHARE_SHOW_CONSOLE'] == '1') return;
  try {
    // FreeConsole tách tiến trình khỏi console. Khi chạy từ Explorer cửa sổ
    // console biến mất hẳn; khi chạy từ terminal thì không ảnh hưởng terminal cha.
    final kernel32 = DynamicLibrary.open('kernel32.dll');
    kernel32
        .lookupFunction<Int32 Function(), int Function()>('FreeConsole')();
  } catch (_) {}
}

/// Hiện hộp thoại lỗi khi không có console (chạy từ Explorer).
void showErrorBox(String message) {
  if (!Platform.isWindows) return;
  final clean = message
      .replaceAll("'", "''")
      .replaceAll('\r', ' ')
      .replaceAll('\n', ' ');
  try {
    Process.run('powershell', <String>[
      '-NoProfile',
      '-NonInteractive',
      '-WindowStyle', 'Hidden',
      '-Command',
      "Add-Type -AssemblyName System.Windows.Forms; "
          "[System.Windows.Forms.MessageBox]::Show('$clean','PC NetShare')",
    ]);
  } catch (_) {}
}

void main(List<String> args) {
  runZonedGuarded(
    () => startApp(args),
    (error, stack) {
      try {
        File('${Directory.systemTemp.path}\\pcnetshare_fatal.txt')
            .writeAsStringSync('$error\n$stack');
      } catch (_) {}
      showErrorBox('Lỗi khởi động: $error');
    },
  );
}

Future<void> openDashboardWindow() async {
  if (!Platform.isWindows) return;
  if (Platform.environment['PC_NETSHARE_NO_BROWSER'] == '1') return;
  Process.run('powershell', <String>[
    '-ExecutionPolicy', 'Bypass',
    '-WindowStyle', 'Hidden',
    '-File', 'app_window.ps1',
  ]);
}

/// Nếu instance cũ của chính app đã chạy, cổng 8080 sẽ báo errno 10048.
/// Thay vì hiện hộp thoại lỗi, chỉ mở lại dashboard rồi thoát nhẹ nhàng.
Future<bool> backendAlreadyRunning(int port) async {
  final client = HttpClient();
  try {
    final request = await client
        .getUrl(Uri.parse('http://localhost:$port/api/status'))
        .timeout(const Duration(seconds: 1));
    final response = await request.close().timeout(const Duration(seconds: 1));
    final text = await response
        .transform(utf8.decoder)
        .join()
        .timeout(const Duration(seconds: 1));
    return text.contains('"httpRunning"') && text.contains('"ip"');
  } catch (_) {
    return false;
  } finally {
    client.close();
  }
}

Future<void> startApp(List<String> args) async {
  hideConsoleWindow();
  logPrint('========================================================');
  logPrint('       PC NetShare - Real Production Suite v1.0          ');
  logPrint('========================================================');

  final localIp = await detectLocalIp();
  final port = int.tryParse(Platform.environment['PC_NETSHARE_PORT'] ?? '') ?? 8080;

  if (await backendAlreadyRunning(port)) {
    await openDashboardWindow();
    return;
  }

  final state = AppState(localIp: localIp, boundHttpPort: port);
  await state.init();

  final ports = <int>{
    port,
    state.portOf('ftp'),
    445, // SMB Server (thay cho PC Link cũ)
  }..removeWhere((p) => p <= 0);

  await allowThroughFirewall(ports.toList());

  // FTP passive mode: mở một rule cho cả dải cổng dữ liệu 2122-2140.
  if (Platform.isWindows) {
    try {
      await Process.run(
        'netsh',
        <String>[
          'advfirewall', 'firewall', 'add', 'rule',
          'name=PC NetShare FTP Passive', 'dir=in', 'action=allow',
          'protocol=TCP', 'localport=2122-2140',
        ],
      );
    } catch (_) {}
  }

  try {
    await HttpServerManager.startServer(state, port);

    await openDashboardWindow();

    logPrint('\nỨng dụng đang hoạt động. Nhấn Ctrl+C để thoát.\n');
  } catch (e) {
    logPrint('Lỗi khởi động server: $e');
    showErrorBox('Không khởi động được backend '
        '(cổng 8080 có thể đang bị app khác dùng): $e');
  }
}
