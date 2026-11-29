import 'package:flutter/foundation.dart';

import '../models/driver_profile.dart';
import '../models/staff_profile.dart';
import '../services/api_client.dart';
import '../services/auth_storage.dart';
import '../services/driver_api.dart';
import '../services/staff_api.dart';

enum AuthStatus { unknown, retryRestore, signedOut, signedIn }

enum AppRole { none, driver, supervisor }

enum LoginGate { choose, driver, supervisor }

class AuthController extends ChangeNotifier {
  AuthController({
    required ApiClient apiClient,
    required this._storage,
    DriverApi? driverApi,
    StaffApi? staffApi,
  })  : _apiClient = apiClient,
        _api = driverApi ?? DriverApi(apiClient),
        _staffApi = staffApi ?? StaffApi(apiClient);

  final ApiClient _apiClient;
  final AuthStorage _storage;
  final DriverApi _api;
  final StaffApi _staffApi;

  AuthStatus status = AuthStatus.unknown;
  AppRole role = AppRole.none;
  LoginGate gate = LoginGate.choose;
  DriverProfile? profile;
  StaffProfile? staffProfile;
  String? errorMessage;
  bool busy = false;

  Future<void> restoreSession() async {
    status = AuthStatus.unknown;
    notifyListeners();
    final mode = await _storage.readMode();
    if (mode == SessionMode.none) {
      status = AuthStatus.signedOut;
      role = AppRole.none;
      gate = LoginGate.choose;
      notifyListeners();
      return;
    }
    final token = await _storage.readToken();
    if (token == null || token.isEmpty) {
      await _storage.clear();
      status = AuthStatus.signedOut;
      role = AppRole.none;
      gate = LoginGate.choose;
      notifyListeners();
      return;
    }
    _apiClient.setToken(token);
    try {
      if (mode == SessionMode.supervisor) {
        final session = await _staffApi.me();
        staffProfile = StaffProfile.fromSession(
          email: session.email,
          role: session.role,
          canOd: session.canOd,
        );
        profile = null;
        role = AppRole.supervisor;
        gate = LoginGate.supervisor;
      } else {
        profile = await _api.profile();
        staffProfile = null;
        role = AppRole.driver;
        gate = LoginGate.driver;
      }
      status = AuthStatus.signedIn;
      errorMessage = null;
    } on ApiException catch (error) {
      final rejected = error.statusCode == 401 || error.statusCode == 403;
      if (rejected) await _storage.clear();
      _apiClient.setToken(null);
      profile = null;
      staffProfile = null;
      role = AppRole.none;
      status = rejected ? AuthStatus.signedOut : AuthStatus.retryRestore;
      gate = mode == SessionMode.supervisor ? LoginGate.supervisor : LoginGate.driver;
      errorMessage = error.statusCode == 401 ? null : error.message;
    }
    notifyListeners();
  }

  void openDriverLogin() {
    gate = LoginGate.driver;
    errorMessage = null;
    notifyListeners();
  }

  void openSupervisorLogin() {
    gate = LoginGate.supervisor;
    errorMessage = null;
    notifyListeners();
  }

  void backToRoleSelect() {
    gate = LoginGate.choose;
    errorMessage = null;
    notifyListeners();
  }

