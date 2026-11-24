import 'package:driver_app/screens/supervisor_shell.dart';
import 'package:driver_app/services/api_client.dart';
import 'package:driver_app/services/auth_storage.dart';
import 'package:driver_app/services/supervisor_api.dart';
import 'package:driver_app/state/auth_controller.dart';
import 'package:driver_app/state/supervisor_controller.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

class _MemoryStorage extends AuthStorage {
  @override
  Future<void> clear() async {}
}

void main() {
  testWidgets('supervisor shell exposes ops navigation', (tester) async {
    final apiClient = ApiClient(baseUrl: 'http://127.0.0.1:5000');
    final auth = AuthController(apiClient: apiClient, storage: _MemoryStorage());
    final supervisor = SupervisorController(SupervisorApi(apiClient));
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider.value(value: auth),
          ChangeNotifierProvider.value(value: supervisor),
        ],
        child: const MaterialApp(home: SupervisorShell()),
      ),
    );
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Duties'), findsOneWidget);
    expect(find.text('Directory'), findsOneWidget);
    expect(find.text('Finance'), findsOneWidget);
    expect(find.text('More'), findsOneWidget);
  });
}
