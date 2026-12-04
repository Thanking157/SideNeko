"""Where sideneko keeps its files, and how secrets are written.

a-Shell's $HOME is the app's container and can't be written; its Documents
folder can (the terminal starts there). Everything lives in
~/Documents/.sideneko, which the Files app doesn't show; what the user should
see (exports) goes to ~/Documents/sideneko."""

import os
import tempfile


def home():
    """`$SIDENEKO_HOME`, else ~/Documents/.sideneko (a-Shell), else ~/.sideneko."""
    if os.environ.get("SIDENEKO_HOME"):
        return os.environ["SIDENEKO_HOME"]
    base = os.path.expanduser("~")
    docs = os.path.join(base, "Documents")
    return os.path.join(docs if os.path.isdir(docs) else base, ".sideneko")


def path(name):
    return os.path.join(home(), name)


def exports():
    """A folder the Files app shows (On My iPhone › a-Shell › sideneko): what
    the user saves when the page can't hand a file over."""
    d = os.path.join(os.path.dirname(home()), "sideneko")
    os.makedirs(d, exist_ok=True)
    return d


def remove_tree(path):
    """Deletes a folder and everything in it, one name at a time. Not
    shutil.rmtree: in a-Shell it never answered and the whole program stopped
    (BariStore 1.2.4-alpha.1); its dir_fd calls (openat, unlinkat, fdopendir)
    are what nothing else here does."""
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files + dirs:
            p = os.path.join(root, name)
            try:
                if name in dirs and not os.path.islink(p):
                    os.rmdir(p)
                else:
                    os.remove(p)
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass


def write_private(target, data):
    """Writes `data` whole or not at all (pairing records, sessions, keys):
    to a file beside it, then in its place, readable by this user only."""
    directory = os.path.dirname(target) or "."
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data if isinstance(data, (bytes, bytearray)) else data.encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_text(name, default=""):
    try:
        with open(path(name), encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return default
