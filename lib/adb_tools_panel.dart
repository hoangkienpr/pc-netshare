import 'package:flutter/material.dart';

class _Tool {
  final String label;
  final String command;
  const _Tool(this.label, this.command);
}

/// 10 nhóm tool nhỏ hiển thị trực tiếp trong trang ADB WiFi.
class AdbToolPanels extends StatefulWidget {
  final String serial;
  final String saveDir;
  final Future<Map<String, dynamic>?> Function(
    String path,
    Map<String, dynamic> body,
  ) api;
  final Future<String?> Function(List<String>? extensions) pickFile;
  final void Function(String message) log;

  const AdbToolPanels({
    required this.serial,
    required this.saveDir,
    required this.api,
    required this.pickFile,
    required this.log,
    super.key,
  });

  @override
  State<AdbToolPanels> createState() => _AdbToolPanelsState();
}

class _AdbToolPanelsState extends State<AdbToolPanels> {
  final TextEditingController _value = TextEditingController();
  final TextEditingController _tapX = TextEditingController(text: '540');
  final TextEditingController _tapY = TextEditingController(text: '960');
  final TextEditingController _remotePath =
      TextEditingController(text: '/sdcard/Download/');
  final TextEditingController _saveDir = TextEditingController();
  final TextEditingController _seconds = TextEditingController(text: '10');
  final TextEditingController _logLines = TextEditingController(text: '200');

