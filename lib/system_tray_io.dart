import 'dart:io';

import 'package:tray_manager/tray_manager.dart';
import 'package:window_manager/window_manager.dart';

import 'backend_launcher_io.dart';

class _TrayHandler extends TrayListener {
  @override
  void onTrayIconMouseDown() {
    windowManager.show();
    windowManager.focus();
  }

  @override
  void onTrayMenuItemClick(MenuItem item) {
    if (item.key == 'show') {
      windowManager.show();
      windowManager.focus();
    } else if (item.key == 'exit') {
      quitApp();
    }
  }
}

class _CloseGuard extends WindowListener {
  @override
  Future<void> onWindowClose() async {
    // Thay vì thoát, ẩn cửa sổ xuống khay hệ thống.
    await windowManager.hide();
  }
}

Future<void> quitApp() async {
  stopBackend();
  await windowManager.setPreventClose(false);
  await windowManager.close();
}

Future<void> initSystemTray() async {
  if (!Platform.isWindows) return;
  await windowManager.ensureInitialized();
  await windowManager.setPreventClose(true);
  windowManager.addListener(_CloseGuard());

  final tray = TrayManager.instance;
  await tray.setIcon('web/icons/Icon-192.png');
  await tray.setToolTip('PC NetShare');
  await tray.setContextMenu(
    Menu(
      items: <MenuItem>[
        MenuItem(
          key: 'show',
          label: 'Mở PC NetShare',
          onClick: (_) {
            windowManager.show();
            windowManager.focus();
          },
        ),
        MenuItem.separator(),
        MenuItem(key: 'exit', label: 'Thoát', onClick: (_) => quitApp()),
      ],
    ),
  );
  tray.addListener(_TrayHandler());
}
