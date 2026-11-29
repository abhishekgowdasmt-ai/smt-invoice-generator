import 'api_client.dart';

class SupervisorApi {
  SupervisorApi(this._client);

  final ApiClient _client;

  Future<Map<String, dynamic>> _data(Map<String, dynamic> json) {
    final data = json['data'];
    if (data is Map<String, dynamic>) return Future.value(data);
    return Future.value(json);
  }

  Future<List<Map<String, dynamic>>> _list(
    Map<String, dynamic> json, [
    String key = 'data',
  ]) async {
    final raw = json[key] ?? json['data'];
    if (raw is List) {
      return raw
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
    }
    if (raw is Map<String, dynamic> && raw[key] is List) {
      return (raw[key] as List)
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
    }
    return [];
  }

  Future<Map<String, dynamic>> operationsDashboard({String? branch}) async {
    final q = branch == null || branch.isEmpty
        ? ''
        : '?branch=${Uri.encodeQueryComponent(branch)}';
    return _data(await _client.get('/api/operations/dashboard$q'));
  }

  Future<Map<String, dynamic>> financeDashboard() async {
    return _data(await _client.get('/api/finance/dashboard'));
  }

  Future<List<Map<String, dynamic>>> branches() async {
    final json = await _client.get('/api/branches');
    return _list(json);
  }

  Future<List<Map<String, dynamic>>> bookings({
    String? status,
    String? origin,
    String? tripDate,
    String? search,
    String? branch,
  }) async {
    final params = <String, String>{};
    if (status != null && status.isNotEmpty) params['status'] = status;
    if (origin != null && origin.isNotEmpty) params['origin'] = origin;
    if (tripDate != null && tripDate.isNotEmpty) params['trip_date'] = tripDate;
    if (search != null && search.isNotEmpty) params['search'] = search;
    if (branch != null && branch.isNotEmpty) params['branch'] = branch;
    final q = params.isEmpty
        ? ''
        : '?${params.entries.map((e) => '${e.key}=${Uri.encodeQueryComponent(e.value)}').join('&')}';
    final json = await _client.get('/api/operations/bookings$q');
    return _list(json);
  }

  Future<Map<String, dynamic>> createBooking(Map<String, dynamic> body) async {
    return _data(await _client.post('/api/operations/bookings', body: body));
  }

  Future<Map<String, dynamic>> updateBooking(
    String id,
    Map<String, dynamic> body,
  ) async {
    return _data(
      await _client.patch('/api/operations/bookings/$id', body: body),
    );
  }

  Future<Map<String, dynamic>> assignBooking(
    String bookingId, {
    required String driverId,
    String? vehicleId,
    bool sendMessage = false,
  }) async {
    return _data(
      await _client.post(
        '/api/operations/bookings/$bookingId/assign',
        body: {
          'driver_id': driverId,
          if (vehicleId != null && vehicleId.isNotEmpty)
            'vehicle_id': vehicleId,
          'send_message': sendMessage,
        },
      ),
    );
  }

  Future<Map<String, dynamic>> reassignBooking(
    String bookingId, {
    required String driverId,
    String? vehicleId,
    bool sendMessage = false,
  }) async {
    return _data(
      await _client.post(
        '/api/operations/bookings/$bookingId/reassign',
        body: {
          'driver_id': driverId,
          if (vehicleId != null && vehicleId.isNotEmpty)
            'vehicle_id': vehicleId,
          'send_message': sendMessage,
        },
      ),
    );
  }

  Future<Map<String, dynamic>> unassignBooking(String bookingId) async {
    return _data(
      await _client.post('/api/operations/bookings/$bookingId/unassign'),
    );
  }

  Future<Map<String, dynamic>> cancelBooking(String bookingId) async {
    return _data(
      await _client.post('/api/operations/bookings/$bookingId/cancel'),
    );
  }

  Future<Map<String, dynamic>> startBooking(String bookingId) async {
    return _data(
      await _client.post('/api/operations/bookings/$bookingId/start'),
    );
  }

  Future<Map<String, dynamic>> completeBooking(String bookingId) async {
    return _data(
      await _client.post('/api/operations/bookings/$bookingId/complete'),
    );
  }

  Future<Map<String, dynamic>> bookingAssignment(String bookingId) async {
    return _data(
      await _client.get('/api/operations/bookings/$bookingId/assignment'),
    );
  }

