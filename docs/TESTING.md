# SideNeko v1.1 verification

The Python installer version is 1.1.0. Its current target is the published
v1.0.4 Beta SideNeko IPA. Swift and native Rust app code are outside the
bootstrap migration.

## Desktop verification

- On Python 3.13, 65 tests passed both with desktop cryptography 43.0.0
  and with cryptography 3.4.8, the version a-Shell ships. Tests exercise
  mock Apple sign-in/2FA, remote
  pairing, transport, code-signing, manifest and bundle hash validation,
  tampered downloads, and the loopback HTTP security rules.
- The install script runs under dash in a test home with a local download
  fixture. The launcher checks the installed ZIP each time it starts.
- The public v1.0.4 asset hash was independently checked against downloaded
  bytes. Both the main app and the Live Activity extension were re-signed
  offline using a synthetic identity and separate test provisioning profiles.
- Chromium checked the mobile Pages layout and release gate, plus the
  installer VPN, sign-in, 2FA and completion screens with mock state.
- The optional Rust differential or peer fixtures were skipped in the
  Linux development environment. Native Swift and Rust suites remain in CI.

## Verify on a real iPhone and iPad

1. Start with a fresh a-Shell or a-Shell mini installation on iOS/iPadOS 27+.
   Paste the Pages command and grant Local Network access.
2. With LocalDevVPN disconnected, verify **Tunnel off**. Connect over Wi-Fi
   and use **Check again**. Verify the state switches to **Tunnel connected**.
3. Tap **Install SideNeko**, open Developer Mode from the pairing prompt, and
   complete pairing using the device passcode and the six-digit PiP code.
   Return to a-Shell and check that pairing resumes.
4. Sign in with a real Apple Account and complete 2FA. If Apple offers an
   alternate SMS or call challenge, test the alternate method too.
5. Verify installation, developer trust, launch, and the Live Activity.
   Reinstall with the same team and check that the native app's data persists.
6. In the native app, verify its own pairing/account setup, IPA imports,
   signing, refresh, expiry and quick-install features.
7. Repeat the bootstrap update and cancelled-install paths. Turn off
   LocalDevVPN during a run and verify recovery after reconnection.

PiP background behavior, LocalDevVPN reachability, Apple's live developer
services, installation/trust and the native app regression checks require
physical hardware. Mock or desktop tests cannot report those as passing.
