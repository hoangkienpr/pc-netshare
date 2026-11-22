import 'dart:io';

/// Khi chạy với console bị ẩn (FreeConsole), mọi write vào stdout/stderr
/// sẽ bắn lỗi async "handle is invalid" và giết tiến trình. Vì vậy log chỉ
/// được ghi khi console thật sự tồn tại (PC_NETSHARE_SHOW_CONSOLE=1).
bool _consoleAvailable =
    Platform.environment['PC_NETSHARE_SHOW_CONSOLE'] == '1';

void setConsoleAvailable(bool value) => _consoleAvailable = value;

void logPrint(String text) {
  if (!_consoleAvailable) return;
  try {
    stdout.writeln(text);
  } catch (_) {}
}
