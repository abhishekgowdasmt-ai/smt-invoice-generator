import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import 'config/app_config.dart';
import 'routing/app_router.dart';
import 'services/api_client.dart';
import 'services/auth_storage.dart';
import 'services/driver_api.dart';
import 'services/staff_api.dart';
import 'services/supervisor_api.dart';
import 'state/auth_controller.dart';
import 'state/driver_controller.dart';
import 'state/supervisor_controller.dart';
import 'theme/app_theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final apiClient = ApiClient();
  final storage = AuthStorage();
  final driverApi = DriverApi(apiClient);
  final staffApi = StaffApi(apiClient);
  final supervisorApi = SupervisorApi(apiClient);
  final auth = AuthController(
    apiClient: apiClient,
    storage: storage,
    driverApi: driverApi,
    staffApi: staffApi,
  );
  final driver = DriverController(driverApi);
  final supervisor = SupervisorController(supervisorApi);
  apiClient.onSessionChanged = () {
    driver.resetSession();
    supervisor.resetSession();
  };
  apiClient.onUnauthorized = auth.handleUnauthorized;
  runApp(SmtMobileApp(auth: auth, driver: driver, supervisor: supervisor));
  await auth.restoreSession();
}

class SmtMobileApp extends StatelessWidget {
  const SmtMobileApp({
    super.key,
    required this.auth,
    required this.driver,
    required this.supervisor,
  });

  final AuthController auth;
  final DriverController driver;
  final SupervisorController supervisor;

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider.value(value: auth),
        ChangeNotifierProvider.value(value: driver),
        ChangeNotifierProvider.value(value: supervisor),
      ],
      child: MaterialApp(
        title: '${AppConfig.appName} ${AppConfig.appSubtitle}',
        theme: AppTheme.light(),
        home: const AppRoot(),
        debugShowCheckedModeBanner: false,
      ),
    );
  }
}
