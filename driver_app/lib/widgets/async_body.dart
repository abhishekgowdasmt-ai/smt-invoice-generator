import 'package:material_ui/material_ui.dart';

class AsyncBody extends StatelessWidget {
  const AsyncBody({
    super.key,
    required this.busy,
    required this.child,
    this.errorMessage,
    this.onRetry,
    this.empty = false,
    this.emptyMessage = 'Nothing to show yet.',
  });

  final bool busy;
  final Widget child;
  final String? errorMessage;
  final VoidCallback? onRetry;
  final bool empty;
  final String emptyMessage;

  @override
  Widget build(BuildContext context) {
    if (busy && empty) {
      return const Center(child: CircularProgressIndicator());
    }
    return RefreshIndicator(
      onRefresh: () async => onRetry?.call(),
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(16),
        children: [
          if (errorMessage != null) ...[
            Card(
              color: const Color(0xFFFFF1F0),
              child: ListTile(
                leading: const Icon(Icons.error_outline, color: Color(0xFFB42318)),
                title: Text(errorMessage!),
                trailing: onRetry == null
                    ? null
                    : TextButton(onPressed: onRetry, child: const Text('Retry')),
              ),
            ),
            const SizedBox(height: 12),
          ],
          if (busy) ...[
            const LinearProgressIndicator(minHeight: 2),
            const SizedBox(height: 8),
          ],
          if (empty && errorMessage == null)
            Padding(
              padding: const EdgeInsets.only(top: 48),
              child: Center(
                child: Text(
                  emptyMessage,
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Colors.grey.shade700),
                ),
              ),
            )
          else
            child,
        ],
      ),
    );
  }
}

class MetricTile extends StatelessWidget {
  const MetricTile(this.label, this.value, {super.key, this.onTap});

  final String label;
  final Object? value;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('$value', style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
              const SizedBox(height: 4),
              Text(label, style: TextStyle(color: Colors.grey.shade700, fontSize: 13)),
            ],
          ),
        ),
      ),
    );
  }
}
