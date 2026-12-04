# SideNeko v1.1 bootstrap release

The installer and native IPA have separate versions. The installer reports
1.1.0. The manifest points to the existing SideNeko v1.0.4 Beta IPA with
SHA-256 `b773beb79a8ddfc2ed26c3c1eb2f79d9f64a6f0bfc6966d39963677fdb79f787`.

The Pages workflow publishes `docs/` when changes land on `main`. Run
`python3 SideNekoBootstrap/ashell/build.py` after installer code changes and
include the ZIP and stamped `docs/bootstrap.sh` in the same commit.
The Pages deployment and `sideneko update` use the checked-in SideNeko
GitHub artifacts.

When advancing the native IPA, upload `SideNeko.ipa` to the matching tagged
SideNeko GitHub Release and independently confirm the digest. Update the
tag, download URL and SHA-256 in `release.json` together. Keep the asset
tagged so a new release cannot change the bytes under an existing manifest.
Confirm any applicable permissions before publishing a new compiled native
IPA. See [verification](TESTING.md) for the physical-device release checks.
