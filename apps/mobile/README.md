# SafeRoute AI — Mobile App (`apps/mobile`)

React Native + Expo Router + TypeScript mobile application (Android-first) sharing the FastAPI backend, MongoDB geospatial database, and ML inference engine.

## Quick Development Preview (Expo Go)
1. Start the shared FastAPI backend on your PC bound to all interfaces:
   ```powershell
   ml\.venv\Scripts\uvicorn.exe backend.app.main:app --host 0.0.0.0 --port 8000
   ```
2. Start Expo in `apps/mobile`:
   ```powershell
   cd apps\mobile
   npx.cmd expo start
   ```
3. On the mobile **Settings & Permissions** screen, set **Backend Server Connection** to `http://<YOUR-PC-LAN-IP>:8000` (e.g. `http://192.168.1.12:8000`) and tap **Save & Test Backend Connection**.

## Real Android Device Build (Required for Background GPS & Notifications Verification)
Background location updates (`expo-task-manager` foreground service) and production Android notifications **must be verified on a physical Android device** using an EAS build rather than browser preview or Expo Go:

```powershell
cd apps\mobile
npx.cmd eas build --platform android --profile preview
```

Install the resulting `.apk` on your Android phone, grant **Allow all the time** location permission and notification permission in **Settings & Permissions**, and verify active journey tracking, spoken alerts (`expo-speech`), and offline SQLite caching/report queueing.
