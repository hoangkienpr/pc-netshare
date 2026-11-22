// Kiểm tra nhanh FTP idle timeout và dọn client:
//   dart run tool/ftp_idle_test.dart
import 'dart:io';

import 'package:pc_netshare/server/ftp_server.dart';

void main() async {
  final server = FtpServer(
    port: 2122,
    root: Directory.systemTemp.path,
    localIp: '127.0.0.1',
    idleTimeout: const Duration(seconds: 2),
  );
  await server.start();

  final socket = await Socket.connect('127.0.0.1', 2122);
  final buffer = StringBuffer();
  socket.listen(buffer.write, onDone: () {});
  await Future<void>.delayed(const Duration(milliseconds: 300));
  stdout.writeln('welcome: ${buffer.toString().trim()}');
  stdout.writeln('clients while connected: ${server.clientCount}');

  await Future<void>.delayed(const Duration(seconds: 3));
  stdout.writeln('after idle: ${buffer.toString().trim()}');
  stdout.writeln('clients after idle: ${server.clientCount}');

  socket.destroy();
  await server.stop();
  stdout.writeln('running after stop: ${server.isRunning}');
}
