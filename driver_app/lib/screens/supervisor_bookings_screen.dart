import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/supervisor_controller.dart';
import '../widgets/async_body.dart';
import '../widgets/status_chip.dart';
import 'supervisor_booking_detail_screen.dart';
import 'supervisor_booking_create_screen.dart';

class SupervisorBookingsScreen extends StatefulWidget {
  const SupervisorBookingsScreen({super.key});

  @override
  State<SupervisorBookingsScreen> createState() => _SupervisorBookingsScreenState();
}

class _SupervisorBookingsScreenState extends State<SupervisorBookingsScreen> {
  String _status = '';
  String _origin = '';
  final _search = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _reload());
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _reload() {
    return context.read<SupervisorController>().refreshBookings(
          status: _status,
          origin: _origin,
          search: _search.text.trim(),
        );
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<SupervisorController>();
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () async {
          final created = await Navigator.of(context).push<bool>(
            MaterialPageRoute(builder: (_) => const SupervisorBookingCreateScreen()),
          );
          if (created == true && mounted) await _reload();
        },
        icon: const Icon(Icons.add),
        label: const Text('New booking'),
      ),
      body: AsyncBody(
        busy: ctrl.busy,
        errorMessage: ctrl.errorMessage,
        onRetry: _reload,
        empty: ctrl.bookings.isEmpty,
        emptyMessage: 'No bookings match these filters.',
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                DropdownButton<String>(
                  value: _status,
                  hint: const Text('Status'),
                  items: const [
                    DropdownMenuItem(value: '', child: Text('All statuses')),
                    DropdownMenuItem(value: 'unassigned', child: Text('Unassigned')),
                    DropdownMenuItem(value: 'assigned', child: Text('Assigned')),
                    DropdownMenuItem(value: 'accepted', child: Text('Accepted')),
                    DropdownMenuItem(value: 'started', child: Text('Started')),
                    DropdownMenuItem(value: 'completed', child: Text('Completed')),
                    DropdownMenuItem(value: 'cancelled', child: Text('Cancelled')),
                  ],
                  onChanged: (value) {
                    setState(() => _status = value ?? '');
                    _reload();
                  },
                ),
                DropdownButton<String>(
                  value: _origin,
                  hint: const Text('Origin'),
                  items: const [
                    DropdownMenuItem(value: '', child: Text('All origins')),
                    DropdownMenuItem(value: 'client_request', child: Text('Client request')),
                    DropdownMenuItem(value: 'retail', child: Text('Retail')),
                    DropdownMenuItem(value: 'rac', child: Text('RAC')),
                  ],
                  onChanged: (value) {
                    setState(() => _origin = value ?? '');
                    _reload();
                  },
                ),
              ],
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _search,
              decoration: InputDecoration(
                labelText: 'Search passenger / route',
                suffixIcon: IconButton(
                  icon: const Icon(Icons.search),
                  onPressed: _reload,
                ),
              ),
              onSubmitted: (_) => _reload(),
            ),
            const SizedBox(height: 12),
            for (final booking in ctrl.bookings)
              Card(
                child: ListTile(
                  title: Text(booking['employee_name']?.toString() ?? 'Passenger'),
                  subtitle: Text(
                    [
                      booking['trip_date'],
                      booking['pickup_time'],
                      booking['planned_start'] ?? booking['route_text'],
                      booking['origin'],
                    ].where((e) => e != null && '$e'.isNotEmpty).join(' · '),
                  ),
                  trailing: StatusChip(
                    '${booking['status'] ?? ''}',
                    status: '${booking['status'] ?? ''}',
                  ),
                  onTap: () async {
                    await Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => SupervisorBookingDetailScreen(booking: booking),
                      ),
                    );
                    if (mounted) await _reload();
                  },
                ),
              ),
            const SizedBox(height: 72),
          ],
        ),
      ),
    );
  }
}
