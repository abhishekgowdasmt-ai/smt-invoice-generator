import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/auth_controller.dart';
import '../state/supervisor_controller.dart';
import '../widgets/async_body.dart';

class SupervisorDashboardScreen extends StatefulWidget {
  const SupervisorDashboardScreen({super.key, this.onOpenDuties, this.onOpenFinance});

  final VoidCallback? onOpenDuties;
  final VoidCallback? onOpenFinance;

  @override
  State<SupervisorDashboardScreen> createState() => _SupervisorDashboardScreenState();
}

class _SupervisorDashboardScreenState extends State<SupervisorDashboardScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<SupervisorController>().refreshHome();
    });
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final ctrl = context.watch<SupervisorController>();
    final ops = ctrl.opsDashboard;
    final finance = ctrl.financeDashboard;
    final metrics = [
      ('Today', ops['bookings_today'], widget.onOpenDuties),
      ('Unassigned', ops['unassigned_bookings'], widget.onOpenDuties),
      ('In progress', ops['trips_in_progress'], widget.onOpenDuties),
      ('Completed today', ops['completed_today'], widget.onOpenDuties),
      ('Active drivers', ops['active_drivers'], null),
      ('Pending verify', ops['pending_driver_verification'], null),
      ('Active vehicles', ops['active_vehicles'], null),
      ('Client requests', ops['client_requests_open'], widget.onOpenDuties),
    ];

    return AsyncBody(
      busy: ctrl.busy,
      errorMessage: ctrl.errorMessage,
      onRetry: () => ctrl.refreshHome(),
      empty: ops.isEmpty && finance.isEmpty,
      emptyMessage: 'Pull to load today’s operations board.',
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            auth.staffProfile == null
                ? 'Supervisor board'
                : 'Welcome, ${auth.staffProfile!.displayRole}',
            style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 4),
          Text(
            auth.staffProfile?.email ?? 'Authorized SMT staff',
            style: TextStyle(color: Colors.grey.shade700),
          ),
          const SizedBox(height: 16),
          const Text('Operations', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
          const SizedBox(height: 8),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 8,
            crossAxisSpacing: 8,
            childAspectRatio: 1.55,
            children: [
              for (final row in metrics)
                MetricTile(row.$1, row.$2 ?? '—', onTap: row.$3),
            ],
          ),
          const SizedBox(height: 16),
          const Text('Finance snapshot', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
          const SizedBox(height: 8),
          Card(
            child: ListTile(
              title: const Text('Open finance tools'),
              subtitle: Text(
                'Issued / collected / payouts / expenses are loaded from the ledger.',
                style: TextStyle(color: Colors.grey.shade700),
              ),
              trailing: const Icon(Icons.chevron_right),
              onTap: widget.onOpenFinance,
            ),
          ),
          if (finance.isNotEmpty)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _kv('Outstanding', finance['outstanding'] ?? finance['total_outstanding']),
                    _kv('Collected', finance['collected'] ?? finance['total_collected']),
                    _kv('Pending payouts', finance['pending_payouts'] ?? finance['payouts_pending']),
                  ],
                ),
              ),
            ),
          const SizedBox(height: 8),
          Text(
            'Unread alerts: ${ctrl.unreadNotifications}',
            style: TextStyle(color: Colors.grey.shade700),
          ),
        ],
      ),
    );
  }

  Widget _kv(String label, Object? value) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Row(
        children: [
          Expanded(child: Text(label)),
          Text('${value ?? '—'}', style: const TextStyle(fontWeight: FontWeight.w700)),
        ],
      ),
    );
  }
}
