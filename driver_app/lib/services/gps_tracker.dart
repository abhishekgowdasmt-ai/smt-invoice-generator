import 'dart:async';

import 'package:geolocator/geolocator.dart';

import 'driver_api.dart';

/// Streams GPS while a trip is active and posts points to the backend.
class GpsTracker {
  GpsTracker(this._api);

  final DriverApi _api;

  StreamSubscription<Position>? _sub;
  String? _assignmentId;
  bool _running = false;
  DateTime? _lastSent;

  bool get isRunning => _running;
  String? get assignmentId => _assignmentId;

  Future<bool> ensurePermission() async {
    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied ||
        permission == LocationPermission.deniedForever) {
      return false;
    }
    final enabled = await Geolocator.isLocationServiceEnabled();
    return enabled;
  }

  Future<void> start(String assignmentId) async {
    if (_running && _assignmentId == assignmentId) return;
    await stop();
    final ok = await ensurePermission();
    if (!ok) {
      throw StateError('Location permission is required to track this trip.');
    }
    _assignmentId = assignmentId;
    _running = true;
    _lastSent = null;
    // Immediate first point.
    try {
      final first = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.high,
        ),
      );
      await _post(assignmentId, first);
    } catch (_) {
      // Continue; stream may still deliver points.
    }
    _sub = Geolocator.getPositionStream(
      locationSettings: const LocationSettings(
        accuracy: LocationAccuracy.high,
        distanceFilter: 25,
      ),
    ).listen((position) {
      unawaited(_postThrottled(assignmentId, position));
    });
  }

  Future<void> _postThrottled(String assignmentId, Position position) async {
    final now = DateTime.now();
    if (_lastSent != null && now.difference(_lastSent!) < const Duration(seconds: 8)) {
      return;
    }
    await _post(assignmentId, position);
  }

  Future<void> _post(String assignmentId, Position position) async {
    try {
      await _api.postGps(
        assignmentId,
        latitude: position.latitude,
        longitude: position.longitude,
        accuracyM: position.accuracy,
        recordedAt: position.timestamp.toUtc(),
      );
      _lastSent = DateTime.now();
    } catch (_) {
      // Keep tracking; next point may succeed.
    }
  }

  Future<void> stop() async {
    await _sub?.cancel();
    _sub = null;
    _running = false;
    _assignmentId = null;
    _lastSent = null;
  }
}
