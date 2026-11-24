import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/auth_controller.dart';

class SupervisorProfileScreen extends StatelessWidget {
  const SupervisorProfileScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final staff = auth.staffProfile;
    if (staff == null) {
      return const Center(child: Text('Supervisor profile unavailable'));
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Supervisor account')),
      body: ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(staff.email, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                Text('Role: ${staff.displayRole}'),
                Text('Can open OD tools: ${staff.canOd ? 'yes' : 'no'}'),
                const SizedBox(height: 12),
                Text(
                  'Permissions continue to be enforced by the Flask backend and PostgreSQL RLS. '
                  'Choosing Supervisor on the login screen does not grant access by itself.',
                  style: TextStyle(color: Colors.grey.shade700, height: 1.35),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        ElevatedButton(
          onPressed: auth.busy ? null : () => auth.logout(),
          child: const Text('Sign out'),
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          onPressed: auth.busy ? null : () => auth.switchAccount(),
          child: const Text('Switch account'),
        ),
      ],
      ),
    );
  }
}
