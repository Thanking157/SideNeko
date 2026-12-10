#!/bin/sh
# Paste into a-Shell or a-Shell mini. Keep the SHA-256 in sync with build.py.
SHA256=0f181e8f3d55e842b0fcdbfaef75dee80ab47a1b4820ce37857c95e6af554a4a
VERSION=1.1.1
URL=https://raw.githubusercontent.com/Thanking157/SideNeko/main/docs/bootstrap/sideneko.zip
DOCS="$HOME/Documents"
installed=0

if [ "$TERM_PROGRAM" != "a-Shell" ]; then
  echo "Open a-Shell or a-Shell mini on your iPhone or iPad and run this command there."
elif work=$(mktemp -d "$DOCS/.sideneko-install.XXXXXXXX"); then
  # Use dash's printf. a-Shell's cat and python3 -c handle piped arguments differently.
  printf '%s\n' \
    'import hashlib, os, sys' \
    'archive, expected, work = sys.argv[1:]' \
    'with open(archive, "rb") as source:' \
    '    if hashlib.sha256(source.read()).hexdigest() != expected:' \
    '        raise SystemExit("SideNeko bootstrap SHA-256 mismatch.")' \
    'for module in list(sys.modules):' \
    '    if module == "sideneko" or module.startswith("sideneko."):' \
    '        del sys.modules[module]' \
    'sys.path.insert(0, archive)' \
    'from sideneko import state, update' \
    'os.makedirs(state.home(), mode=0o700, exist_ok=True)' \
    'print("Installed SideNeko bootstrap " + update.place(archive, expected))' \
    'with open(os.path.join(work, "done"), "w"):' \
    '    pass' > "$work/check.py"
  echo "Downloading SideNeko bootstrap $VERSION…"
  if curl -fsSL --connect-timeout 20 --max-time 180 -o "$work/sideneko.zip" "$URL"; then
    python3 "$work/check.py" "$work/sideneko.zip" "$SHA256" "$work"
  fi
  if [ -f "$work/done" ]; then
    installed=1
  else
    echo "SideNeko bootstrap installation failed."
  fi
  rm -rf "$work"
else
  echo "SideNeko could not create a temporary folder in Documents."
fi

if [ "$installed" = 1 ]; then
  python3 "$DOCS/bin/sideneko"
fi
