import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/supervisor_controller.dart';
import '../widgets/async_body.dart';

class SupervisorNotificationsScreen extends StatefulWidget {
  const SupervisorNotificationsScreen({super.key});

  @override
  State<SupervisorNotificationsScreen> createState() => _SupervisorNotificationsScreenState();
}

class _SupervisorNotificationsScreenState extends State<SupervisorNotificationsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<SupervisorController>().refreshNotifications();
    });
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<SupervisorController>();
    return Scaffold(
      appBar: AppBar(title: const Text('Supervisor alerts')),
      body: AsyncBody(
      busy: ctrl.busy,
      errorMessage: ctrl.errorMessage,
      onRetry: () => ctrl.refreshNotifications(),
      empty: ctrl.notifications.isEmpty,
      emptyMessage: 'No supervisor alerts yet.',
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: ctrl.notifications.map((row) {
          final id = '${row['id']}';
          final unread = row['read_at'] == null;
          return Card(
            color: unread ? const Color(0xFFF3FAF6) : null,
            child: ListTile(
              title: Text('${row['title'] ?? row['event_key'] ?? 'Alert'}'),
              subtitle: Text('${row['body'] ?? row['message'] ?? ''}'),
              trailing: unread
                  ? TextButton(
                      onPressed: ctrl.busy
                          ? null
                          : () async {
                              await ctrl.markNotificationRead(id);
                            },
                      child: const Text('Mark read'),
                    )
                  : const Icon(Icons.done),
            ),
          );
        }).toList(),
      ),
      ),
    );
  }
}
