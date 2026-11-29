import 'dart:async';

import 'package:driver_app/services/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  for (final status in [200, 401]) {
    test(
      'late HTTP $status from the old driver cannot affect a new session',
      () async {
        final response = Completer<http.Response>();
        final client = ApiClient(client: MockClient((_) => response.future));
        var expirations = 0;
        client.onUnauthorized = () => expirations++;
        client.setToken('first-test-session');
        final pending = client.get('/api/driver/profile');
        client.setToken('second-test-session');
        response.complete(http.Response('{"success":true}', status));
        await expectLater(pending, throwsA(isA<ApiException>()));
        expect(expirations, 0);
        expect(client.currentToken, 'second-test-session');
      },
    );
  }

  test('only a current authenticated 401 ends a session', () async {
    final client = ApiClient(
      client: MockClient((_) async => http.Response('{}', 401)),
    );
    var expirations = 0;
    client.onUnauthorized = () => expirations++;
    client.setToken('test-session');
    await expectLater(
      client.post('/api/driver/login', auth: false),
      throwsA(isA<ApiException>()),
    );
    expect(expirations, 0);
    await expectLater(
      client.get('/api/driver/profile'),
      throwsA(isA<ApiException>()),
    );
    expect(expirations, 1);
  });
}
