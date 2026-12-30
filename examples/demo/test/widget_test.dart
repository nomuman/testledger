import 'package:flutter_test/flutter_test.dart';
void main() {
  testWidgets('counter increments', (tester) async {
    await tester.pumpAndSettle();
    expect(find.text('1'), findsOneWidget);
  });
}
