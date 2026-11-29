import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/supervisor_controller.dart';
import '../widgets/async_body.dart';
import '../widgets/status_chip.dart';

class SupervisorFinanceScreen extends StatefulWidget {
  const SupervisorFinanceScreen({super.key});

  @override
  State<SupervisorFinanceScreen> createState() =>
      _SupervisorFinanceScreenState();
}

class _SupervisorFinanceScreenState extends State<SupervisorFinanceScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabs;

  @override
  void initState() {
    super.initState();
    _tabs = TabController(length: 3, vsync: this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<SupervisorController>().refreshFinance();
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
    final dash = ctrl.financeDashboard;
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                children: [
                  _kv(
                    'Outstanding',
                    dash['outstanding'] ?? dash['total_outstanding'],
                  ),
                  _kv(
                    'Collected',
                    dash['collected'] ?? dash['total_collected'],
                  ),
                  _kv(
                    'Pending payouts',
                    dash['pending_payouts'] ?? dash['payouts_pending'],
                  ),
                  _kv('Expenses', dash['expenses'] ?? dash['total_expenses']),
                ],
              ),
            ),
          ),
        ),
        TabBar(
          controller: _tabs,
          tabs: const [
            Tab(text: 'Invoices'),
            Tab(text: 'Payouts'),
            Tab(text: 'Expenses'),
          ],
        ),
        Expanded(
          child: TabBarView(
            controller: _tabs,
            children: [
              AsyncBody(
                busy: ctrl.busy,
                errorMessage: ctrl.errorMessage,
                onRetry: () => ctrl.refreshFinance(),
                empty: ctrl.invoices.isEmpty,
                emptyMessage: 'No invoices in range.',
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: ctrl.invoices.map((invoice) {
                    final id = '${invoice['id']}';
                    final status = '${invoice['status'] ?? ''}';
                    return Card(
                      child: ListTile(
                        title: Text(
                          invoice['invoice_number']?.toString() ?? id,
                        ),
                        subtitle: Text(
                          [
                                invoice['company_name'] ??
                                    invoice['company_id'],
                                invoice['total_amount'] ?? invoice['amount'],
                              ]
                              .where((e) => e != null && '$e'.isNotEmpty)
                              .join(' · '),
                        ),
                        trailing: StatusChip(status, status: status),
                        onTap: () => _invoiceActions(id, status),
                      ),
                    );
                  }).toList(),
                ),
              ),
              AsyncBody(
                busy: ctrl.busy,
                errorMessage: ctrl.errorMessage,
                onRetry: () => ctrl.refreshFinance(),
                empty: ctrl.payouts.isEmpty,
                emptyMessage: 'No payouts in range.',
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: ctrl.payouts.map((payout) {
                    final id = '${payout['id']}';
                    final status = '${payout['status'] ?? ''}';
                    final reviewPending = payout['round_trip_review_pending'] == true;
                    return Card(
                      child: ListTile(
                        title: Text(payout['driver_name']?.toString() ?? id),
                        subtitle: Text(
                          [payout['amount'], status, if (reviewPending) 'Review the round trip in Finance on the supervisor website.']
                              .where((e) => e != null && '$e'.isNotEmpty)
                              .join(' · '),
                        ),
                        trailing: status == 'pending' && !reviewPending
                            ? TextButton(
                                onPressed: ctrl.busy
                                    ? null
                                    : () async {
                                        final messenger = ScaffoldMessenger.of(
                                          context,
                                        );
                                        final ok = await ctrl.updatePayout(id, {
                                          'status': 'paid',
                                        });
                                        if (!mounted) return;
                                        messenger.showSnackBar(
                                          SnackBar(
                                            content: Text(
                                              ok
                                                  ? 'Marked paid.'
                                                  : (ctrl.errorMessage ??
                                                        'Failed'),
                                            ),
                                          ),
                                        );
                                        await ctrl.refreshFinance();
                                      },
                                child: const Text('Mark paid'),
                              )
                            : StatusChip(status, status: status),
                      ),
                    );
                  }).toList(),
                ),
              ),
              AsyncBody(
                busy: ctrl.busy,
                errorMessage: ctrl.errorMessage,
                onRetry: () => ctrl.refreshFinance(),
                empty: ctrl.expenses.isEmpty,
                emptyMessage: 'No expenses in range.',
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: ctrl.expenses
                      .map(
                        (expense) => Card(
                          child: ListTile(
                            title: Text(
                              '${expense['category'] ?? expense['id']}',
                            ),
                            subtitle: Text(
                              [
                                    expense['amount'],
                                    expense['status'],
                                    expense['notes'],
                                  ]
                                  .where((e) => e != null && '$e'.isNotEmpty)
                                  .join(' · '),
                            ),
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

  Future<void> _invoiceActions(String id, String status) async {
    final ctrl = context.read<SupervisorController>();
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
                if (status == 'draft' || status == 'open')
                  ElevatedButton(
                    onPressed: () async {
                      final ok = await ctrl.issueInvoice(id);
                      if (!mounted || !context.mounted) return;
                      Navigator.pop(context);
                      ScaffoldMessenger.of(this.context).showSnackBar(
                        SnackBar(
                          content: Text(
                            ok
                                ? 'Invoice issued.'
                                : (ctrl.errorMessage ?? 'Failed'),
                          ),
                        ),
                      );
                      await ctrl.refreshFinance();
                    },
                    child: const Text('Issue invoice'),
                  ),
                OutlinedButton(
                  onPressed: () async {
                    final ok = await ctrl.voidInvoice(id);
                    if (!mounted || !context.mounted) return;
                    Navigator.pop(context);
                    ScaffoldMessenger.of(this.context).showSnackBar(
                      SnackBar(
                        content: Text(
                          ok
                              ? 'Invoice voided.'
                              : (ctrl.errorMessage ?? 'Failed'),
                        ),
                      ),
                    );
                    await ctrl.refreshFinance();
                  },
                  child: const Text('Void invoice'),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _kv(String label, Object? value) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Row(
        children: [
          Expanded(child: Text(label)),
          Text(
            '${value ?? '—'}',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
        ],
      ),
    );
  }
}