  Future<List<Map<String, dynamic>>> bookingAssignments(
    String bookingId,
  ) async {
    final json = await _client.get(
      '/api/operations/bookings/$bookingId/assignments',
    );
    final data = json['data'];
    if (data is Map<String, dynamic> && data['assignments'] is List) {
      return (data['assignments'] as List)
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
    }
    return _list(json);
  }

  Future<List<Map<String, dynamic>>> assignableDrivers() async {
    final json = await _client.get('/api/operations/assignable-drivers');
    final data = json['data'];
    if (data is Map<String, dynamic> && data['drivers'] is List) {
      return (data['drivers'] as List)
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
    }
    return _list(json);
  }

  Future<List<Map<String, dynamic>>> assignableVehicles() async {
    final json = await _client.get('/api/operations/assignable-vehicles');
    final data = json['data'];
    if (data is Map<String, dynamic> && data['vehicles'] is List) {
      return (data['vehicles'] as List)
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
    }
    return _list(json);
  }

  Future<List<Map<String, dynamic>>> drivers() async {
    final json = await _client.get('/api/drivers');
    return _list(json);
  }

  Future<Map<String, dynamic>> driver(String id) async {
    return _data(await _client.get('/api/drivers/$id'));
  }

  Future<Map<String, dynamic>> reviewDriver(
    String id, {
    required String decision,
    String? reason,
  }) {
    return _client.post(
      '/api/drivers/$id/reviews',
      body: {'decision': decision, 'reason': ?reason},
    );
  }

  Future<Map<String, dynamic>> setDriverActive(
    String id, {
    required bool active,
    String? reason,
  }) {
    return _client.post(
      '/api/drivers/$id/active',
      body: {'active': active, 'reason': ?reason},
    );
  }

  Future<Map<String, dynamic>> provisionDriverLogin(
    String id, {
    required String password,
  }) {
    return _client.post(
      '/api/drivers/$id/login-account',
      body: {'password': password},
    );
  }

  Future<List<Map<String, dynamic>>> vehicles() async {
    final json = await _client.get('/api/vehicles');
    return _list(json);
  }

  Future<Map<String, dynamic>> vehicle(String id) async {
    return _data(await _client.get('/api/vehicles/$id'));
  }

  Future<List<Map<String, dynamic>>> companies() async {
    final json = await _client.get('/api/companies');
    return _list(json);
  }

  Future<Map<String, dynamic>> company(String id) async {
    return _data(await _client.get('/api/companies/$id'));
  }

  Future<List<Map<String, dynamic>>> companyClients(String companyId) async {
    final json = await _client.get('/api/companies/$companyId/clients');
    return _list(json);
  }

  Future<List<Map<String, dynamic>>> invoices() async {
    final json = await _client.get('/api/finance/invoices');
    return _list(json);
  }

  Future<Map<String, dynamic>> issueInvoice(String id) async {
    return _data(await _client.post('/api/finance/invoices/$id/issue'));
  }

  Future<Map<String, dynamic>> voidInvoice(String id) async {
    return _data(await _client.post('/api/finance/invoices/$id/void'));
  }

  Future<Map<String, dynamic>> recordPayment(
    String invoiceId,
    Map<String, dynamic> body,
  ) async {
    return _data(
      await _client.post(
        '/api/finance/invoices/$invoiceId/payments',
        body: body,
      ),
    );
  }

  Future<List<Map<String, dynamic>>> payouts() async {
    final json = await _client.get('/api/finance/payouts');
    return _list(json);
  }

  Future<Map<String, dynamic>> updatePayout(
    String id,
    Map<String, dynamic> body,
  ) async {
    return _data(await _client.patch('/api/finance/payouts/$id', body: body));
  }

  Future<List<Map<String, dynamic>>> expenses() async {
    final json = await _client.get('/api/finance/expenses');
    return _list(json);
  }

  Future<Map<String, dynamic>> companySettlement(String companyId) async {
    return _data(
      await _client.get('/api/finance/companies/$companyId/settlement'),
    );
  }

  Future<Map<String, dynamic>> notifications() async {
    return _data(await _client.get('/api/operations/notifications'));
  }

  Future<void> markNotificationRead(String id) async {
    await _client.post('/api/operations/notifications/$id/read');
  }

  Future<Map<String, dynamic>> report(
    String name, {
    Map<String, String>? filters,
  }) async {
    final params = filters ?? {};
    final q = params.isEmpty
        ? ''
        : '?${params.entries.map((e) => '${e.key}=${Uri.encodeQueryComponent(e.value)}').join('&')}';
    return _data(await _client.get('/api/reports/$name$q'));
  }
}
