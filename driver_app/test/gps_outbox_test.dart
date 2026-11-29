import 'dart:async';

import 'package:driver_app/services/gps_outbox.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('GpsOutbox', () {
    test('another duty waits for its own upload and new samples persist during network delay', () async {
      final storage = _MemoryGpsOutboxStorage();
      final first = Completer<void>();
      final sent = <String>[];
      final box = GpsOutbox(
        storage: storage,
        uploader: (point) async {
          sent.add(point['assignment_id'] as String);
          if (sent.length == 1) await first.future;
        },
      );
      Future<void> add(String id) => box.add(
        assignmentId: id,
        latitude: 12,
        longitude: 77,
        accuracyM: 8,
        recordedAt: DateTime.utc(2026, 11, 27),
      );
      await add('a');
      final sending = box.flush(assignmentId: 'a');
      await add('b');
      final next = box.flush(assignmentId: 'b');
      expect(storage.points.length, 2);
      first.complete();
      await Future.wait([sending, next]);
      expect(sent, ['a', 'b']);
      expect(storage.points, isEmpty);
    });

    test(
      'a temporary local write failure retries persistence before uploading',
      () async {
        final storage = _MemoryGpsOutboxStorage()..failWrite = true;
        final box = GpsOutbox(
          storage: storage,
          uploader: (point) async {
            expect(
              storage.points.single['client_event_id'],
              point['client_event_id'],
            );
          },
        );
        await expectLater(
          box.add(
            assignmentId: 'a',
            latitude: 12,
            longitude: 77,
            accuracyM: 8,
            recordedAt: DateTime.utc(2026, 11, 27),
          ),
          throwsStateError,
        );
        storage.failWrite = false;
        await box.flush(assignmentId: 'a');
        expect(await box.pendingCount(), 0);
      },
    );
    test(
      'keeps a failed upload and retries it with the same event id',
      () async {
        final storage = _MemoryGpsOutboxStorage();
        final attempts = <String>[];
        var failFirstAttempt = true;
        final outbox = GpsOutbox(
          storage: storage,
          uploader: (point) async {
            attempts.add(point['client_event_id'] as String);
            if (failFirstAttempt) {
              failFirstAttempt = false;
              throw StateError('offline');
            }
          },
        );

        await outbox.add(
          assignmentId: 'assignment-1',
          latitude: 12.9,
          longitude: 77.6,
          accuracyM: 8,
          recordedAt: DateTime.utc(2026, 11, 25, 4),
        );
        final eventId = storage.points.single['client_event_id'] as String;
        expect(eventId, matches(RegExp(r'^[0-9a-f-]{36}$')));

        await expectLater(outbox.flush(), throwsA(isA<StateError>()));
        expect(await outbox.pendingCount(), 1);
        await outbox.flush();

        expect(attempts, [eventId, eventId]);
        expect(await outbox.pendingCount(), 0);
      },
    );

    test(
      'restores pending points after a new outbox instance is created',
      () async {
        final storage = _MemoryGpsOutboxStorage();
        final first = GpsOutbox(storage: storage, uploader: (_) async {});
        await first.add(
          assignmentId: 'assignment-2',
          latitude: 12.9,
          longitude: 77.6,
          accuracyM: 12,
          recordedAt: DateTime.utc(2026, 11, 25, 5),
        );

        final received = <Map<String, dynamic>>[];
        final restarted = GpsOutbox(
          storage: storage,
          uploader: (point) async => received.add(point),
        );
        expect(await restarted.pendingCount(assignmentId: 'assignment-2'), 1);
        await restarted.flush(assignmentId: 'assignment-2');

        expect(received.single['assignment_id'], 'assignment-2');
        expect(await restarted.pendingCount(), 0);
      },
    );
  });
}

class _MemoryGpsOutboxStorage implements GpsOutboxStorage {
  bool failWrite = false;
  List<Map<String, dynamic>> points = [];

  @override
  Future<List<Map<String, dynamic>>> read() async =>
      points.map((point) => Map<String, dynamic>.from(point)).toList();

  @override
  Future<void> write(List<Map<String, dynamic>> newPoints) async {
    if (failWrite) throw StateError('storage unavailable');
    points = newPoints
        .map((point) => Map<String, dynamic>.from(point))
        .toList();
  }
}
