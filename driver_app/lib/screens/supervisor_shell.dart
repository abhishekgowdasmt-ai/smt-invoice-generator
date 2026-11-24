import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../config/app_config.dart';
import '../state/auth_controller.dart';
import '../state/supervisor_controller.dart';
import 'supervisor_bookings_screen.dart';
import 'supervisor_dashboard_screen.dart';
import 'supervisor_finance_screen.dart';
import 'supervisor_masters_screen.dart';
import 'supervisor_notifications_screen.dart';
import 'supervisor_profile_screen.dart';
import 'supervisor_reports_screen.dart';

class SupervisorShell extends StatefulWidget {
  const SupervisorShell({super.key});

  @override
  State<SupervisorShell> createState() => _SupervisorShellState();
}

class _SupervisorShellState extends State<SupervisorShell> {
  int index = 0;

  static const titles = [
    'Operations',
    'Duties',
    'Directory',
    'Finance',
    'More',
  ];

  @override
  Widget build(BuildContext context) {
    final unread = context.watch<SupervisorController>().unreadNotifications;
    final pages = [
      SupervisorDashboardScreen(
        onOpenDuties: () => setState(() => index = 1),
        onOpenFinance: () => setState(() => index = 3),
      ),
      const SupervisorBookingsScreen(),
      const SupervisorMastersScreen(),
      const SupervisorFinanceScreen(),
      _MoreTab(unread: unread),
    ];
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(AppConfig.appName, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
            Text(titles[index], style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Refresh',
            onPressed: () {
              final ctrl = context.read<SupervisorController>();
              switch (index) {
                case 0:
                  ctrl.refreshHome();
                case 1:
                  ctrl.refreshBookings();
                case 2:
                  ctrl.refreshMasters();
                case 3:
                  ctrl.refreshFinance();
                default:
                  ctrl.refreshNotifications();
              }
            },
            icon: const Icon(Icons.refresh),
          ),
          IconButton(
            tooltip: 'Switch account',
            onPressed: () => context.read<AuthController>().switchAccount(),
            icon: const Icon(Icons.swap_horiz),
          ),
        ],
      ),
      body: IndexedStack(index: index, children: pages),
      bottomNavigationBar: BottomNavigationBar(
        type: BottomNavigationBarType.fixed,
        currentIndex: index,
        onTap: (value) => setState(() => index = value),
        items: [
          const BottomNavigationBarItem(icon: Icon(Icons.dashboard_outlined), label: 'Home'),
          const BottomNavigationBarItem(icon: Icon(Icons.assignment_outlined), label: 'Duties'),
          const BottomNavigationBarItem(icon: Icon(Icons.groups_outlined), label: 'Directory'),
          const BottomNavigationBarItem(icon: Icon(Icons.payments_outlined), label: 'Finance'),
          BottomNavigationBarItem(
            icon: Badge(
              isLabelVisible: unread > 0,
              label: Text('$unread'),
              child: const Icon(Icons.more_horiz),
            ),
            label: 'More',
          ),
        ],
      ),
    );
  }
}

class _MoreTab extends StatelessWidget {
  const _MoreTab({required this.unread});

  final int unread;

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: ListTile(
            leading: Badge(
              isLabelVisible: unread > 0,
              label: Text('$unread'),
              child: const Icon(Icons.notifications_outlined),
            ),
            title: const Text('Alerts'),
            subtitle: const Text('Supervisor notifications'),
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const SupervisorNotificationsScreen()),
              );
            },
          ),
        ),
        Card(
          child: ListTile(
            leading: const Icon(Icons.bar_chart_outlined),
            title: const Text('Reports'),
            subtitle: const Text('Operational and financial summaries'),
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const SupervisorReportsScreen()),
              );
            },
          ),
        ),
        Card(
          child: ListTile(
            leading: const Icon(Icons.person_outline),
            title: const Text('Account'),
            subtitle: const Text('Profile and sign out'),
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const SupervisorProfileScreen()),
              );
            },
          ),
        ),
        const SizedBox(height: 12),
        Text(
          'Full desktop workflows remain available at /admin. Mobile covers day-to-day ops, directory, finance, and reports.',
          style: TextStyle(color: Colors.grey.shade700, height: 1.35),
        ),
      ],
    );
  }
}
