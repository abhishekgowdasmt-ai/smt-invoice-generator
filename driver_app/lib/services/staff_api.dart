import 'api_client.dart';

class StaffSession {
  StaffSession({
    required this.email,
    required this.role,
    required this.canOd,
    required this.token,
  });

  final String email;
  final String role;
  final bool canOd;
  final String token;

  factory StaffSession.fromJson(Map<String, dynamic> json, {String? token}) {
    final resolvedToken = token ?? json['token'] as String? ?? '';
    return StaffSession(
      email: json['email'] as String? ?? '',
      role: json['role'] as String? ?? '',
      canOd: json['can_od'] == true,
      token: resolvedToken,
    );
  }
}

class StaffApi {
  StaffApi(this._client);

  final ApiClient _client;

  Future<Map<String, dynamic>> loginOptions() {
    return _client.get('/api/admin/mobile/login-options', auth: false);
  }

  Future<StaffSession> localLogin(String email) async {
    final json = await _client.post(
      '/api/admin/mobile/local-login',
      auth: false,
      body: {'email': email},
    );
    final token = json['token'] as String?;
    if (token == null || token.isEmpty) {
      throw ApiException('Supervisor login did not return a session token.');
    }
    return StaffSession.fromJson(json, token: token);
  }

  Future<StaffSession> googleLogin(String idToken) async {
    final json = await _client.post(
      '/api/admin/mobile/google',
      auth: false,
      body: {'id_token': idToken},
    );
    final token = json['token'] as String?;
    if (token == null || token.isEmpty) {
      throw ApiException('Supervisor login did not return a session token.');
    }
    return StaffSession.fromJson(json, token: token);
  }

  Future<StaffSession> me() async {
    final json = await _client.get('/api/admin/me');
    if (json['authenticated'] != true) {
      throw ApiException('Supervisor session is not active.', statusCode: 401);
    }
    return StaffSession.fromJson(json, token: _client.currentToken);
  }

  Future<void> logout() async {
    try {
      await _client.post('/api/admin/logout');
    } on ApiException {
      // Local sign-out still proceeds.
    }
  }
}
