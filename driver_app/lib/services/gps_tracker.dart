import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:geolocator/geolocator.dart';

import 'driver_api.dart';
import 'gps_outbox.dart';

/// Streams GPS only while the driver app is in the foreground and a trip runs.
/// Samples survive temporary network loss in the app-private outbox.
class GpsTracker with WidgetsBindingObserver {
  GpsTracker(DriverApi api) {
    _outbox = GpsOutbox(
      storage: FileGpsOutboxStorage(),
      uploader: (point) {
        final id = point['assignment_id'] as String;
        if (_assignmentId != id && _closingId != id) {
          throw StateError('The active duty changed.');
        }
        return api.postGps(
          id,
          latitude: (point['latitude'] as num).toDouble(),
          longitude: (point['longitude'] as num).toDouble(),
          accuracyM: (point['accuracy_m'] as num).toDouble(),
          recordedAt: DateTime.parse(point['recorded_at'] as String),
          clientEventId: point['client_event_id'] as String,
        );
      },
    );
  }

  late final GpsOutbox _outbox;
  int _generation = 0;
  String? _closingId;

  StreamSubscription<Position>? _sub;
  String? _assignmentId;
  bool _running = false;
  DateTime? _lastCapturedAt;
  Future<void> _captureTail = Future<void>.value();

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
    final stopping = stop();
    final generation = _generation;
    await stopping;
    if (_generation != generation) return;
    final ok = await ensurePermission();
    if (_generation != generation) return;
    if (!ok) {
      throw StateError('Location permission is required to track this trip.');
    }
    _assignmentId = assignmentId;
    _running = true;
    _lastCapturedAt = null;
    WidgetsBinding.instance.addObserver(this);

    // Start capture immediately, even while saved samples wait for the network.
    unawaited(_retryUploads(assignmentId));
    _attachStream();
  }

  Future<void> _retryUploads(String id) async {
    try {
      await _outbox.flush(assignmentId: id);
    } catch (_) {
      // Records stay queued until the next sample, resume or completion retry.
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed &&
        _running &&
        _assignmentId != null) {
      _attachStream();
      unawaited(_retryUploads(_assignmentId!));
    } else if (state != AppLifecycleState.resumed) {
      // The location stream is deliberately stopped when the app leaves the
      // foreground. The active duty itself remains open.
      unawaited(_cancelStream());
    }
  }

  void _attachStream() {
    if (!_running ||
        _assignmentId == null ||
        _closingId != null ||
        _sub != null ||
        WidgetsBinding.instance.lifecycleState != AppLifecycleState.resumed) {
      return;
    }
    final assignmentId = _assignmentId!;
    _sub =
        Geolocator.getPositionStream(
          locationSettings: const LocationSettings(
            accuracy: LocationAccuracy.high,
            distanceFilter: 25,
          ),
        ).listen(
          (position) => _queuePosition(assignmentId, position),
          onError: (_) {},
        );
  }

  void _queuePosition(String assignmentId, Position position) {
    if (assignmentId != _assignmentId ||
        _closingId != null ||
        WidgetsBinding.instance.lifecycleState != AppLifecycleState.resumed) {
      return;
    }
    final next = _captureTail.then(
      (_) => _recordPosition(assignmentId, position),
    );
    // The outbox retains an unsuccessful write for the next flush.
    _captureTail = next.catchError((Object _) {});
  }

  Future<void> _recordPosition(String assignmentId, Position position) async {
    final now = position.timestamp;
    if (_lastCapturedAt != null &&
        now.difference(_lastCapturedAt!) < const Duration(seconds: 8)) {
      return;
    }
    _lastCapturedAt = now;
    await _outbox.add(
      assignmentId: assignmentId,
      latitude: position.latitude,
      longitude: position.longitude,
      accuracyM: position.accuracy,
      recordedAt: position.timestamp,
    );
    unawaited(_retryUploads(assignmentId));
  }

  Future<void> flushBeforeCompletion(String assignmentId) async {
    if (_assignmentId != null && _assignmentId != assignmentId) {
      throw StateError('Refresh the active duty before completing it.');
    }
    _closingId = assignmentId;
    await _cancelStream();
    await _captureTail;
    try {
      await _outbox.flush(assignmentId: assignmentId);
      final pending = await _outbox.pendingCount(assignmentId: assignmentId);
      if (pending > 0) {
        throw StateError('$pending GPS points are still waiting to sync.');
      }
    } catch (error) {
      resumeAfterCompletionFailure(assignmentId);
      throw StateError(
        'GPS points could not be synced. Keep the trip open and retry when online. $error',
      );
    }
  }

  void resumeAfterCompletionFailure(String assignmentId) {
    if (_closingId != assignmentId) return;
    _closingId = null;
    _attachStream();
  }

  Future<void> _cancelStream() async {
    final previous = _sub;
    _sub = null;
    await previous?.cancel();
  }

  Future<void> stop() async {
    _generation++;
    if (_running) {
      WidgetsBinding.instance.removeObserver(this);
    }
    _running = false;
    _assignmentId = null;
    _closingId = null;
    _lastCapturedAt = null;
    await _cancelStream();
    await _captureTail;
  }
}
