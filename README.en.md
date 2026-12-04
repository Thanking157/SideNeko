
<div align="center">

  <br>

  <a href="https://github.com/Thanking157/SideNeko">
    <img src="https://raw.githubusercontent.com/Thanking157/SideNeko/main/icon.png" alt="SideNeko Icon" width="150">
  </a>

  <h1>SideNeko</h1>

  <p><b>Sideloading, the neko way.</b></p>
  <p>by Thanking157</p>

  <p>
    A free, open-source, computer-free IPA sideloading tool for iOS / iPadOS :3
  </p>

  <p>
    All you need is your iPhone or iPad to import, sign, install, and manage IPA files!<br>
    No Mac, no Windows needed w
  </p>

  [GitHub Repository](https://github.com/Thanking157/SideNeko) · [Installation Website](https://thanking157.github.io/SideNeko/) · [繁體中文](README.md)

</div>

---

## About SideNeko

SideNeko is a free, non-commercial, open-source iOS / iPadOS sideloading tool I made!

I hope to make it possible for everyone to sign and install IPA files directly on their iPhone or iPad using only their own Apple Account, without needing a computer :D

The goal is to make sideloading simpler and more convenient w

## ✨ Features

The following features are planned for SideNeko v1.0:

- 📱 **Computer-Free Installation** — The goal is to complete the initial installation directly on an iPhone / iPad without needing a Mac or Windows computer.
- 🔑 **Apple Account Signing** — Create development signatures using your own Apple Account, with two-factor authentication support.
- 📦 **IPA Import** — Import IPA files directly from the Files app.
- ✍️ **On-Device Signing** — Sign and install IPA files directly on your device.
- 🗂️ **App Management** — View and manage imported and installed apps.
- ⏰ **Signing Expiration Reminders** — Display signing expiration dates and reminders.
- 🐾 **Quick Installation Options** — Provide installation options for SideStore and LiveContainer.
- 🌎 **Multiple Languages** — Support Traditional Chinese and English.
- 🔒 **Privacy Protection** — No account secrets are processed through servers operated by SideNeko.
- 
## 📲 Install SideNeko v1.1

Open the [SideNeko install page](https://thanking157.github.io/SideNeko/#guide)
on the device you want to install on. You'll need iOS or iPadOS 27 or later,
Wi-Fi, Developer Mode, LocalDevVPN, and a-Shell or a-Shell mini.

```sh
curl -fsSL https://thanking157.github.io/SideNeko/bootstrap.sh | sh
```

1. Tap **Connect** in LocalDevVPN. Paste the command in a-Shell and allow Local Network access.
2. Tap **Install SideNeko** in the a-Shell page. If it says **Tunnel off**, connect LocalDevVPN and tap **Check again**.
3. On the first install, tap **Start pairing**. Go to Settings › Privacy & Security › Developer Mode › **Pair with SideNeko** and enter the device passcode and the code shown in Picture in Picture.
4. Return to a-Shell to sign in to Apple and complete 2FA. Keep a-Shell in the foreground until signing and installation finish.
5. For the first install, trust your Apple Account in Settings › General › VPN & Device Management.

Type `sideneko` to reopen the installer. To update, type `quit` in the
installer terminal, then run `sideneko update`. v1.1 identifies the installer.
It currently installs the published SideNeko v1.0.4 Beta IPA. See the [test
status](docs/TESTING.md) for what still needs an iPhone or iPad.

## 🔒 Privacy

SideNeko aims to keep important data on your own device whenever possible!

- Apple Account passwords will not be written to logs or regular files.
- Two-factor authentication codes will not be stored.
- Development certificates, private keys, and sensitive tokens must be protected using Keychain.
- IPA SHA-256 hashes are calculated locally, and IPA files are not uploaded to SideNeko servers.
- If the login process requires a remote Anisette service, you will be clearly informed before using it.

See [Security Information](docs/SECURITY.md) for more details.

## 📜 License

SideNeko is a free, non-commercial, open-source project!

Copyright (C) 2026 thanking157

SideNeko's original source code is licensed under the **GNU General Public License v3.0 (GPL-3.0)**.

For the full license, see [COPYING.md](COPYING.md).

Third-party components are used under their respective licenses. For more information, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## 💖 Credits

Thanks to the following open-source projects for research references and technical inspiration!

- [FrizzleM / SideInstaller](https://github.com/FrizzleM/SideInstaller)

SideNeko's computer-free installation design is based on SideInstaller's publicly available research and documentation.

For related licensing and technical research, see [Upstream Review](docs/UPSTREAM_REVIEW.md).

---

<div align="center">

  Made with ♡ by Thanking157

  **Sideloading, the neko way.**

  Thank you all for your support! I hope SideNeko can make sideloading easier w

</div>
