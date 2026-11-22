import 'logger.dart';
import 'dart:io';

/// SMB Server thật trên Windows: dùng lệnh `net share` để chia sẻ thư mục.
/// Windows đã có sẵn dịch vụ SMB trên cổng 445; lớp này tạo/xóa share.
class SmbServerManager {
  static const String shareName = 'PCNetShare';
  static const int port = 445;

  final String rootPath;

  SmbServerManager(this.rootPath);

  bool get isRunning {
    try {
      final result = Process.runSync('net', <String>['share']);
      final output = (result.stdout as String?) ?? '';
      return output.split(RegExp(r'\r?\n')).any(
            (line) =>
                line.trim().split(RegExp(r'\s+')).first == shareName,
          );
    } catch (_) {
      return false;
    }
  }

  String unc(String host) => '\\\\$host\\$shareName';

  Future<void> start() async {
    final dir = Directory(rootPath);
    if (!dir.existsSync()) {
      throw Exception('Thư mục chia sẻ không tồn tại: $rootPath');
    }
    if (isRunning) return;

    final result = await Process.run('net', <String>[
      'share',
      '$shareName=$rootPath',
      '/grant:everyone,FULL',
    ]);
    final output = '${result.stdout ?? ''} ${result.stderr ?? ''}'.trim();
    if (!isRunning) {
      final detail = output.isEmpty ? 'Không tạo được SMB share' : output;
      throw Exception(
        '$detail — hãy chạy lại pc_netshare.exe bằng "Run as administrator" '
        '(hoặc dùng nút trong Cài đặt SMB Server).',
      );
    }
    logPrint('[SMB] Đang chia sẻ $rootPath qua \\\\$shareName');
  }

  Future<void> stop() async {
    if (!isRunning) return;
    final result = await Process.run('net', <String>[
      'share',
      shareName,
      '/delete',
      '/yes',
    ]);
    if (isRunning) {
      final output = '${result.stdout ?? ''} ${result.stderr ?? ''}'.trim();
      throw Exception(output.isEmpty ? 'Không xóa được SMB share' : output);
    }
    logPrint('[SMB] Đã xóa share $shareName.');
  }
}
