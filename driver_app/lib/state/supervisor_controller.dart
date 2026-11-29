import 'package:flutter/foundation.dart';

import '../services/api_client.dart';
import '../services/supervisor_api.dart';

class SupervisorController extends ChangeNotifier {
  SupervisorController(this._api);

  final SupervisorApi _api;

  bool busy = false;
  String? errorMessage;
  Map<String, dynamic> opsDashboard = {};
  Map<String, dynamic> financeDashboard = {};
  List<Map<String, dynamic>> bookings = [];
  List<Map<String, dynamic>> drivers = [];
  List<Map<String, dynamic>> vehicles = [];
  List<Map<String, dynamic>> assignableDrivers = [];
  List<Map<String, dynamic>> assignableVehicles = [];
  List<Map<String, dynamic>> companies = [];
  List<Map<String, dynamic>> branches = [];
  List<Map<String, dynamic>> invoices = [];
  List<Map<String, dynamic>> payouts = [];
  List<Map<String, dynamic>> expenses = [];
  List<Map<String, dynamic>> notifications = [];
  int unreadNotifications = 0;
  Map<String, dynamic>? lastReport;

  void resetSession() {
    busy = false;
    errorMessage = null;
    opsDashboard = {};
    financeDashboard = {};
    bookings = [];
    drivers = [];
    vehicles = [];
    assignableDrivers = [];
    assignableVehicles = [];
    companies = [];
    branches = [];
    invoices = [];
    payouts = [];
    expenses = [];
    notifications = [];
    unreadNotifications = 0;
    lastReport = null;
    notifyListeners();
  }

  Future<T?> _run<T>(Future<T> Function() work) async {
    busy = true;
    errorMessage = null;
    notifyListeners();
    try {
      final result = await work();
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

  Future<void> refreshHome() async {
    await _run(() async {
      final results = await Future.wait([
        _api.operationsDashboard(),
        _api.financeDashboard(),
        _api.notifications(),
        _api.branches(),
      ]);
      opsDashboard = results[0] as Map<String, dynamic>;
      financeDashboard = results[1] as Map<String, dynamic>;
      final notices = results[2] as Map<String, dynamic>;
      notifications = ((notices['notifications'] as List?) ?? const [])
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
      unreadNotifications = (notices['unread_count'] as num?)?.toInt() ?? 0;
      branches = results[3] as List<Map<String, dynamic>>;
      return null;
    });
  }

  Future<void> refreshBookings({
    String? status,
    String? origin,
    String? tripDate,
    String? search,
  }) async {
    await _run(() async {
      bookings = await _api.bookings(
        status: status,
        origin: origin,
        tripDate: tripDate,
        search: search,
      );
      return null;
    });
  }

  Future<void> refreshMasters() async {
    await _run(() async {
      final assignable = await Future.wait([
        _api.assignableDrivers(),
        _api.assignableVehicles(),
      ]);
      assignableDrivers = assignable[0];
      assignableVehicles = assignable[1];
      try {
        drivers = await _api.drivers();
      } on ApiException {
        drivers = List<Map<String, dynamic>>.from(assignableDrivers);
      }
      try {
        vehicles = await _api.vehicles();
      } on ApiException {
        vehicles = List<Map<String, dynamic>>.from(assignableVehicles);
      }
      try {
        companies = await _api.companies();
      } on ApiException {
        companies = const [];
      }
      return null;
    });
  }

  Future<void> refreshAssignable() async {
    await _run(() async {
      final results = await Future.wait([
        _api.assignableDrivers(),
        _api.assignableVehicles(),
      ]);
      assignableDrivers = results[0];
      assignableVehicles = results[1];
      return null;
    });
  }

  Future<void> refreshFinance() async {
    await _run(() async {
      final results = await Future.wait([
        _api.financeDashboard(),
        _api.invoices(),
        _api.payouts(),
        _api.expenses(),
      ]);
      financeDashboard = results[0] as Map<String, dynamic>;
      invoices = results[1] as List<Map<String, dynamic>>;
      payouts = results[2] as List<Map<String, dynamic>>;
      expenses = results[3] as List<Map<String, dynamic>>;
      return null;
    });
  }

  Future<void> refreshNotifications() async {
    await _run(() async {
      final notices = await _api.notifications();
      notifications = ((notices['notifications'] as List?) ?? const [])
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
      unreadNotifications = (notices['unread_count'] as num?)?.toInt() ?? 0;
      return null;
    });
  }

  Future<bool> markNotificationRead(String id) async {
    final ok = await _run(() async {
      await _api.markNotificationRead(id);
      await refreshNotifications();
      return true;
    });
    return ok == true;
  }

  Future<Map<String, dynamic>?> createBooking(Map<String, dynamic> body) {
    return _run(() => _api.createBooking(body));
  }

  Future<Map<String, dynamic>?> assign(
    String bookingId, {
    required String driverId,
    String? vehicleId,
    bool sendMessage = false,
  }) {
    return _run(() => _api.assignBooking(
          bookingId,
          driverId: driverId,
          vehicleId: vehicleId,
          sendMessage: sendMessage,
        ));
  }

  Future<Map<String, dynamic>?> reassign(
    String bookingId, {
    required String driverId,
    String? vehicleId,
    bool sendMessage = false,
  }) {
    return _run(() => _api.reassignBooking(
          bookingId,
          driverId: driverId,
          vehicleId: vehicleId,
          sendMessage: sendMessage,
        ));
  }

  Future<bool> cancelBooking(String id) async {
    final result = await _run(() => _api.cancelBooking(id));
    return result != null;
  }

  Future<bool> startBooking(String id) async {
    final result = await _run(() => _api.startBooking(id));
    return result != null;
  }

  Future<bool> completeBooking(String id) async {
    final result = await _run(() => _api.completeBooking(id));
    return result != null;
  }

  Future<bool> unassignBooking(String id) async {
    final result = await _run(() => _api.unassignBooking(id));
    return result != null;
  }

  Future<Map<String, dynamic>?> bookingAssignment(String bookingId) {
    return _run(() => _api.bookingAssignment(bookingId));
  }

  Future<List<Map<String, dynamic>>> bookingHistory(String bookingId) async {
    final result = await _run(() => _api.bookingAssignments(bookingId));
    return result ?? const [];
  }

  Future<bool> reviewDriver(String id, String decision, {String? reason}) async {
    final result = await _run(() => _api.reviewDriver(id, decision: decision, reason: reason));
    return result != null;
  }

  Future<bool> setDriverActive(String id, bool active, {String? reason}) async {
    final result = await _run(() => _api.setDriverActive(id, active: active, reason: reason));
    return result != null;
  }

  Future<bool> provisionDriverLogin(String id, String password) async {
    final result = await _run(() => _api.provisionDriverLogin(id, password: password));
    return result != null;
  }

  Future<bool> issueInvoice(String id) async {
    final result = await _run(() => _api.issueInvoice(id));
    return result != null;
  }

  Future<bool> voidInvoice(String id) async {
    final result = await _run(() => _api.voidInvoice(id));
    return result != null;
  }

  Future<bool> updatePayout(String id, Map<String, dynamic> body) async {
    final result = await _run(() => _api.updatePayout(id, body));
    return result != null;
  }

  Future<Map<String, dynamic>?> loadReport(String name, {Map<String, String>? filters}) async {
    final result = await _run(() => _api.report(name, filters: filters));
    if (result != null) lastReport = result;
    return result;
  }

  Future<Map<String, dynamic>?> companySettlement(String companyId) {
    return _run(() => _api.companySettlement(companyId));
  }
}