  Future<bool> login(String phone, String password) async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      final result = await _api.login(phone, password);
      return await _completeDriverLogin(result);
    } on ApiException catch (error) {
      errorMessage = error.message;
      status = AuthStatus.signedOut;
      role = AppRole.none;
      busy = false;
      notifyListeners();
      return false;
    }
  }

  Future<Map<String, dynamic>?> requestOtp(String phone, String purpose) async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      final result = await _api.requestOtp(phone, purpose);
      busy = false;
      notifyListeners();
      return result;
    } on ApiException catch (error) {
      errorMessage = error.message;
      busy = false;
      notifyListeners();
      return null;
    }
  }

  Future<bool> loginWithOtp(String phone, String code) async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      final result = await _api.loginWithOtp(phone, code);
      return await _completeDriverLogin(result);
    } on ApiException catch (error) {
      errorMessage = error.message;
      status = AuthStatus.signedOut;
      role = AppRole.none;
      busy = false;
      notifyListeners();
      return false;
    }
  }

  Future<bool> resetPasswordWithOtp({
    required String phone,
    required String code,
    required String newPassword,
  }) async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      await _api.resetPasswordWithOtp(
        phone: phone,
        code: code,
        newPassword: newPassword,
      );
      busy = false;
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      errorMessage = error.message;
      busy = false;
      notifyListeners();
      return false;
    }
  }

  Future<Map<String, dynamic>?> supervisorLoginOptions() async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      final result = await _staffApi.loginOptions();
      busy = false;
      notifyListeners();
      return result;
    } on ApiException catch (error) {
      errorMessage = error.message;
      busy = false;
      notifyListeners();
      return null;
    }
  }

  Future<bool> supervisorLocalLogin(String email) async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      final session = await _staffApi.localLogin(email);
      await _storage.clear();
      await _storage.saveStaffToken(session.token);
      _apiClient.setToken(session.token);
      staffProfile = StaffProfile.fromSession(
        email: session.email,
        role: session.role,
        canOd: session.canOd,
      );
      profile = null;
      role = AppRole.supervisor;
      gate = LoginGate.supervisor;
      status = AuthStatus.signedIn;
      busy = false;
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      errorMessage = error.message;
      status = AuthStatus.signedOut;
      role = AppRole.none;
      busy = false;
      notifyListeners();
      return false;
    }
  }

  Future<bool> supervisorGoogleLogin(String idToken) async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      final session = await _staffApi.googleLogin(idToken);
      await _storage.clear();
      await _storage.saveStaffToken(session.token);
      _apiClient.setToken(session.token);
      staffProfile = StaffProfile.fromSession(
        email: session.email,
        role: session.role,
        canOd: session.canOd,
      );
      profile = null;
      role = AppRole.supervisor;
      gate = LoginGate.supervisor;
      status = AuthStatus.signedIn;
      busy = false;
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      errorMessage = error.message;
      status = AuthStatus.signedOut;
      role = AppRole.none;
      busy = false;
      notifyListeners();
      return false;
    }
  }

  Future<bool> _completeDriverLogin(Map<String, dynamic> result) async {
    final token = result['token'] as String?;
    if (token == null || token.isEmpty) {
      throw ApiException('Login did not return a session token.');
    }
    await _storage.clear();
    await _storage.saveDriverToken(token);
    _apiClient.setToken(token);
    profile = await _api.profile();
    staffProfile = null;
    role = AppRole.driver;
    gate = LoginGate.driver;
    status = AuthStatus.signedIn;
    busy = false;
    notifyListeners();
    return true;
  }

  Future<void> logout() async {
    final currentRole = role;
    if (currentRole == AppRole.supervisor) {
      await _staffApi.logout();
    } else if (currentRole == AppRole.driver) {
      await _api.logout();
    }
    await _storage.clear();
    _apiClient.setToken(null);
    profile = null;
    staffProfile = null;
    role = AppRole.none;
    status = AuthStatus.signedOut;
    gate = LoginGate.choose;
    errorMessage = null;
    notifyListeners();
  }

  Future<void> switchAccount() async {
    await logout();
  }

  void handleUnauthorized() {
    // restoreSession handles a rejected stored token before showing sign-in.
    if (status == AuthStatus.unknown) return;
    final previousGate = role == AppRole.supervisor ? LoginGate.supervisor : LoginGate.driver;
    _storage.clear();
    _apiClient.setToken(null);
    profile = null;
    staffProfile = null;
    role = AppRole.none;
    status = AuthStatus.signedOut;
    gate = previousGate;
    errorMessage = 'Session expired. Sign in again.';
    notifyListeners();
  }
}
