#!/usr/bin/env python3
"""The `sideneko` command. The install line and `sideneko update` write this file
to ~/Documents/bin/sideneko (a-Shell looks for commands in ~/Documents/bin and
runs a file that starts with `#!` through the interpreter it names); it runs
the build ~/Documents/.sideneko/app/current names, a zip Python imports the
`sideneko` package from."""

import hashlib
import os
import re
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".sideneko", "app")


def build():
    """The installed build's zip, or "" when there's none."""
    try:
        with open(os.path.join(APP, "current"), encoding="utf-8") as f:
            name = f.read().strip()
    except OSError:
        return ""
    path = os.path.join(APP, name)
    match = re.fullmatch(r"sideneko-([0-9a-f]{64})\.zip", name)
    if match is None:
        return ""
    try:
        with open(path, "rb") as source:
            return path if hashlib.sha256(source.read()).hexdigest() == match[1] else ""
    except OSError:
        return ""


path = build()
if not path:
    print("sideneko isn't installed whole. Paste its install line again:")
    print("curl -fsSL https://thanking157.github.io/SideNeko/bootstrap.sh | sh")
    sys.exit(1)
sys.path[:] = [entry for entry in sys.path if not (entry.endswith(".zip") and "sideneko-" in entry)]
sys.path.insert(0, path)
for module in list(sys.modules):
    if module == "sideneko" or module.startswith("sideneko."):
        del sys.modules[module]

from sideneko.main import main  # noqa: E402

sys.exit(main(sys.argv[1:]))
