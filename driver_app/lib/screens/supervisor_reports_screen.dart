import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/supervisor_controller.dart';

class SupervisorReportsScreen extends StatefulWidget {
  const SupervisorReportsScreen({super.key});

  @override
  State<SupervisorReportsScreen> createState() => _SupervisorReportsScreenState();
}

class _SupervisorReportsScreenState extends State<SupervisorReportsScreen> {
  static const reports = <String>[
    'bookings',
    'trips',
    'drivers',
    'vehicles',
    'branch-company',
    'invoices',
    'payments',
    'payouts',
    'expenses',
    'financial-summary',
  ];

  String _selected = 'bookings';

  Future<void> _run() async {
    final ctrl = context.read<SupervisorController>();
    final result = await ctrl.loadReport(_selected);
    if (!mounted) return;
    if (result == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(ctrl.errorMessage ?? 'Report failed')),
      );
    } else {
      setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<SupervisorController>();
    final report = ctrl.lastReport ?? {};
    final summary = report['summary'];
    final rows = (report['rows'] as List?) ?? const [];
    return Scaffold(
      appBar: AppBar(title: const Text('Reports')),
      body: ListView(
      padding: const EdgeInsets.all(16),
      children: [
        DropdownButtonFormField<String>(
          initialValue: _selected,
          items: reports
              .map((name) => DropdownMenuItem(value: name, child: Text(name)))
              .toList(),
          onChanged: (value) => setState(() => _selected = value ?? _selected),
          decoration: const InputDecoration(labelText: 'Report'),
        ),
        const SizedBox(height: 12),
        ElevatedButton(
          onPressed: ctrl.busy ? null : _run,
          child: ctrl.busy
              ? const SizedBox(
                  width: 22,
                  height: 22,
                  child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                )
              : const Text('Run report'),
        ),
        const SizedBox(height: 8),
        Text(
          'CSV export remains on the /admin website for spreadsheet handoff.',
          style: TextStyle(color: Colors.grey.shade700),
        ),
        if (ctrl.errorMessage != null) ...[
          const SizedBox(height: 12),
          Text(ctrl.errorMessage!, style: TextStyle(color: Colors.red.shade700)),
        ],
        if (summary != null) ...[
          const SizedBox(height: 16),
          const Text('Summary', style: TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text('$summary'),
            ),
          ),
        ],
        if (rows.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text('Rows (${rows.length})', style: const TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          ...rows.take(40).whereType<Map>().map(
                (row) => Card(
                  child: ListTile(
                    title: Text(row.values.take(2).join(' · ')),
                    subtitle: Text(row.entries.map((e) => '${e.key}: ${e.value}').join(' · ')),
                  ),
                ),
              ),
        ],
      ],
      ),
    );
  }
}
