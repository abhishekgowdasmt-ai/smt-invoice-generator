# Shree Maruthi Travels — SMT Mobile

Flutter Android application with two securely separated modes:

- **Driver Mode** — phone + OTP (password still available), duties, trips, payouts
- **Supervisor Mode** — existing staff allowlist authentication (Phase 1 shell)

Talks to the existing Flask + PostgreSQL backend. Does not invent a separate
operational database. The `/admin` website remains fully available.

## Requirements

| Tool | Version used in development |
|------|-----------------------------|
| Flutter SDK | 3.50.0 (stable) |
| Dart SDK | 3.14.0 |
| Android | API 24+ (minSdk from Flutter template) |

## Configuration

```bash
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:5000
```

| Environment | Suggested `API_BASE_URL` |
|-------------|--------------------------|
| Android emulator → host Flask | `http://10.0.2.2:5000` |
| Physical device on LAN | `http://<host-lan-ip>:5000` |
| Widget/unit tests | `http://127.0.0.1:5000` |

Backend notes:

- Driver OTP delivery uses the WhatsApp bridge (`WA_BRIDGE_URL`). No SMS provider is configured.
- `SMT_OTP_DEV_EXPOSE=yes` is local-only and must never be enabled in production.
- Supervisor local mobile login requires Google unset and either loopback or `SMT_MOBILE_LOCAL_LOGIN=yes`.
- Staff Bearer tokens reuse `staff_auth` (same identity rules as `/admin`).

## Auth

| Mode | Mechanism |
|------|-----------|
| Driver | `/api/driver/otp/*` and `/api/driver/login` |
| Supervisor | `/api/admin/mobile/local-login` or `/api/admin/mobile/google` |

Sessions are stored in `flutter_secure_storage` with separate driver/staff keys.
Switching accounts clears the previous session before opening the other mode.

## Build

```bash
flutter pub get
flutter test
flutter analyze
flutter build apk --debug --dart-define=API_BASE_URL=http://192.168.1.12:5000
```
