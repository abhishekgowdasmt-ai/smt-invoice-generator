import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../config/app_config.dart';
import '../state/auth_controller.dart';

class SupervisorLoginScreen extends StatefulWidget {
  const SupervisorLoginScreen({super.key});

  @override
  State<SupervisorLoginScreen> createState() => _SupervisorLoginScreenState();
}

class _SupervisorLoginScreenState extends State<SupervisorLoginScreen> {
  bool _loadingOptions = true;
  bool _googleLogin = false;
  bool _localLogin = false;
  List<String> _localStaff = const [];
  String? _selectedEmail;
  String? _optionsError;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _loadOptions());
  }

  Future<void> _loadOptions() async {
    final auth = context.read<AuthController>();
    final options = await auth.supervisorLoginOptions();
    if (!mounted) return;
    if (options == null) {
      setState(() {
        _loadingOptions = false;
        _optionsError = auth.errorMessage ?? 'Could not load supervisor login options.';
      });
      return;
    }
    final staff = (options['local_staff'] as List?)?.whereType<String>().toList() ?? <String>[];
    setState(() {
      _loadingOptions = false;
      _googleLogin = options['google_login'] == true;
      _localLogin = options['local_login'] == true;
      _localStaff = staff;
      _selectedEmail = staff.isNotEmpty ? staff.first : null;
      _optionsError = null;
    });
  }

  Future<void> _submitLocal() async {
    final email = _selectedEmail;
    if (email == null || email.isEmpty) return;
    final auth = context.read<AuthController>();
    final ok = await auth.supervisorLocalLogin(email);
    if (!ok && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(auth.errorMessage ?? 'Supervisor sign-in failed')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    return Scaffold(
      body: Container(
        decoration: const BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [Color(0xFF1B4332), Color(0xFF2D6A4F), Color(0xFFF7F3EB)],
            stops: [0, 0.45, 0.45],
          ),
        ),
        child: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Text(
                      AppConfig.appName,
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 28,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 8),
                    const Text(
                      'Supervisor sign-in',
                      textAlign: TextAlign.center,
                      style: TextStyle(color: Colors.white70, fontSize: 16),
                    ),
                    const SizedBox(height: 28),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: _loadingOptions
                            ? const Padding(
                                padding: EdgeInsets.symmetric(vertical: 24),
                                child: Center(child: CircularProgressIndicator()),
                              )
                            : Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  Text(
                                    'Owner and authorized SMT staff only. There is no public registration.',
                                    style: TextStyle(color: Colors.grey.shade700, height: 1.35),
                                  ),
                                  const SizedBox(height: 16),
                                  if (_optionsError != null)
                                    Text(
                                      _optionsError!,
                                      style: TextStyle(color: Colors.red.shade700),
                                    ),
                                  if (_localLogin) ...[
                                    DropdownButtonFormField<String>(
                                      initialValue: _selectedEmail,
                                      items: _localStaff
                                          .map(
                                            (email) => DropdownMenuItem(
                                              value: email,
                                              child: Text(email, overflow: TextOverflow.ellipsis),
                                            ),
                                          )
                                          .toList(),
                                      onChanged: auth.busy
                                          ? null
                                          : (value) => setState(() => _selectedEmail = value),
                                      decoration: const InputDecoration(
                                        labelText: 'Approved staff email',
                                      ),
                                    ),
                                    const SizedBox(height: 16),
                                    ElevatedButton(
                                      onPressed: auth.busy || _selectedEmail == null
                                          ? null
                                          : _submitLocal,
                                      child: auth.busy
                                          ? const SizedBox(
                                              height: 22,
                                              width: 22,
                                              child: CircularProgressIndicator(
                                                strokeWidth: 2,
                                                color: Colors.white,
                                              ),
                                            )
                                          : const Text('Continue as supervisor'),
                                    ),
                                  ],
                                  if (_googleLogin) ...[
                                    const SizedBox(height: 8),
                                    Text(
                                      'Google Sign-In is configured on the server. '
                                      'Use an approved SMT Gmail. Native Google button wiring '
                                      'uses POST /api/admin/mobile/google with a verified ID token.',
                                      style: TextStyle(color: Colors.grey.shade700, height: 1.35),
                                    ),
                                    const SizedBox(height: 12),
                                    OutlinedButton(
                                      onPressed: null,
                                      child: const Text('Google Sign-In (configure client next)'),
                                    ),
                                  ],
                                  if (!_localLogin && !_googleLogin)
                                    Text(
                                      'Supervisor mobile login is not available on this host yet. '
                                      'Enable Google Sign-In, or set SMT_MOBILE_LOCAL_LOGIN=yes for trusted LAN testing.',
                                      style: TextStyle(color: Colors.red.shade700, height: 1.35),
                                    ),
                                  TextButton(
                                    onPressed: auth.busy ? null : () => auth.backToRoleSelect(),
                                    child: const Text('Back'),
                                  ),
                                ],
                              ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
