import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/auth_controller.dart';
import '../state/supervisor_controller.dart';
import '../widgets/async_body.dart';
import '../widgets/status_chip.dart';

class SupervisorMastersScreen extends StatefulWidget {
  const SupervisorMastersScreen({super.key});

  @override
  State<SupervisorMastersScreen> createState() =>
      _SupervisorMastersScreenState();
}

class _SupervisorMastersScreenState extends State<SupervisorMastersScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabs;

  @override
  void initState() {
    super.initState();
    _tabs = TabController(length: 3, vsync: this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<SupervisorController>().refreshMasters();
    });
  }

  @override
  void dispose() {
    _tabs.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<SupervisorController>();
    final canOwner =
        context.watch<AuthController>().staffProfile?.canOd == true;
    return Column(
      children: [
        TabBar(
          controller: _tabs,
          tabs: const [
            Tab(text: 'Drivers'),
            Tab(text: 'Vehicles'),
            Tab(text: 'Companies'),
          ],
        ),
        Expanded(
          child: TabBarView(
            controller: _tabs,
            children: [
              AsyncBody(
                busy: ctrl.busy,
                errorMessage: ctrl.errorMessage,
                onRetry: () => ctrl.refreshMasters(),
                empty: ctrl.drivers.isEmpty,
                emptyMessage: 'No drivers visible under your permissions.',
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: ctrl.drivers.map((driver) {
                    return Card(
                      child: ListTile(
                        title: Text('${driver['display_name'] ?? 'Driver'}'),
                        subtitle: Text(
                          [
                                driver['phone'],
                                driver['verification_status'],
                                driver['active'] == true
                                    ? 'active'
                                    : 'inactive',
                              ]
                              .where((e) => e != null && '$e'.isNotEmpty)
                              .join(' · '),
                        ),
                        trailing: StatusChip(
                          '${driver['verification_status'] ?? ''}',
                          status: '${driver['verification_status'] ?? ''}',
                        ),
                        onTap: () => _openDriver(driver, canOwner: canOwner),
                      ),
                    );
                  }).toList(),
                ),
              ),
              AsyncBody(
                busy: ctrl.busy,
                errorMessage: ctrl.errorMessage,
                onRetry: () => ctrl.refreshMasters(),
                empty: ctrl.vehicles.isEmpty,
                emptyMessage: 'No vehicles visible under your permissions.',
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: ctrl.vehicles
                      .map(
                        (vehicle) => Card(
                          child: ListTile(
                            title: Text(
                              '${vehicle['registration_number'] ?? vehicle['id']}',
                            ),
                            subtitle: Text(
                              [vehicle['model'], vehicle['status']]
                                  .where((e) => e != null && '$e'.isNotEmpty)
                                  .join(' · '),
                            ),
                          ),
                        ),
                      )
                      .toList(),
                ),
              ),
              AsyncBody(
                busy: ctrl.busy,
                errorMessage: ctrl.errorMessage,
                onRetry: () => ctrl.refreshMasters(),
                empty: ctrl.companies.isEmpty,
                emptyMessage: 'No companies visible under your permissions.',
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: ctrl.companies
                      .map(
                        (company) => Card(
                          child: ListTile(
                            title: Text('${company['name'] ?? company['id']}'),
                            subtitle: Text('ID ${company['id']}'),
                            onTap: () => _openCompany(company),
                          ),
                        ),
                      )
                      .toList(),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Future<void> _openDriver(
    Map<String, dynamic> driver, {
    required bool canOwner,
  }) async {
    final ctrl = context.read<SupervisorController>();
    final id = '${driver['id']}';
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (context) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  '${driver['display_name']}',
                  style: const TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                Text('${driver['phone'] ?? ''}'),
                const SizedBox(height: 12),
                if (canOwner) ...[
                  ElevatedButton(
                    onPressed: () async {
                      final ok = await ctrl.reviewDriver(
                        id,
                        'verified',
                        reason: 'Verified from SMT Mobile',
                      );
                      if (!mounted || !context.mounted) return;
                      Navigator.pop(context);
                      ScaffoldMessenger.of(this.context).showSnackBar(
                        SnackBar(
                          content: Text(
                            ok
                                ? 'Driver verified.'
                                : (ctrl.errorMessage ?? 'Failed'),
                          ),
                        ),
                      );
                      await ctrl.refreshMasters();
                    },
                    child: const Text('Verify driver'),
                  ),
                  OutlinedButton(
                    onPressed: () async {
                      final active = driver['active'] != true;
                      final ok = await ctrl.setDriverActive(
                        id,
                        active,
                        reason: active
                            ? 'Activated from SMT Mobile'
                            : 'Suspended from SMT Mobile',
                      );
                      if (!mounted || !context.mounted) return;
                      Navigator.pop(context);
                      ScaffoldMessenger.of(this.context).showSnackBar(
                        SnackBar(
                          content: Text(
                            ok
                                ? 'Driver updated.'
                                : (ctrl.errorMessage ?? 'Failed'),
                          ),
                        ),
                      );
                      await ctrl.refreshMasters();
                    },
                    child: Text(
                      driver['active'] == true ? 'Deactivate' : 'Activate',
                    ),
                  ),
                  OutlinedButton(
                    onPressed: () async {
                      final password = await _promptPassword();
                      if (!mounted || password == null || !context.mounted) {
                        return;
                      }
                      final ok = await ctrl.provisionDriverLogin(id, password);
                      if (!mounted || !context.mounted) return;
                      Navigator.pop(context);
                      ScaffoldMessenger.of(this.context).showSnackBar(
                        SnackBar(
                          content: Text(
                            ok
                                ? 'Login account provisioned.'
                                : (ctrl.errorMessage ?? 'Failed'),
                          ),
                        ),
                      );
                    },
                    child: const Text('Provision app login'),
                  ),
                ] else
                  Text(
                    'Owner-only actions (verify / activate / provision) are hidden for staff.',
                    style: TextStyle(color: Colors.grey.shade700),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }

  Future<String?> _promptPassword() async {
    final controller = TextEditingController();
    return showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Set driver password'),
        content: TextField(
          controller: controller,
          obscureText: true,
          decoration: const InputDecoration(
            labelText: 'Password (min 8 chars)',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          ElevatedButton(
            onPressed: () {
              final value = controller.text;
              if (value.length < 8) return;
              Navigator.pop(context, value);
            },
            child: const Text('Save'),
          ),
        ],
      ),
    );
  }

  Future<void> _openCompany(Map<String, dynamic> company) async {
    final ctrl = context.read<SupervisorController>();
    final settlement = await ctrl.companySettlement('${company['id']}');
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (context) {
        return Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '${company['name']}',
                style: const TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 8),
              Text('Settlement snapshot'),
              const SizedBox(height: 8),
              Text('${settlement ?? ctrl.errorMessage ?? 'Unavailable'}'),
            ],
          ),
        );
      },
    );
  }
}
