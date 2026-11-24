import 'package:flutter_secure_storage/flutter_secure_storage.dart';

enum SessionMode { none, driver, supervisor }

class AuthStorage {
  AuthStorage({FlutterSecureStorage? storage})
      : _storage = storage ??
            const FlutterSecureStorage(
              aOptions: AndroidOptions(encryptedSharedPreferences: true),
            );

  static const _driverTokenKey = 'smt_driver_token';
  static const _staffTokenKey = 'smt_staff_token';
  static const _modeKey = 'smt_session_mode';

  final FlutterSecureStorage _storage;

  Future<void> saveDriverToken(String token) async {
    await _storage.delete(key: _staffTokenKey);
    await _storage.write(key: _driverTokenKey, value: token);
    await _storage.write(key: _modeKey, value: SessionMode.driver.name);
  }

  Future<void> saveStaffToken(String token) async {
    await _storage.delete(key: _driverTokenKey);
    await _storage.write(key: _staffTokenKey, value: token);
    await _storage.write(key: _modeKey, value: SessionMode.supervisor.name);
  }

  /// Legacy single-key write used by older builds.
  Future<void> saveToken(String token) => saveDriverToken(token);

  Future<String?> readDriverToken() => _storage.read(key: _driverTokenKey);

  Future<String?> readStaffToken() => _storage.read(key: _staffTokenKey);

  Future<String?> readToken() async {
    final mode = await readMode();
    if (mode == SessionMode.supervisor) {
      return readStaffToken();
    }
    if (mode == SessionMode.driver) {
      return readDriverToken();
    }
    final legacy = await _storage.read(key: _driverTokenKey);
    return legacy;
  }

  Future<SessionMode> readMode() async {
    final raw = await _storage.read(key: _modeKey);
    if (raw == SessionMode.supervisor.name) return SessionMode.supervisor;
    if (raw == SessionMode.driver.name) return SessionMode.driver;
    final legacy = await _storage.read(key: _driverTokenKey);
    if (legacy != null && legacy.isNotEmpty) return SessionMode.driver;
    return SessionMode.none;
  }

  Future<void> clear() async {
    await _storage.delete(key: _driverTokenKey);
    await _storage.delete(key: _staffTokenKey);
    await _storage.delete(key: _modeKey);
  }
}
