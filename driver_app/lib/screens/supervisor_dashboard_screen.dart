import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/auth_controller.dart';

class SupervisorDashboardScreen extends StatelessWidget {
  const SupervisorDashboardScreen({super.key});

  static const _upcoming = [
    'Bookings and assignments',
    'Drivers, vehicles, clients, companies',
    'Finance and settlements',
    'Reports and operational alerts',
  ];

  @override
  Widget build(BuildContext context) {
    final staff = context.watch<AuthController>().staffProfile;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Supervisor Mode',
                  style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 8),
                Text(
                  staff == null
                      ? 'Authenticated supervisor session.'
                      : 'Signed in as ${staff.email} (${staff.displayRole}).',
                  style: TextStyle(color: Colors.grey.shade700, height: 1.35),
                ),
                const SizedBox(height: 12),
                const Text(
                  'Phase 1 foundation is active. Management modules arrive in later phases. '
                  'The /admin website remains fully available.',
                  style: TextStyle(height: 1.4),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        const Text(
          'Coming next',
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 8),
        ..._upcoming.map(
          (label) => Card(
            child: ListTile(
              leading: const Icon(Icons.lock_outline),
              title: Text(label),
              subtitle: const Text('Not available in Phase 1'),
              enabled: false,
            ),
          ),
        ),
      ],
    );
  }
}
