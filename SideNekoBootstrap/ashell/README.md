# SideNeko v1.1 bootstrap

The v1.1 installer uses the Python and cryptography that come with a-Shell and
a-Shell mini. The phone pairs with itself by user approval in iOS Developer
Mode, signs the fixed SideNeko IPA with the user's Apple Account, and installs
it over the local developer connection. The installer and native SideNeko app
keep their own pairing and sign-in state.

```sh
curl -fsSL https://thanking157.github.io/SideNeko/bootstrap.sh | sh
```

The static Pages site provides setup instructions. The installer itself runs in
a-Shell's web view, one-device loopback only, and checks LocalDevVPN there.
Return to the terminal and type `quit` before running `sideneko update`.
Neither command installs dependencies on the phone.

## Build and test

Use Python 3.13 for the desktop test suite.

```sh
python3 SideNekoBootstrap/ashell/build.py
python3 scripts/check_release_state.py
python3 -m pip install -r SideNekoBootstrap/ashell/requirements-test.txt
python3 -m unittest discover -s SideNekoBootstrap/ashell/tests -v
```

The build emits `docs/bootstrap/sideneko.zip` and stamps its checksum into
`docs/bootstrap.sh`. Commit those together. The updater reads both files from
SideNeko's GitHub repository. The IPA is selected by `docs/release.json`. Keep
its tagged asset URL and digest in the same change.

The dependency file is for desktop CI. Upstream uses the Apple app's Python
3.13 and cryptography 3.4.8, with no Pillow or pip requirement. Desktop tests
use OpenSSL as a test oracle. Tests that require separately built Rust peers
skip when those peers are absent.

Sources and licenses are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
The older Rootshell and Open Minis implementations are preserved in source
history and in their existing source directories.
