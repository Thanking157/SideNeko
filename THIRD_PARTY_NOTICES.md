# Third-party notices

## Current code inventory

As of 2026-11-20, SideNeko incorporates a modified source snapshot of
SideInstaller 2.1.0 under `SideNekoFull/`. The complete upstream custom
license is preserved as `SideNekoFull/SIDEINSTALLER_LICENSE.md`, provenance
and changes are recorded in `SideNekoFull/ORIGIN.md`, and modified files
carry a SideInstaller/FrizzleM derivative header.

Upstream projects:

- SideInstaller by FrizzleM: <https://github.com/FrizzleM/SideInstaller>
- siboot by FrizzleM: <https://github.com/FrizzleM/siboot>

No SideInstaller official IPA is included or mirrored.

`SideNekoBootstrap/` incorporates and modifies the `minis` and `rootshell`
source from the supplied siboot 0.19.1 snapshot. Its two Cargo package
manifests identify the source as MIT licensed. The exact source provenance,
changes and retained MIT terms are recorded in `SideNekoBootstrap/ORIGIN.md`
and `SideNekoBootstrap/LICENSE-MIT`. SideNeko builds and publishes its own
renamed bootstrap artifacts; it does not copy or rehost upstream-built
binaries.

## Integrated dependency

The full implementation under `SideNekoFull/rust-core/vendor/` includes pinned,
locally modified copies of `idevice` 0.1.63 (MIT), `isideload` 0.2.22 (MIT)
and `apple-codesign-quick` 0.1.0 (LGPL-2.1-or-later). Their package manifests,
README provenance and source-level change notes are retained. Their APIs and
implementation are not represented as original SideNeko work. A compiled
release must preserve the applicable licence texts and notices for these and
their locked transitive dependencies. The app now bundles offline copies of
the SideNeko, incorporated-source and direct dependency licences, plus a
`cargo-about` report generated from the locked iOS Rust dependency graph. See
`docs/SIGNING_ENGINE_REVIEW.md`.

## SideNeko v1.1 Python bootstrap

See [a-Shell bootstrap third-party notices](SideNekoBootstrap/ashell/THIRD_PARTY_NOTICES.md)
for siboot, BariStore and SideInstaller attribution and license terms.

## Local loopback
[SideInstaller by FrizzleM & Cyberfilo](https://github.com/FrizzleM/SideInstaller)
at daaa913 provided the Rust WireGuard responder, adapted for SideNeko's app lifecycle,
diagnostics and FFI under SideNekoFull/SIDEINSTALLER_LICENSE.md. The local-only
configuration interoperates with SideStore's em_proxy. The Python responder and tests
are adapted from [siboot](https://github.com/FrizzleM/siboot) at ab05266.
