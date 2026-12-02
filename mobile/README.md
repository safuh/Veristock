# Veristock Android application

This is the Flutter client for Veristock field operations. The React PWA remains the primary interface for Veristock staff and client administrators.

## Responsibilities

- Field employee authentication and organization selection.
- Camera and barcode scanning.
- Assigned stocktaking tasks, blind count capture, evidence upload and round submission.
- Controlled offline capture and synchronization (not enabled yet).

The mobile application is a client of the shared FastAPI API. It does not calculate authoritative inventory balances or bypass backend authorization.

## Android project

The Android application ID is `com.veristock.veristock_mobile`. The project includes the Android launcher activity, internet and camera permissions, disabled Android backup for locally stored session credentials, and HTTPS-only network traffic.

Install Flutter 3.47.9 (the CI-pinned version) and Android SDK command-line tools, then:

```bash
cd mobile
flutter pub get --enforce-lockfile
flutter analyze
flutter test
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api
```

The default API URL targets a backend running on the host machine when using the Android emulator. For a physical Android device, supply the development machine's LAN address or a deployed HTTPS API URL.

## Release signing

Release builds deliberately fail unless a dedicated release keystore and `android/key.properties` are present. The private keystore and properties file are excluded from Git.

1. Generate a keystore with `keytool -genkeypair -v -keystore android/app/veristock-upload-key.jks -storetype JKS -keyalg RSA -keysize 4096 -validity 10000 -alias veristock-release`. Enter passwords interactively; do not put them in shell history.
2. Copy `android/key.properties.example` to `android/key.properties` and replace the placeholders. Keep the store file path as `app/veristock-upload-key.jks`.
3. Back up the keystore and its passwords in separate secure locations. Losing the signing key prevents publishing updates under the same Android application identity.
4. Build the signed APK and Play Store bundle:

```bash
flutter build apk --release --dart-define=API_BASE_URL=https://YOUR-VERISTOCK-HOST.onrender.com/api
flutter build appbundle --release --dart-define=API_BASE_URL=https://YOUR-VERISTOCK-HOST.onrender.com/api
```

The CI debug APK is for installation and acceptance testing only; it is not a production-signed release.

## Production acceptance environment

The current hosted API is `https://veristock-one-ul54.onrender.com/api`. The CI debug APK is compiled against this HTTPS endpoint. Sign in with the initial platform-owner account created during deployment; the field app selects the client tenant before the platform organization.

The bootstrap creates a clearly labelled demo workspace with branch `DEMO-001`, item `DEMO-001` (barcode `290000000001`), an opening balance of 25 EA, and an open stocktake `DEMO-ST-001`. This data is for acceptance testing and must not be treated as real inventory.

## Authentication

The app uses the existing JSON token endpoints. Access and refresh tokens are stored using platform secure storage. Protected requests refresh an expired access token once and coalesce concurrent refresh attempts. Invalid refresh credentials clear the saved session; transient network failures preserve it. Do not persist tokens in shared preferences, logs or local databases.

## Current scope

The current slice provides login, refresh-token session restoration and automatic access-token refresh, organization selection, open-stocktake retrieval, blind count capture, barcode matching, count-round submission and optional camera photo evidence upload. Encrypted offline task storage and conflict-safe synchronization are not yet implemented. Production release signing is configured but requires the owner-held keystore and key properties.
