<div align="center">

  <br>

  <a href="https://github.com/Thanking157/SideNeko">
    <img src="https://raw.githubusercontent.com/Thanking157/SideNeko/main/icon.png" alt="SideNeko Icon" width="150">
  </a>

  <h1>SideNeko</h1>

  <p><b>Sideloading, the neko way.</b></p>
  <p>by Thanking157</p>

  <p>
    一款免費、開源的 iOS / iPadOS 免電腦 IPA 側載工具 :3
  </p>

  <p>
    只需要自己的 iPhone 或 iPad，就能匯入、簽署、安裝及管理 IPA！<br>
    不用 Mac、不用 Windows w
  </p>

  [GitHub 專案](https://github.com/Thanking157/SideNeko) · [安裝網站](https://thanking157.github.io/SideNeko/) · [English](README.en.md)

</div>

---

## 關於 SideNeko
SideNeko 是我製作的一款免費、非商業、開源的 iOS / iPadOS 側載工具！
希望讓大家不用電腦，只使用自己的 Apple 帳號，就能在 iPhone 或 iPad 上簽署、安裝 IPA :D
目標是讓側載變得更簡單更方便w
## ✨ 功能
以下為 SideNeko v1.0 的規劃功能：
- 📱 **免電腦安裝** — 目標是在 iPhone / iPad 上完成首次安裝，不需要 Mac 或 Windows。
- 🔑 **Apple 帳號簽署** — 使用自己的 Apple 帳號建立開發簽署，支援雙重驗證。
- 📦 **IPA 匯入** — 直接從「檔案」App 匯入 IPA。
- ✍️ **本機簽署** — 在裝置端完成 IPA 簽署與安裝。
- 🗂️ **App 管理** — 查看及管理已匯入與安裝的 App。
- ⏰ **簽署到期提醒** — 顯示簽署有效期限及到期提醒。
- 🐾 **快速安裝入口** — 提供 SideStore、LiveContainer 的安裝選項。
- 🌎 **多語言** — 支援繁體中文與英文。
- 🔒 **隱私保護** — 不透過 SideNeko 自營伺服器處理帳號秘密資料。

## 📲 安裝 SideNeko v1.1

在要安裝的 iPhone 或 iPad 上開啟 [SideNeko 安裝網站](https://thanking157.github.io/SideNeko/#guide)。
需要 iOS／iPadOS 27 以上、Wi-Fi、開發者模式、WireGuard 或已安裝的 LocalDevVPN，以及 a-Shell 或 a-Shell mini。

```sh
curl -fsSL https://thanking157.github.io/SideNeko/bootstrap.sh | sh
```

1. 在 WireGuard 點「＋」匯入 [Loopback.conf](https://thanking157.github.io/SideNeko/Loopback.conf) 並開啟，或在 LocalDevVPN 點 **Connect**。在 a-Shell 貼上指令並允許本機網路存取。
2. 在 a-Shell 內的頁面點 **安裝 SideNeko**。如果顯示 **通道未連線**，可先下載 IPA，再切回本機 VPN 點 **重新檢查**。
3. 首次安裝時點 **開始配對**，開啟「設定 › 隱私權與安全性 › 開發者模式 › 與 SideNeko 配對」，輸入裝置密碼及子母畫面的配對碼。
4. 回到 a-Shell，依提示登入 Apple 帳號並完成 2FA。保持 a-Shell 在前景直到簽署及安裝完成。
5. 首次安裝後，在「設定 › 一般 › VPN 與裝置管理」信任自己的 Apple 帳號開發者憑證。

之後輸入 `sideneko` 重新開啟安裝器。更新時先在安裝器的終端機輸入
`quit`，再執行 `sideneko update`。安裝器會下載目前的正式版。若配對或連線卡住，可在頁面展開「除錯紀錄」並複製紀錄，也可回到 a-Shell 輸入 `log`。實機驗證項目見 [測試說明](docs/TESTING.md)。

### 行動網路模式（Beta）

以行動數據開啟 LocalDevVPN，在 a-Shell 輸入同一條安裝指令，再點「使用行動網路安裝（Beta）」。依提示開啟飛航模式來建立本機連線，然後關閉飛航模式，以行動數據登入 Apple 帳號與簽署。

首次安裝及掉簽重裝走同一個入口。若從未配對且設定未顯示配對入口，請先使用 Wi‑Fi 配對一次。掉簽重裝可使用先前儲存的配對。完成、取消或中途遇到錯誤後，若飛航模式仍開著，請手動關閉。

App 內到「設定 → 通道」開啟「行動網路模式（Beta）」，即可用於這台裝置的側載與續簽。側載 App 清單請手動讀取。

## ⚠️ 注意
這是我第一次製作這類 iOS 側載 App w
初版可能會有一些 Bug 或不穩定的情況，還請大家見諒 @@;
如果遇到問題或 Bug，歡迎透過 GitHub Issues 回報，我會盡量確認並修復 :D
## 🔒 隱私
SideNeko 會盡可能把重要資料保留在自己的裝置上!
- Apple 帳號密碼不會寫入日誌或一般檔案。
- 雙重驗證碼不會被保存。
- 開發憑證、私鑰及敏感 token 必須受到 Keychain 保護。
- IPA 會在本機計算 SHA-256，不會上傳至 SideNeko 伺服器。
- 如果登入流程需要遠端 Anisette 服務，會在使用前清楚告知。
詳見 [安全說明](docs/SECURITY.md)。

## 📜 授權
SideNeko 是一個免費、非商業、開源專案！
Copyright (C) 2026 thanking157
SideNeko 原創程式碼採用 **GNU General Public License v3.0 (GPL-3.0)** 授權。
完整授權請參閱 [COPYING.md](COPYING.md)。
第三方元件依各自授權條款使用，相關資訊請參閱 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 💖 致謝
感謝以下開源專案提供研究參考與技術啟發！
相關授權及技術研究請參閱 [上游審查](docs/UPSTREAM_REVIEW.md)。

---
<div align="center">

  Made with ♡ by Thanking157

  **Sideloading, the neko way. **

  感謝大家的支持！希望 SideNeko 能讓側載變得更簡單w

</div>
