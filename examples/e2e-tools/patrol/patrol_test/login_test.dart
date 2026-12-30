import 'package:patrol/patrol.dart';

void main() {
  patrolTest('patrol login', ($) async {
    await $.pumpWidgetAndSettle();
    await Future<void>.delayed(const Duration(seconds: 2));
    await $(#login).tap();
  });
}
