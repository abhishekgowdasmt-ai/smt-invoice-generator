import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/supervisor_controller.dart';

class SupervisorBookingCreateScreen extends StatefulWidget {
  const SupervisorBookingCreateScreen({super.key});

  @override
  State<SupervisorBookingCreateScreen> createState() => _SupervisorBookingCreateScreenState();
}

class _SupervisorBookingCreateScreenState extends State<SupervisorBookingCreateScreen> {
  final _formKey = GlobalKey<FormState>();
  final _passenger = TextEditingController();
  final _pickup = TextEditingController();
  final _route = TextEditingController();
  final _dutyType = TextEditingController(text: 'Local');
  final _cabType = TextEditingController(text: 'Sedan');
  DateTime _tripDate = DateTime.now();
  TimeOfDay _pickupTime = const TimeOfDay(hour: 9, minute: 0);
  String? _branchId;
  String? _companyId;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      final ctrl = context.read<SupervisorController>();
      if (ctrl.branches.isEmpty || ctrl.companies.isEmpty) {
        await ctrl.refreshHome();
        await ctrl.refreshMasters();
      }
      if (!mounted) return;
      setState(() {
        _branchId = ctrl.branches.isEmpty ? null : '${ctrl.branches.first['id']}';
      });
    });
  }

  @override
  void dispose() {
    _passenger.dispose();
    _pickup.dispose();
    _route.dispose();
    _dutyType.dispose();
    _cabType.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate() || _branchId == null) return;
    final ctrl = context.read<SupervisorController>();
    final payload = {
      'branch_id': _branchId,
      if (_companyId != null && _companyId!.isNotEmpty) 'company_id': _companyId,
      'trip_date':
          '${_tripDate.year.toString().padLeft(4, '0')}-${_tripDate.month.toString().padLeft(2, '0')}-${_tripDate.day.toString().padLeft(2, '0')}',
      'pickup_time':
          '${_pickupTime.hour.toString().padLeft(2, '0')}:${_pickupTime.minute.toString().padLeft(2, '0')}',
      'planned_start': _pickup.text.trim(),
      'route_text': _route.text.trim(),
      'duty_type': _dutyType.text.trim(),
      'cab_type': _cabType.text.trim(),
      'employee_name': _passenger.text.trim(),
      'origin': 'retail',
    };
    final created = await ctrl.createBooking(payload);
    if (!mounted) return;
    if (created == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(ctrl.errorMessage ?? 'Could not create booking')),
      );
      return;
    }
    Navigator.of(context).pop(true);
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<SupervisorController>();
    return Scaffold(
      appBar: AppBar(title: const Text('New booking')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            DropdownButtonFormField<String>(
              initialValue: _branchId,
              items: ctrl.branches
                  .map(
                    (b) => DropdownMenuItem(
                      value: '${b['id']}',
                      child: Text('${b['code'] ?? b['name'] ?? b['id']}'),
                    ),
                  )
                  .toList(),
              onChanged: (v) => setState(() => _branchId = v),
              decoration: const InputDecoration(labelText: 'Branch'),
              validator: (v) => v == null ? 'Choose a branch' : null,
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              initialValue: _companyId,
              items: [
                const DropdownMenuItem(value: null, child: Text('Retail / no company')),
                ...ctrl.companies.map(
                  (c) => DropdownMenuItem(
                    value: '${c['id']}',
                    child: Text('${c['name'] ?? c['id']}'),
                  ),
                ),
              ],
              onChanged: (v) => setState(() => _companyId = v),
              decoration: const InputDecoration(labelText: 'Company (optional)'),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _passenger,
              decoration: const InputDecoration(labelText: 'Passenger name'),
              validator: (v) => (v == null || v.trim().isEmpty) ? 'Required' : null,
            ),
            const SizedBox(height: 12),
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text('Trip date: ${_tripDate.toIso8601String().split('T').first}'),
              trailing: const Icon(Icons.calendar_today),
              onTap: () async {
                final picked = await showDatePicker(
                  context: context,
                  initialDate: _tripDate,
                  firstDate: DateTime.now().subtract(const Duration(days: 1)),
                  lastDate: DateTime.now().add(const Duration(days: 365)),
                );
                if (picked != null) setState(() => _tripDate = picked);
              },
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text('Pickup time: ${_pickupTime.format(context)}'),
              trailing: const Icon(Icons.schedule),
              onTap: () async {
                final picked = await showTimePicker(context: context, initialTime: _pickupTime);
                if (picked != null) setState(() => _pickupTime = picked);
              },
            ),
            TextFormField(
              controller: _pickup,
              decoration: const InputDecoration(labelText: 'Pickup location'),
              validator: (v) => (v == null || v.trim().isEmpty) ? 'Required' : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _route,
              decoration: const InputDecoration(labelText: 'Route / destination'),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _dutyType,
              decoration: const InputDecoration(labelText: 'Duty type'),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _cabType,
              decoration: const InputDecoration(labelText: 'Cab type'),
            ),
            const SizedBox(height: 20),
            ElevatedButton(
              onPressed: ctrl.busy ? null : _submit,
              child: ctrl.busy
                  ? const SizedBox(
                      width: 22,
                      height: 22,
                      child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                    )
                  : const Text('Create booking'),
            ),
          ],
        ),
      ),
    );
  }
}
