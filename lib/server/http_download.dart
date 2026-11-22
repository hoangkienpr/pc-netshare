import 'dart:io';

import 'package:http/http.dart' as http;

/// Một tác vụ tải file từ server HTTP từ xa.
class HttpDownloadTask {
  final String id;
  final String url;
  final String saveDir;
  final String name;
  final Map<String, String> headers;

  String status = 'queued'; // queued | downloading | paused | completed | failed | cancelled
  int downloaded = 0;
  int total = 0;
  int speed = 0; // bytes/s
  bool paused = false;
  int resumeFrom = 0;
  String? partPath;
  String? path;
  String? error;
  http.Client? client;

  DateTime? _tick;
  int _tickBytes = 0;

  HttpDownloadTask({
    required this.id,
    required this.url,
    required this.saveDir,
    required this.name,
    this.headers = const <String, String>{},
  });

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
      speed = delta > 0 ? (delta * 1000 ~/ elapsed) : 0;
      _tick = now;
      _tickBytes = value;
    }
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'id': id,
        'url': url,
        'name': name,
        'status': status,
        'downloaded': downloaded,
        'total': total,
        'speed': speed,
        'paused': paused,
        'etaSeconds': speed > 0 && total > downloaded
            ? ((total - downloaded) / speed).round()
            : 0,
        'path': path,
        'error': error,
      };
}

/// Quản lý nhiều lượt tải song song, có tiến độ, tạm dừng/tải tiếp và hủy.
class HttpDownloadManager {
  static const int maxConcurrent = 6;

  final Map<String, HttpDownloadTask> _tasks = <String, HttpDownloadTask>{};
  final List<String> _queue = <String>[];
  int _running = 0;

  List<Map<String, dynamic>> get tasks =>
      _tasks.values.map((t) => t.toJson()).toList();

  String start({
    required String url,
    required String saveDir,
    Map<String, String> headers = const <String, String>{},
  }) {
    final id = DateTime.now().microsecondsSinceEpoch.toString();
    var name = Uri.parse(url).pathSegments.where((s) => s.isNotEmpty).last;
    name = name.replaceAll(RegExp(r'[<>:"/\\|?*]'), '_');
    if (name.isEmpty) name = 'downloaded_file';

    if (_tasks.length > 100) {
      final old = _tasks.entries
          .where((e) => const <String>['completed', 'failed', 'cancelled']
              .contains(e.value.status))
          .take(40)
          .map((e) => e.key)
          .toList();
      for (final key in old) {
        _tasks.remove(key);
      }
    }

    final task = HttpDownloadTask(
      id: id,
      url: url,
      saveDir: saveDir,
      name: name,
      headers: headers,
    );
    _tasks[id] = task;
    _queue.add(id);
    _pump();
    return id;
  }

  bool pause(String id) {
    final task = _tasks[id];
    if (task == null || task.status != 'downloading') return false;
    task.paused = true;
    task.status = 'paused';
    task.speed = 0;
    task.resumeFrom = task.downloaded;
    try {
      task.client?.close();
    } catch (_) {}
    return true;
  }

  bool resume(String id) {
    final task = _tasks[id];
    if (task == null || task.status != 'paused') return false;
    task.paused = false;
    task.status = 'queued';
    _queue.add(id);
    _pump();
    return true;
  }

  bool cancel(String id) {
    final task = _tasks[id];
    if (task == null) return false;
    _queue.remove(id);
    if (task.status == 'queued' ||
        task.status == 'downloading' ||
        task.status == 'paused') {
      task.status = 'cancelled';
    }
    try {
      task.client?.close();
    } catch (_) {}
    if (task.partPath != null) {
      try {
        final part = File(task.partPath!);
        if (part.existsSync()) part.deleteSync();
      } catch (_) {}
    }
    return true;
  }

