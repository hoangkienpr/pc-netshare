import 'logger.dart';
import 'dart:io';
import 'package:shelf/shelf.dart' as shelf;
import 'package:shelf/shelf_io.dart' as io;
import 'package:shelf_static/shelf_static.dart';

import 'app_state.dart';
import 'file_response.dart';
import 'portal_ui.dart';
import 'routes.dart';

class HttpServerManager {
  static Future<HttpServer> startServer(AppState state, int port) async {
    final webAssetsDir = Directory('web_assets');
    if (!webAssetsDir.existsSync()) {
      logPrint('LỖI: Không tìm thấy thư mục giao diện web_assets!');
      exit(1);
    }

    final apiHandler = ServerRoutes.getHandler(state);
    final staticHandler = createStaticHandler(
      webAssetsDir.path,
      defaultDocument: 'index.html',
    );

    final corsHeaders = <String, String>{
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, POST, OPTIONS',
      'access-control-allow-headers': 'Content-Type',
    };

    Future<shelf.Response> dualModeHandler(shelf.Request request) async {
      final host = request.requestedUri.host;
      final path = request.url.path;
      final isLocal = host == 'localhost' || host == '127.0.0.1' || host == '::1';

      // Truy cập từ điện thoại / LAN IP -> phục vụ PC Link Portal thật.
      if (!isLocal && !path.startsWith('api') && path != 'download') {
        return shelf.Response.ok(
          PortalUi.getHtml(state.localIp),
          headers: <String, String>{
            'content-type': 'text/html; charset=utf-8',
            ...corsHeaders,
          },
        );
      }
      // Để Cascade chuyển sang static handler khi truy cập từ localhost.
      return shelf.Response.notFound('Not found');
    }

    /// Client mobile nhận 'path' dạng /file/... từ /api/list và phát media
    /// bằng cách GET trực tiếp đường dẫn đó (có Range để tua).
    Future<shelf.Response> virtualFileHandler(shelf.Request request) async {
      // pathSegments đã decode UTF-8 (path giữ lại %E1%BA%A3... cho tên tiếng Việt).
      final urlPath = request.url.pathSegments.join('/');
      if (urlPath != 'file' && !urlPath.startsWith('file/')) {
        return shelf.Response.notFound('Not found');
      }
      if (!state.isRunning('http')) {
        return shelf.Response(503, body: 'HTTP file sharing đang tắt');
      }
      final relative = urlPath == 'file' ? '/' : '/${urlPath.substring(5)}';
      final realPath = decodeVirtualPath(relative, state.pathOf('http'));
      final file = File(realPath);
      if (!file.existsSync()) {
        return shelf.Response.notFound('Không tìm thấy tệp');
      }
      return serveFileInline(request, file);
    }

    final cascade = shelf.Cascade()
        .add(apiHandler)
        .add(virtualFileHandler)
        .add(dualModeHandler)
        .add(staticHandler);

    final handler = shelf.Pipeline()
        .addMiddleware((inner) => (shelf.Request request) async {
              state.recordHttpHit();
              if (request.method == 'OPTIONS') {
                return shelf.Response.ok('', headers: corsHeaders);
              }
              return inner(request);
            })
        .addHandler(cascade.handler);

    final server = await io.serve(handler, InternetAddress.anyIPv4, port);
    logPrint('\n[ACTIVE] Backend đang chạy tại: http://localhost:$port');
    logPrint('[ACTIVE] File Explorer / Portal: http://${state.displayIp}:$port');
    return server;
  }
}
