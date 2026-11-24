import 'package:driver_app/screens/login_screen.dart';
import 'package:driver_app/screens/role_select_screen.dart';
import 'package:driver_app/services/api_client.dart';
import 'package:driver_app/services/auth_storage.dart';
import 'package:driver_app/state/auth_controller.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

class _MemoryStorage extends AuthStorage {
  String? driverToken;
  String? staffToken;
  SessionMode mode = SessionMode.none;

  @override
  Future<void> saveDriverToken(String value) async {
    driverToken = value;
    staffToken = null;
    mode = SessionMode.driver;
  }

  @override
  Future<void> saveStaffToken(String value) async {
    staffToken = value;
    driverToken = null;
    mode = SessionMode.supervisor;
  }

  @override
  Future<void> saveToken(String value) => saveDriverToken(value);

  @override
  Future<String?> readDriverToken() async => driverToken;

  @override
  Future<String?> readStaffToken() async => staffToken;

  @override
  Future<String?> readToken() async {
    if (mode == SessionMode.supervisor) return staffToken;
    return driverToken;
  }

  @override
  Future<SessionMode> readMode() async => mode;

  @override
  Future<void> clear() async {
    driverToken = null;
    staffToken = null;
    mode = SessionMode.none;
  }
}

AuthController _auth() {
  return AuthController(
    apiClient: ApiClient(baseUrl: 'http://127.0.0.1:5000'),
    storage: _MemoryStorage(),
  );
}

void main() {
  testWidgets('role select offers driver and supervisor entry points', (tester) async {
    final auth = _auth();
    await tester.pumpWidget(
      ChangeNotifierProvider.value(
        value: auth,
        child: const MaterialApp(home: RoleSelectScreen()),
      ),
    );
    expect(find.text('Driver login'), findsOneWidget);
    expect(find.text('Supervisor login'), findsOneWidget);
    await tester.tap(find.text('Driver login'));
    await tester.pump();
    expect(auth.gate, LoginGate.driver);
  });

  testWidgets('login screen validates phone and password', (tester) async {
    final auth = _auth()..openDriverLogin();
    await tester.pumpWidget(
      ChangeNotifierProvider.value(
        value: auth,
        child: const MaterialApp(home: LoginScreen()),
      ),
    );
    await tester.tap(find.text('Sign in'));
    await tester.pump();
    expect(find.textContaining('valid 10-digit'), findsOneWidget);
    expect(find.text('OTP'), findsOneWidget);
    expect(find.text('Forgot password?'), findsOneWidget);
    expect(find.text('Back to role select'), findsOneWidget);
  });

  testWidgets('otp mode shows send otp action', (tester) async {
    final auth = _auth()..openDriverLogin();
    await tester.pumpWidget(
      ChangeNotifierProvider.value(
        value: auth,
        child: const MaterialApp(home: LoginScreen()),
      ),
    );
    await tester.tap(find.text('OTP'));
    await tester.pump();
    expect(find.text('Send OTP'), findsOneWidget);
    expect(find.text('Sign in with OTP'), findsOneWidget);
  });
}
