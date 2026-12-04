"use strict";

const command = "curl -fsSL https://thanking157.github.io/SideNeko/bootstrap.sh | sh";
const field = document.getElementById("command");
const status = document.getElementById("status");

async function showRelease() {
  try {
    const response = await fetch("release.json", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const release = await response.json();
    if (release.available !== true || release.bootstrapCommand !== command) {
      status.textContent = "目前沒有可安裝的 SideNeko 版本。";
      return;
    }
    field.value = command;
    document.getElementById("install").hidden = false;
    document.getElementById("guide").hidden = false;
    status.hidden = true;
    if (location.hash === "#guide") document.getElementById("guide").scrollIntoView();
  } catch {
    status.textContent = "無法讀取發布資訊。請重新整理網頁。";
  }
}

document.getElementById("copy").addEventListener("click", async () => {
  const feedback = document.getElementById("copy-status");
  try {
    await navigator.clipboard.writeText(field.value);
    feedback.textContent = "已複製。";
  } catch {
    field.focus();
    field.select();
    feedback.textContent = "請手動複製已選取的指令。";
  }
});

showRelease();