  String _output = '(chưa có kết quả)';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _saveDir.text = widget.saveDir;
  }

  @override
  void didUpdateWidget(covariant AdbToolPanels oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.saveDir != widget.saveDir && _saveDir.text.isEmpty) {
      _saveDir.text = widget.saveDir;
    }
  }

  @override
  void dispose() {
    _value.dispose();
    _tapX.dispose();
    _tapY.dispose();
    _remotePath.dispose();
    _saveDir.dispose();
    _seconds.dispose();
    _logLines.dispose();
    super.dispose();
  }

  String get _v => _value.text.trim();

  Future<String?> _call(
    String path,
    Map<String, dynamic> body, {
    String? okLog,
  }) async {
    setState(() => _busy = true);
    try {
      final data = await widget.api(path, <String, dynamic>{
        'serial': widget.serial,
        ...body,
      });
      if (data?['success'] == true) {
        if (okLog != null) widget.log(okLog);
        return data?['output']?.toString() ??
            data?['message']?.toString() ??
            'OK';
      }
      widget.log('Lỗi ADB: ${data?['error'] ?? data?['message'] ?? 'không rõ'}');
      return null;
    } catch (e) {
      widget.log('Lỗi ADB: $e');
      return null;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _run(String command) async {
    final out = await _call(
      '/api/adb/shell',
      <String, dynamic>{'command': command},
    );
    if (out != null && mounted) setState(() => _output = out);
  }

  Widget _grid(List<_Tool> tools) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 10),
      child: Wrap(
        spacing: 8,
        runSpacing: 8,
        children: tools
            .map(
              (t) => OutlinedButton(
                onPressed: _busy ? null : () => _run(t.command),
                child: Text(t.label, style: const TextStyle(fontSize: 11)),
              ),
            )
            .toList(),
      ),
    );
  }

  Widget _tile(
    String title,
    IconData icon,
    List<_Tool> tools, [
    Widget? extra,
  ]) {
    return ExpansionTile(
      leading: Icon(icon, size: 18),
      title: Text(title, style: const TextStyle(fontSize: 13)),
      children: [
        _grid(tools),
        ?extra,
      ],
    );
  }

  Widget _valueButtons(List<Map<String, String>> entries) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
      child: Wrap(
        spacing: 8,
        children: entries
            .map(
              (e) => OutlinedButton(
                onPressed: _busy
                    ? null
                    : () => _run(e['cmd']!.replaceAll('\$V', _v)),
                child: Text(e['name']!, style: const TextStyle(fontSize: 11)),
              ),
            )
            .toList(),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (widget.serial.isEmpty) {
      return const Center(
        child: Text(
          'Chọn một thiết bị ở hàng trên để dùng công cụ.',
          style: TextStyle(color: Colors.grey),
        ),
      );
    }
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
          child: TextField(
            controller: _value,
            decoration: const InputDecoration(
              labelText:
                  'Giá trị dùng chung (package, x y, host:port, DPI, tên DNS…)',
              isDense: true,
              border: OutlineInputBorder(),
            ),
          ),
        ),
        if (_busy) const LinearProgressIndicator(minHeight: 2),
        Expanded(
          child: ListView(
            children: [
              _tile('1 • Điều khiển UI', Icons.touch_app, const <_Tool>[
                _Tool('Home', 'input keyevent 3'),
                _Tool('Back', 'input keyevent 4'),
                _Tool('Recents', 'input keyevent 187'),
                _Tool('Power', 'input keyevent 26'),
                _Tool('Wake', 'input keyevent 224'),
                _Tool('Sleep', 'input keyevent 223'),
                _Tool('Volume +', 'input keyevent 24'),
                _Tool('Volume -', 'input keyevent 25'),
                _Tool('Enter', 'input keyevent 66'),
                _Tool('Tab', 'input keyevent 61'),
                _Tool('Cuộn lên', 'input swipe 540 400 540 1400 500'),
                _Tool('Cuộn xuống', 'input swipe 540 1400 540 400 500'),
                _Tool('Vuốt trái', 'input swipe 900 900 200 900 400'),
                _Tool('Vuốt phải', 'input swipe 200 900 900 900 400'),
                _Tool('Nhấn giữ', 'input swipe 540 900 540 905 900'),
              ], Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
                child: Wrap(
                  spacing: 8,
                  children: [
                    SizedBox(
                      width: 80,
                      child: TextField(
                        controller: _tapX,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'X',
                          isDense: true,
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 80,
                      child: TextField(
                        controller: _tapY,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'Y',
                          isDense: true,
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => _run('input tap ${_tapX.text} ${_tapY.text}'),
                      child: const Text('Tap'),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => _run('input text ${_v.replaceAll(' ', '%s')}'),
                      child: const Text('Gõ chữ'),
                    ),
                    OutlinedButton(
                      onPressed: _busy ? null : () => _run('input keyevent $_v'),
                      child: const Text('Keycode'),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => _run(
                              'am start -a android.intent.action.VIEW -d "$_v"'),
                      child: const Text('Mở URL'),
                    ),
                  ],
                ),
              )),
              _tile('2 • Ứng dụng & Debloat', Icons.apps, const <_Tool>[
                _Tool('App bên thứ 3', 'pm list packages -3'),
                _Tool('App hệ thống', 'pm list packages -s'),
                _Tool('App đã tắt', 'pm list packages -d'),
                _Tool('Kill nền', 'am kill-all'),
                _Tool(
                  'Dừng all app 3rd',
                  'for p in \$(pm list packages -3 | cut -d: -f2); do am force-stop \$p; done',
                ),
              ], _valueButtons(const <Map<String, String>>[
                {'name': 'Mở app', 'cmd': 'monkey -p \$V -c android.intent.category.LAUNCHER 1'},
                {'name': 'Dừng app', 'cmd': 'am force-stop \$V'},
                {'name': 'Xoá dữ liệu', 'cmd': 'pm clear \$V'},
                {'name': 'Gỡ app', 'cmd': 'pm uninstall --user 0 \$V'},
                {'name': 'Tắt app', 'cmd': 'pm disable-user --user 0 \$V'},
                {'name': 'Bật app', 'cmd': 'pm enable \$V'},
              ])),
              _tile('3 • Tinh chỉnh hệ thống', Icons.tune, const <_Tool>[
                _Tool('DPI reset', 'wm density reset'),
                _Tool('Size reset', 'wm size reset'),
                _Tool('Sáng auto', 'settings put system screen_brightness_mode 1'),
                _Tool('Sáng tay', 'settings put system screen_brightness_mode 0'),
                _Tool('Animation OFF', 'settings put global window_animation_scale 0; settings put global transition_animation_scale 0; settings put global animator_duration_scale 0'),
                _Tool('Animation ON', 'settings put global window_animation_scale 1; settings put global transition_animation_scale 1; settings put global animator_duration_scale 1'),
                _Tool('Show touches ON', 'settings put system show_touches 1'),
                _Tool('Show touches OFF', 'settings put system show_touches 0'),
                _Tool('Pointer ON', 'settings put system pointer_location 1'),
                _Tool('Pointer OFF', 'settings put system pointer_location 0'),
                _Tool('Luôn sáng ON', 'settings put global stay_on_while_plugged_in 7'),
                _Tool('Luôn sáng OFF', 'settings put global stay_on_while_plugged_in 0'),
                _Tool('GPS ON', 'settings put secure location_mode 3'),
                _Tool('GPS OFF', 'settings put secure location_mode 0'),
              ], _valueButtons(const <Map<String, String>>[
                {'name': 'Đặt DPI', 'cmd': 'wm density \$V'},
                {'name': 'Đặt size', 'cmd': 'wm size \$V'},
                {'name': 'Độ sáng', 'cmd': 'settings put system screen_brightness \$V'},
                {'name': 'Font scale', 'cmd': 'settings put system font_scale \$V'},
                {'name': 'Cấp Camera', 'cmd': 'pm grant \$V android.permission.CAMERA'},
              ])),
              _tile('4 • File, log & chẩn đoán', Icons.folder_open, const <_Tool>[
                _Tool('ls /sdcard', 'ls -la /sdcard'),
                _Tool('Dung lượng', 'df -h /sdcard'),
                _Tool('RAM', 'cat /proc/meminfo | head -20'),
                _Tool('CPU', 'cat /proc/cpuinfo | head -15'),
                _Tool('Uptime', 'uptime'),
                _Tool('Tiến trình', 'ps -A | head -40'),
                _Tool('Top CPU', 'top -n 1 | head -20'),
                _Tool('IP WiFi', 'ip addr show wlan0'),
                _Tool('Getprop', 'getprop'),
                _Tool('Firmware', 'getprop ro.build.fingerprint'),
                _Tool('Pin', 'dumpsys battery'),
                _Tool('Xoá logcat', 'logcat -c'),
              ], Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
                child: Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () async {
                              final out = await _call('/api/adb/logcat',
                                  <String, dynamic>{
                                'lines': int.tryParse(_logLines.text) ?? 200,
                              });
                              if (out != null && mounted) {
                                setState(() => _output = out);
                              }
                            },
                      child: const Text('Đọc logcat'),
                    ),
                    SizedBox(
                      width: 80,
                      child: TextField(
                        controller: _logLines,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'Dòng',
                          isDense: true,
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () async {
                              final path = await widget.pickFile(null);
                              if (path == null) return;
                              await _call(
                                '/api/adb/push',
                                <String, dynamic>{
                                  'localPath': path,
                                  'remotePath': _remotePath.text,
                                },
                                okLog: 'Đã push file',
                              );
                            },
                      child: const Text('Push file'),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () async {
                              final out = await _call(
                                '/api/adb/pull',
                                <String, dynamic>{
                                  'remotePath': _remotePath.text,
                                  'saveDir': _saveDir.text,
                                },
                                okLog: 'Đã pull file',
                              );
                              if (out != null && mounted) {
                                setState(() => _output = out);
                              }
                            },
                      child: const Text('Pull file'),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () async {
                              final path = await widget.pickFile(<String>['sh']);
                              if (path == null) return;
                              final out = await _call(
                                '/api/adb/script',
                                <String, dynamic>{'localPath': path},
                                okLog: 'Đã chạy script',
                              );
                              if (out != null && mounted) {
                                setState(() => _output = out);
                              }
                            },
                      child: const Text('Chạy .sh'),
                    ),
                    SizedBox(
                      width: 200,
                      child: TextField(
                        controller: _remotePath,
                        decoration: const InputDecoration(
                          labelText: 'Path trên máy',
                          isDense: true,
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 200,
                      child: TextField(
                        controller: _saveDir,
                        decoration: const InputDecoration(
                          labelText: 'Thư mục lưu',
                          isDense: true,
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                  ],
                ),
              )),
              _tile('5 • Scrcpy / Audio', Icons.cast, const <_Tool>[
                _Tool('Audio info', 'dumpsys audio'),
                _Tool('Volume media', 'dumpsys audio | grep -i STREAM_MUSIC'),
                _Tool('Record 10s', 'screenrecord --time-limit 10 /sdcard/pcns_rec.mp4'),
              ], Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
                child: Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    OutlinedButton.icon(
                      icon: const Icon(Icons.cast, size: 16),
                      label: const Text('Mở scrcpy (audio)'),
                      onPressed: _busy
                          ? null
                          : () => _call('/api/adb/scrcpy',
                              <String, dynamic>{'audio': true},
                              okLog: 'Đã mở scrcpy'),
                    ),
                    OutlinedButton.icon(
                      icon: const Icon(Icons.cast_connected, size: 16),
                      label: const Text('Mở scrcpy (no audio)'),
                      onPressed: _busy
                          ? null
                          : () => _call('/api/adb/scrcpy',
                              <String, dynamic>{'audio': false},
                              okLog: 'Đã mở scrcpy'),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () async {
                              final out = await _call(
                                '/api/adb/screenshot',
                                <String, dynamic>{},
                              );
                              if (out != null && out.startsWith('data:')) {
                                widget.log('Đã chụp màn hình');
                              }
                            },
                      child: const Text('Chụp màn hình'),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () async {
                              final out = await _call(
                                '/api/adb/screenrecord',
                                <String, dynamic>{
                                  'seconds':
                                      int.tryParse(_seconds.text) ?? 10,
                                  'saveDir': _saveDir.text,
                                },
                                okLog: 'Đã ghi màn hình về PC',
                              );
                              if (out != null && mounted) {
                                setState(() => _output = out);
                              }
                            },
                      child: const Text('Ghi hình về PC'),
                    ),
                    SizedBox(
                      width: 70,
                      child: TextField(
                        controller: _seconds,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'Giây',
                          isDense: true,
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                  ],
                ),
              )),
              _tile('6 • SystemUI Tuner & Gesture', Icons.dashboard_customize,
                  const <_Tool>[
                _Tool('Collapse', 'cmd statusbar collapse'),
                _Tool('Notifications', 'cmd statusbar expand-notifications'),
                _Tool('Quick settings', 'cmd statusbar expand-settings'),
                _Tool('Dark ON', 'cmd uimode night yes'),
                _Tool('Dark OFF', 'cmd uimode night no'),
                _Tool('Immersive ON', 'settings put global policy_control immersive.full=*'),
                _Tool('Immersive OFF', 'settings put global policy_control null'),
                _Tool('Gesture ON', 'settings put secure system_navigation_keys_enabled 0'),
                _Tool('Gesture OFF', 'settings put secure system_navigation_keys_enabled 1'),
                _Tool('Pin % ON', 'settings put system status_bar_show_battery_percent 1'),
                _Tool('Pin % OFF', 'settings put system status_bar_show_battery_percent 0'),
                _Tool('Night light ON', 'settings put secure night_display_activated 1'),
                _Tool('Night light OFF', 'settings put secure night_display_activated 0'),
              ]),
              _tile('7 • Pin, hiệu năng & nền', Icons.battery_saver, const <_Tool>[
                _Tool('Doze force', 'dumpsys deviceidle force-idle'),
                _Tool('Doze unforce', 'dumpsys deviceidle unforce'),
                _Tool('Whitelist', 'dumpsys deviceidle whitelist'),
                _Tool('Pin saver ON', 'settings put global low_power 1'),
                _Tool('Pin saver OFF', 'settings put global low_power 0'),
                _Tool('Adaptive ON', 'settings put global adaptive_battery_management_enabled 1'),
                _Tool('Adaptive OFF', 'settings put global adaptive_battery_management_enabled 0'),
                _Tool('Kill nền', 'am kill-all'),
                _Tool('Wakelocks', 'dumpsys power | head -60'),
                _Tool('Battery stats', 'dumpsys batteryproperties'),
              ], _valueButtons(const <Map<String, String>>[
                {'name': 'Whitelist +', 'cmd': 'dumpsys deviceidle whitelist +\$V'},
                {'name': 'Whitelist -', 'cmd': 'dumpsys deviceidle whitelist -\$V'},
                {'name': 'Standby bucket', 'cmd': 'am set-standby-bucket \$V active'},
              ])),
              _tile('8 • Mạng, DNS, Proxy, Forward', Icons.network_wifi,
                  const <_Tool>[
                _Tool('WiFi ON', 'svc wifi enable'),
                _Tool('WiFi OFF', 'svc wifi disable'),
                _Tool('Data ON', 'svc data enable'),
                _Tool('Data OFF', 'svc data disable'),
                _Tool('Proxy OFF', 'settings put global http_proxy :0'),
                _Tool('DNS off', 'settings put global private_dns_mode off'),
                _Tool('IP addr', 'ip addr'),
                _Tool('WiFi info', 'dumpsys wifi | head -40'),
              ], Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
                child: Wrap(
                  spacing: 8,
                  children: [
                    for (final entry in const <Map<String, String>>[
                      {'name': 'Proxy set', 'cmd': 'settings put global http_proxy \$V'},
                      {'name': 'DNS host', 'cmd': 'settings put global private_dns_mode hostname; settings put global private_dns_specifier \$V'},
                      {'name': 'Ping', 'cmd': 'ping -c 3 \$V'},
                      {'name': 'Airplane ON', 'cmd': 'settings put global airplane_mode_on 1; am broadcast -a android.intent.action.AIRPLANE_MODE --ez state true'},
                      {'name': 'Airplane OFF', 'cmd': 'settings put global airplane_mode_on 0; am broadcast -a android.intent.action.AIRPLANE_MODE --ez state false'},
                    ])
                      OutlinedButton(
                        onPressed: _busy ? null : () => _run(entry['cmd']!),
                        child: Text(entry['name']!,
                            style: const TextStyle(fontSize: 11)),
                      ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => _call(
                                '/api/adb/forward',
                                <String, dynamic>{
                                  'local': 'tcp:${_v.isEmpty ? '8080' : _v}',
                                  'remote': 'tcp:8080',
                                },
                                okLog: 'Đã forward port',
                              ),
                      child: const Text('adb forward'),
                    ),
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => _call(
                                '/api/adb/reverse',
                                <String, dynamic>{
                                  'remote': 'tcp:${_v.isEmpty ? '8080' : _v}',
                                  'local': 'tcp:8080',
                                },
                                okLog: 'Đã reverse port',
                              ),
                      child: const Text('adb reverse'),
                    ),
                  ],
                ),
              )),
              _tile('9 • Local automation (Shizuku…)',
                  Icons.auto_awesome_motion, const <_Tool>[
                _Tool('Shizuku?', 'pm list packages | grep -i shizuku'),
                _Tool('Termux?', 'pm list packages | grep -i termux'),
                _Tool('Magisk?', 'pm list packages | grep -i magisk'),
                _Tool('Tasker?', 'pm list packages | grep -i tasker'),
                _Tool('ADB keyboard?', 'pm list packages | grep -i adbkeyboard'),
              ], _valueButtons(const <Map<String, String>>[
                {'name': 'WRITE_SECURE', 'cmd': 'pm grant \$V android.permission.WRITE_SECURE_SETTINGS'},
                {'name': 'DUMP', 'cmd': 'pm grant \$V android.permission.DUMP'},
              ])),
              _tile('10 • ADB Shell', Icons.terminal, const <_Tool>[
                _Tool('Android', 'getprop ro.build.version.release'),
                _Tool('SDK', 'getprop ro.build.version.sdk'),
                _Tool('Model', 'getprop ro.product.model'),
                _Tool('Brand', 'getprop ro.product.brand'),
                _Tool('ABI', 'getprop ro.product.cpu.abi'),
                _Tool('Locale', 'getprop persist.sys.locale'),
                _Tool('Timezone', 'getprop persist.sys.timezone'),
                _Tool('Serial', 'getprop ro.serialno'),
                _Tool('id', 'id'),
              ], Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
                child: Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _value,
                        decoration: const InputDecoration(
                          hintText: 'Lệnh shell tùy ý…',
                          isDense: true,
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    FilledButton(
                      onPressed: _busy ? null : () => _run(_value.text.trim()),
                      child: const Text('Chạy'),
                    ),
                  ],
                ),
              )),
            ],
          ),
        ),
        Container(
          width: double.infinity,
          height: 110,
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: Colors.black12,
            borderRadius: BorderRadius.circular(6),
          ),
          child: SingleChildScrollView(
            child: SelectableText(
              _output,
              style: const TextStyle(fontFamily: 'monospace', fontSize: 11),
            ),
          ),
        ),
      ],
    );
  }
}
