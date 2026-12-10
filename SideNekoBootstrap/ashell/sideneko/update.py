"""Install only verified SideNeko bootstrap bundles from SideNeko GitHub."""

import hashlib
import os
import re
import tempfile
import zipfile

from . import RAW, catalog, state


def current():
    name = state.read_text("app/current").strip()
    if re.fullmatch(r"sideneko-[0-9a-f]{64}\.zip", name):
        return state.path("app/" + name)
    return None


def place(path, expected):
    with open(path, "rb") as source:
        data = source.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError("SideNeko 安裝器的 SHA-256 驗證失敗。")
    with zipfile.ZipFile(path) as archive:
        version = re.search(r'^VERSION = "([^"]+)"$', archive.read("sideneko/__init__.py").decode(), re.M)
        if version is None:
            raise RuntimeError("驗證後的封裝檔缺少 SideNeko 版本號。")
        command = archive.read("sideneko/command.py")
    name = f"sideneko-{expected}.zip"
    state.write_private(state.path("app/" + name), data)

    bin_dir = os.path.join(os.path.dirname(state.home()), "bin")
    os.makedirs(bin_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=bin_dir, delete=False) as launcher:
        launcher.write(command)
    try:
        os.chmod(launcher.name, 0o755)
        os.replace(launcher.name, os.path.join(bin_dir, "sideneko"))
    finally:
        if os.path.exists(launcher.name):
            os.unlink(launcher.name)
    state.write_private(state.path("app/current"), name)
    return version[1]


def run(progress):
    progress("正在檢查 GitHub 上的 SideNeko 版本")
    connection = catalog.client(60)
    try:
        script = catalog.read_small(connection, RAW + "/docs/bootstrap.sh", 64 << 10)
        match = re.search(rb"^SHA256=([0-9a-f]{64})$", script, re.M)
        if match is None:
            raise RuntimeError("SideNeko 安裝腳本缺少 SHA-256。")
        expected = match[1].decode("ascii")
        installed = current()
        if installed and os.path.isfile(installed) and catalog.sha256_of(installed) == expected:
            return None
        archive = catalog.read_small(connection, RAW + "/docs/bootstrap/sideneko.zip", 8 << 20)
        with tempfile.NamedTemporaryFile(dir=state.home()) as part:
            part.write(archive)
            part.flush()
            return place(part.name, expected)
    except (OSError, ValueError, catalog.http.HttpError, zipfile.BadZipFile) as error:
        raise RuntimeError("無法從 GitHub 更新 SideNeko。") from error
