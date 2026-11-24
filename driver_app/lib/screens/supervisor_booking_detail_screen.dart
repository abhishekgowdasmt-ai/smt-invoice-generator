import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/supervisor_controller.dart';
import '../widgets/status_chip.dart';

class SupervisorBookingDetailScreen extends StatefulWidget {
  const SupervisorBookingDetailScreen({super.key, required this.booking});

  final Map<String, dynamic> booking;

  @override
  State<SupervisorBookingDetailScreen> createState() => _SupervisorBookingDetailScreenState();
}

class _SupervisorBookingDetailScreenState extends State<SupervisorBookingDetailScreen> {
  Map<String, dynamic>? assignment;
  List<Map<String, dynamic>> history = const [];
  bool loading = true;

  String get bookingId => '${widget.booking['id'] ?? ''}';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  Future<void> _load() async {
    final ctrl = context.read<SupervisorController>();
    setState(() => loading = true);
    final current = await ctrl.bookingAssignment(bookingId);
    final past = await ctrl.bookingHistory(bookingId);
    if (!mounted) return;
    setState(() {
      assignment = current;
      history = past;
      loading = false;
    });
  }

  Future<void> _snack(Future<bool> Function() action, String okMessage) async {
    final ok = await action();
    if (!mounted) return;
    final ctrl = context.read<SupervisorController>();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(ok ? okMessage : (ctrl.errorMessage ?? 'Action failed'))),
    );
    if (ok) await _load();
  }

  Future<void> _assign({bool reassign = false}) async {
    final ctrl = context.read<SupervisorController>();
    if (ctrl.assignableDrivers.isEmpty) await ctrl.refreshAssignable();
    if (!mounted) return;
    final drivers = ctrl.assignableDrivers;
    if (drivers.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No verified active drivers available.')),
      );
      return;
    }
    String? driverId = '${drivers.first['id']}';
    String? vehicleId;
    var sendMessage = false;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) {
        return StatefulBuilder(
          builder: (context, setLocal) {
            return AlertDialog(
              title: Text(reassign ? 'Reassign driver' : 'Assign driver'),
              content: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    DropdownButtonFormField<String>(
                      initialValue: driverId,
                      items: drivers
                          .map(
                            (d) => DropdownMenuItem(
                              value: '${d['id']}',
                              child: Text('${d['display_name'] ?? d['phone'] ?? d['id']}'),
                            ),
                          )
                          .toList(),
                      onChanged: (v) => setLocal(() => driverId = v),
                      decoration: const InputDecoration(labelText: 'Driver'),
                    ),
                    const SizedBox(height: 12),
                    DropdownButtonFormField<String>(
                      initialValue: vehicleId,
                      items: [
                        const DropdownMenuItem(value: null, child: Text('No vehicle')),
                        ...ctrl.assignableVehicles.map(
                          (v) => DropdownMenuItem(
                            value: '${v['id']}',
                            child: Text('${v['registration_number'] ?? v['id']}'),
                          ),
                        ),
                      ],
                      onChanged: (v) => setLocal(() => vehicleId = v),
                      decoration: const InputDecoration(labelText: 'Vehicle (optional)'),
                    ),
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Send WhatsApp'),
                      value: sendMessage,
                      onChanged: (v) => setLocal(() => sendMessage = v),
                    ),
                  ],
                ),
              ),
              actions: [
                TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
                ElevatedButton(onPressed: () => Navigator.pop(context, true), child: const Text('Confirm')),
              ],
            );
          },
        );
      },
    );
    if (confirmed != true || driverId == null) return;
    final result = reassign
        ? await ctrl.reassign(bookingId, driverId: driverId!, vehicleId: vehicleId, sendMessage: sendMessage)
        : await ctrl.assign(bookingId, driverId: driverId!, vehicleId: vehicleId, sendMessage: sendMessage);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(result != null ? 'Duty updated.' : (ctrl.errorMessage ?? 'Assign failed'))),
    );
    if (result != null) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final booking = widget.booking;
    final status = '${booking['status'] ?? ''}';
    final ctrl = context.watch<SupervisorController>();
    return Scaffold(
      appBar: AppBar(title: const Text('Duty detail')),
      body: loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                booking['employee_name']?.toString() ?? 'Passenger',
                                style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800),
                              ),
                            ),
                            StatusChip(status, status: status),
                          ],
                        ),
                        const SizedBox(height: 8),
                        _row('Date', '${booking['trip_date'] ?? ''} ${booking['pickup_time'] ?? ''}'),
                        _row('Pickup', booking['planned_start']?.toString()),
                        _row('Route', booking['route_text']?.toString()),
                        _row('Duty / cab', '${booking['duty_type'] ?? ''} / ${booking['cab_type'] ?? ''}'),
                        _row('Origin', booking['origin']?.toString()),
                        _row('Source id', booking['source_booking_id']?.toString()),
                      ],
                    ),
                  ),
                ),
                if (assignment != null) ...[
                  const SizedBox(height: 12),
                  Card(
                    child: ListTile(
                      title: Text(assignment!['driver_name']?.toString() ?? 'Assigned driver'),
                      subtitle: Text(
                        [
                          assignment!['status'],
                          assignment!['vehicle_registration'] ?? assignment!['vehicle_id'],
                        ].where((e) => e != null && '$e'.isNotEmpty).join(' · '),
                      ),
                    ),
                  ),
                ],
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    if (status == 'unassigned')
                      ElevatedButton(onPressed: ctrl.busy ? null : () => _assign(), child: const Text('Assign')),
                    if (status == 'assigned' || status == 'accepted')
                      OutlinedButton(
                        onPressed: ctrl.busy ? null : () => _assign(reassign: true),
                        child: const Text('Reassign'),
                      ),
                    if (status == 'assigned' || status == 'accepted')
                      OutlinedButton(
                        onPressed: ctrl.busy
                            ? null
                            : () => _snack(() => ctrl.unassignBooking(bookingId), 'Unassigned.'),
                        child: const Text('Unassign'),
                      ),
                    if (status == 'accepted' || status == 'assigned')
                      ElevatedButton(
                        onPressed: ctrl.busy
                            ? null
                            : () => _snack(() => ctrl.startBooking(bookingId), 'Trip started.'),
                        child: const Text('Start'),
                      ),
                    if (status == 'started')
                      ElevatedButton(
                        onPressed: ctrl.busy
                            ? null
                            : () => _snack(() => ctrl.completeBooking(bookingId), 'Trip completed.'),
                        child: const Text('Complete'),
                      ),
                    if (status != 'cancelled' && status != 'completed')
                      OutlinedButton(
                        onPressed: ctrl.busy
                            ? null
                            : () async {
                                final ok = await showDialog<bool>(
                                  context: context,
                                  builder: (context) => AlertDialog(
                                    title: const Text('Cancel booking?'),
                                    content: const Text('This cannot be undone from the mobile app.'),
                                    actions: [
                                      TextButton(
                                        onPressed: () => Navigator.pop(context, false),
                                        child: const Text('Keep'),
                                      ),
                                      ElevatedButton(
                                        onPressed: () => Navigator.pop(context, true),
                                        child: const Text('Cancel booking'),
                                      ),
                                    ],
                                  ),
                                );
                                if (ok == true) {
                                  await _snack(() => ctrl.cancelBooking(bookingId), 'Booking cancelled.');
                                }
                              },
                        child: const Text('Cancel'),
                      ),
                  ],
                ),
                const SizedBox(height: 20),
                const Text('Assignment history', style: TextStyle(fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                if (history.isEmpty)
                  Text('No assignment history yet.', style: TextStyle(color: Colors.grey.shade700))
                else
                  ...history.map(
                    (row) => Card(
                      child: ListTile(
                        title: Text('${row['driver_name'] ?? row['driver_id'] ?? 'Driver'}'),
                        subtitle: Text(
                          [
                            row['status'],
                            row['vehicle_registration'] ?? row['vehicle_id'],
                          ].where((e) => e != null && '$e'.isNotEmpty).join(' · '),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
    );
  }

  Widget _row(String label, String? value) {
    if (value == null || value.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 88, child: Text(label, style: TextStyle(color: Colors.grey.shade700))),
          Expanded(child: Text(value)),
        ],
      ),
    );
  }
}