  void _pump() {
    while (_running < maxConcurrent && _queue.isNotEmpty) {
      final id = _queue.removeAt(0);
      final task = _tasks[id];
      if (task == null || task.status == 'cancelled' || task.status == 'paused') {
        continue;
      }
      _running++;
      _run(task).whenComplete(() {
        _running--;
        _pump();
      });
    }
  }

  Future<void> _run(HttpDownloadTask task) async {
    final client = http.Client();
    task.client = client;
    File? partFile;
    final resuming = task.resumeFrom > 0 && task.partPath != null;
    try {
      task.status = 'downloading';
      try {
        final headRequest = http.Request('HEAD', Uri.parse(task.url))
          ..headers.addAll(task.headers);
        final head = await client
            .send(headRequest)
            .timeout(const Duration(seconds: 10));
        final sizeHeader = head.headers['x-file-size'] ??
            head.headers['content-length'];
        final headSize = int.tryParse(sizeHeader ?? '');
        if (headSize != null && headSize > 0) task.total = headSize;
        await head.stream.drain();
      } catch (_) {}

      final getRequest = http.Request('GET', Uri.parse(task.url))
        ..headers.addAll(task.headers);
      if (resuming) {
        getRequest.headers['range'] = 'bytes=${task.resumeFrom}-';
      }
      final response = await client
          .send(getRequest)
          .timeout(const Duration(seconds: 30));
      final acceptable = response.statusCode == 200 ||
          (resuming && response.statusCode == 206);
      if (!acceptable) {
        await response.stream.drain();
        if (task.status != 'cancelled' && task.status != 'paused') {
          task.status = 'failed';
          task.error = 'HTTP ${response.statusCode}';
        }
        return;
      }

      if (resuming && response.statusCode == 206) {
        final remaining = int.tryParse(response.headers['content-length'] ?? '') ??
            int.tryParse(response.headers['x-file-size'] ?? '') ??
            0;
        if (remaining > 0) task.total = task.resumeFrom + remaining;
      } else {
        final reportedSize = response.headers['x-file-size'];
        final reported = int.tryParse(reportedSize ?? '');
        if (reported != null && reported > 0) {
          task.total = reported;
        } else if (task.total <= 0) {
          task.total = response.contentLength ?? 0;
        }
      }
      if (task.total < 0) task.total = 0;

      final finalFile = File(
        '${task.saveDir}${Platform.pathSeparator}${task.name}',
      );
      partFile = File('${finalFile.path}.part');
      task.partPath = partFile.path;
      if (!resuming && partFile.existsSync()) partFile.deleteSync();

      final sink = partFile.openWrite(
        mode: resuming ? FileMode.append : FileMode.write,
      );
      if (resuming) task.downloaded = task.resumeFrom;
      try {
        await for (final chunk in response.stream) {
          if (task.status == 'cancelled' || task.status == 'paused') break;
          sink.add(chunk);
          task.updateProgress(task.downloaded + chunk.length, task.total);
        }
        await sink.close();
      } catch (_) {
        await sink.close();
        rethrow;
      }

      if (task.status == 'paused') return;
      if (task.status == 'cancelled') return;
      if (task.total > 0 && task.downloaded < task.total) {
        throw Exception(
          'Tải không đủ dung lượng: ${task.downloaded}/${task.total}',
        );
      }
      if (task.total <= 0) task.total = task.downloaded;
      if (finalFile.existsSync()) finalFile.deleteSync();
      await partFile.rename(finalFile.path);
      task.partPath = null;
      task.path = finalFile.path;
      task.status = 'completed';
      task.speed = 0;
    } catch (e) {
      if (task.status == 'paused') {
        // Giữ lại .part để lần resume sau dùng tiếp.
      } else {
        try {
          final part = partFile;
          if (part != null && part.existsSync()) part.deleteSync();
          task.partPath = null;
        } catch (_) {}
        if (task.status != 'cancelled') {
          task.status = 'failed';
          task.error = e.toString();
        }
      }
    } finally {
      try {
        client.close();
      } catch (_) {}
      task.client = null;
    }
  }
}
