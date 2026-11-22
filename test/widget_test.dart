import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pc_netshare/main.dart';

void main() {
  testWidgets('PC NetShare dashboard renders real-data shell', (WidgetTester tester) async {
    await tester.pumpWidget(const PcNetShareApp());
    await tester.pump();

    expect(find.byType(MaterialApp), findsOneWidget);
    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.text('SERVERS'), findsOneWidget);
    expect(find.text('Servers'), findsOneWidget);
  });
}
