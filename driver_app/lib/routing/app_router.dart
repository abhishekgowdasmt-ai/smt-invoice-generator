import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../screens/home_shell.dart';
import '../screens/login_screen.dart';
import '../screens/role_select_screen.dart';
import '../screens/supervisor_login_screen.dart';
import '../screens/supervisor_shell.dart';
import '../state/auth_controller.dart';

class AppRoot extends StatelessWidget {
  const AppRoot({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    switch (auth.status) {
      case AuthStatus.unknown:
        return const Scaffold(body: Center(child: CircularProgressIndicator()));
      case AuthStatus.signedOut:
        switch (auth.gate) {
          case LoginGate.choose:
            return const RoleSelectScreen();
          case LoginGate.driver:
            return const LoginScreen();
          case LoginGate.supervisor:
            return const SupervisorLoginScreen();
        }
      case AuthStatus.signedIn:
        if (auth.role == AppRole.supervisor) {
          return const SupervisorShell();
        }
        if (auth.role == AppRole.driver) {
          return const HomeShell();
        }
        return const RoleSelectScreen();
    }
  }
}
