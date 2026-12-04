#!/usr/bin/env python3
"""Validate the public manifest and reproducible bootstrap before Pages deploys."""

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
ASHELL = ROOT / "SideNekoBootstrap/ashell"
PAGES = "https://thanking157.github.io/SideNeko"
COMMAND = f"curl -fsSL {PAGES}/bootstrap.sh | sh"


def require(condition, message):
    if not condition:
        raise SystemExit(f"error: {message}")


def main():
    sys.path.insert(0, str(ASHELL))
    from sideneko.catalog import VERSION_PATTERN, release_asset

    spec = importlib.util.spec_from_file_location("bootstrap_build", ASHELL / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)

    manifest = json.loads((ROOT / "docs/release.json").read_text())
    expected_keys = {"available", "channel", "version", "installURL", "bootstrapCommand",
                     "downloadURL", "sha256", "minimumOS", "updatedAt"}
    require(manifest.keys() == expected_keys, "release.json fields differ from the contract")
    require(type(manifest["available"]) is bool, "availability must be boolean")
    require(manifest["bootstrapCommand"] == COMMAND, "bootstrap command must use SideNeko Pages")
    require(re.fullmatch(VERSION_PATTERN, manifest["version"]), "invalid IPA release version")
    require(manifest["minimumOS"] == "27.0", "this bootstrap targets iOS/iPadOS 27 or later")
    if manifest["available"]:
        require(manifest["channel"] in {"beta", "stable"}, "invalid available release channel")
        require(manifest["installURL"] == f"{PAGES}/#guide", "unexpected Pages install route")
        release_asset(manifest)
    else:
        require(manifest["channel"] == "development", "unavailable release must use development")
        require(all(manifest[key] is None for key in ("installURL", "downloadURL", "sha256")),
                "unavailable release points at an asset")

    script = Path(build.INSTALL).read_text()
    published = Path(build.OUT).read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        build.OUT = str(Path(folder) / "sideneko.zip")
        digest, _ = build.build()
        require(Path(build.OUT).read_bytes() == published, "bootstrap ZIP differs from source. Run ashell/build.py.")
    require(f"SHA256={digest}\n" in script, "published bootstrap SHA-256 differs")
    require(f"VERSION={build.version()}\n" in script, "published bootstrap version differs")
    require("https://raw.githubusercontent.com/Thanking157/SideNeko/main/docs/bootstrap/sideneko.zip" in script,
            "bootstrap ZIP must come from SideNeko GitHub")
    require((ROOT / "docs/assets/site.css").read_bytes() == (ASHELL / "sideneko/installer.css").read_bytes(),
            "Pages and the installer must share SideNeko's style")
    require((ROOT / "docs/assets/icon.png").read_bytes() == (ASHELL / "sideneko/assets/SideNeko.png").read_bytes(),
            "installer must use the original SideNeko icon")

    for name in ("docs/index.html", "docs/assets/site.js", "docs/bootstrap.sh"):
        value = (ROOT / name).read_text().lower()
        require(not any(term in value for term in ("rootshell", "open minis", ".wasm", "frizzlem/")),
                f"obsolete install source in {name}")
    require(COMMAND in (ROOT / "docs/assets/site.js").read_text(), "Pages command differs from the manifest")
    tracked = subprocess.check_output(["git", "ls-files", "*.ipa"], cwd=ROOT, text=True)
    require(not tracked, "compiled IPA must stay out of the source tree")
    print(f"SideNeko bootstrap {build.version()} and IPA manifest {manifest['version']} validated.")


if __name__ == "__main__":
    main()
