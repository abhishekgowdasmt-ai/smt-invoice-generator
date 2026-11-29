import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:path_provider/path_provider.dart';

typedef GpsPointUploader = Future<void> Function(Map<String, dynamic> point);

abstract interface class GpsOutboxStorage {
  Future<List<Map<String, dynamic>>> read();
  Future<void> write(List<Map<String, dynamic>> points);
}

class FileGpsOutboxStorage implements GpsOutboxStorage {
  Future<File> _file() async {
    final directory = await getApplicationSupportDirectory();
    return File('${directory.path}${Platform.pathSeparator}gps-outbox.json');
  }

  @override
  Future<List<Map<String, dynamic>>> read() async {
    final file = await _file();
    if (!await file.exists()) return [];
    final decoded = jsonDecode(await file.readAsString());
    if (decoded is! List) {
      throw const FormatException('Saved GPS queue is not a list.');
    }
    if (decoded.any((item) => item is! Map)) {
      // Never silently discard a malformed queue entry: it may represent a
      // location sample that the server has not received yet.
      throw const FormatException('Saved GPS queue contains an invalid event.');
    }
    try {
      return decoded
          .map((item) => Map<String, dynamic>.from(item as Map))
          .toList();
    } on TypeError {
      throw const FormatException('Saved GPS queue contains an invalid event.');
    }
  }

  @override
  Future<void> write(List<Map<String, dynamic>> points) async {
    final file = await _file();
    final temporary = File('${file.path}.tmp');
    await temporary.writeAsString(jsonEncode(points), flush: true);
    await temporary.rename(file.path);
  }
}

class GpsOutbox {
  GpsOutbox({
    required GpsOutboxStorage storage,
    required GpsPointUploader uploader,
  }) : this._(storage, uploader);

  GpsOutbox._(this._storage, this._uploader);

  final GpsOutboxStorage _storage;
  final GpsPointUploader _uploader;
  List<Map<String, dynamic>>? _points;
  final List<Map<String, dynamic>> _pendingAdds = [];
  bool _needsWrite = false;
  Future<void> _lock = Future<void>.value();
  Future<void>? _flushTask;
  String? _flushAssignment;

  Future<void> add({
    required String assignmentId,
    required double latitude,
    required double longitude,
    required double accuracyM,
    required DateTime recordedAt,
  }) {
    return _exclusive(() async {
      _pendingAdds.add({
        'assignment_id': assignmentId,
        'client_event_id': _newEventId(),
        'latitude': latitude,
        'longitude': longitude,
        'accuracy_m': accuracyM,
        'recorded_at': recordedAt.toUtc().toIso8601String(),
      });
      await _load();
      await _persist();
    });
  }

  Future<int> pendingCount({String? assignmentId}) {
    return _exclusive(() async {
      await _load();
      if (assignmentId == null) return _points!.length;
      return _points!
          .where((point) => point['assignment_id'] == assignmentId)
          .length;
    });
  }

  Future<void> flush({String? assignmentId}) {
    final existing = _flushTask;
    if (existing != null) {
      if (_flushAssignment == assignmentId) return existing;
      return existing
          .catchError((Object _) {})
          .then((_) => flush(assignmentId: assignmentId));
    }
    _flushAssignment = assignmentId;
    return _flushTask = _flushPending(assignmentId: assignmentId)
        .whenComplete(() {
          _flushTask = null;
        });
  }

  Future<void> _flushPending({String? assignmentId}) async {
    while (true) {
      final point = await _exclusive(() async {
        await _load();
        await _persist();
        final index = _points!.indexWhere(
          (item) =>
              assignmentId == null || item['assignment_id'] == assignmentId,
        );
        return index < 0 ? null : Map<String, dynamic>.from(_points![index]);
      });
      if (point == null) return;

      await _uploader(point);
      await _exclusive(() async {
        await _load();
        _points!.removeWhere(
          (item) => item['client_event_id'] == point['client_event_id'],
        );
        _needsWrite = true;
        await _persist();
      });
    }
  }

  Future<void> _load() async {
    _points ??= await _storage.read();
    if (_pendingAdds.isNotEmpty) {
      _points!.addAll(_pendingAdds);
      _pendingAdds.clear();
      _needsWrite = true;
    }
  }

  Future<void> _persist() async {
    if (!_needsWrite) return;
    await _storage.write(_points!);
    _needsWrite = false;
  }

  Future<T> _exclusive<T>(Future<T> Function() action) async {
    final previous = _lock;
    final release = Completer<void>();
    _lock = release.future;
    await previous;
    try {
      return await action();
    } finally {
      release.complete();
    }
  }

  static String _newEventId() {
    final random = Random.secure();
    final bytes = List<int>.generate(16, (_) => random.nextInt(256));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    final hex = bytes
        .map((byte) => byte.toRadixString(16).padLeft(2, '0'))
        .join();
    return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
        '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
  }
}
