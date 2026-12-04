"""Open, update, or close the SideNeko installer in a-Shell."""

import os
import queue
import socket
import sys
import textwrap
import threading

from . import VERSION, ashell, held, state
from .log import line as log, summary

USAGE = """sideneko          open sideneko
sideneko update   update sideneko
sideneko log      show diagnostic counts
sideneko --version"""

BOLD, DIM, GREEN, RED, CYAN = "1", "2", "32", "31", "36"
# Terminal lines are 34 columns at most: the smallest iPhone upright.
COLUMNS = 34


def say(text=""):
    """A line for the terminal; never fails (a closed window)."""
    try:
        print(text, flush=True)
    except (OSError, ValueError):
        pass


def style(code, text):
    return "\x1b[%sm%s\x1b[0m" % (code, text)


def lines(text, how=None):
    for line in textwrap.wrap(text, COLUMNS) or [""]:
        say(style(how, line) if how else line)


def read_line():
    """A line typed in the window, None at the input's end."""
    try:
        line = sys.stdin.readline()
    except (OSError, ValueError, KeyboardInterrupt):
        return None
    return line if line else None


def local_network_first():
    """Before the first pairing: pairing announces sideneko on the local
    network, which iOS lets a-Shell do only once the user allowed it, and
    asks that only while a-Shell is in front. So, unpaired and on Wi-Fi, one
    mDNS question to this iPhone's own Wi-Fi address makes iOS ask now;
    refused, the window says where to allow it and waits for Return
    (BariStore's way)."""
    from .pairing import flow, netinfo
    if flow.load_record() is not None:
        return
    wifi = (netinfo.discover().get("wifi") or {}).get("addr")
    if not wifi:
        return
    if _ask_local_network(wifi):
        return
    say(style(BOLD + ";" + CYAN, "Local Network"))
    lines("Pairing needs it: tap Allow, or turn it on in Settings › Privacy & Security › Local Network.")
    say()
    say(style(BOLD, "Then press Return."))
    read_line()
    if _ask_local_network(wifi):
        log("pair: Local Network allowed")
    else:
        say(style(RED, "! Still off: pairing can't work."))
    say()


def _ask_local_network(addr):
    from .pairing import mdns
    question = mdns.header(0, flags=0, questions=1) + mdns.name("_remotepairing._tcp.local") + b"\x00\x0c\x00\x01"
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.sendto(question, (addr, mdns.PORT))
        return True
    except OSError as e:
        log("pair: no Local Network access yet (%s)" % e)
        return False
    finally:
        s.close()


class Running:
    """Where sideneko answers: "<port> <key>" in ~/Documents/.sideneko/running,
    kept from one run to the next (while the port is free), so a page left
    open, or restored by a-Shell after iOS ended it, finds the next run."""

    def __init__(self, port, key):
        self.port, self.key = port, key

    @classmethod
    def load(cls):
        parts = state.read_text("running").split()
        try:
            return cls(int(parts[0]), parts[1]) if len(parts) == 2 and len(parts[1]) == 32 else None
        except ValueError:
            return None

    def save(self):
        try:
            state.write_private(state.path("running"), "%d %s" % (self.port, self.key))
        except OSError:
            pass

    def url(self):
        return "http://127.0.0.1:%d/%s/" % (self.port, self.key)

    def answers(self):
        """Whether a sideneko answers here (one running in another window)."""
        from . import http
        try:
            r = http.Client(timeout=4, fresh=True).get(self.url() + "api/ping")
            return r.ok and (r.json() or {}).get("sideneko") is True
        except Exception:
            return False


def free_port(saved):
    """A port nothing on the iPhone listens on: the last one while it's free,
    so a page left open finds sideneko again."""
    def taken(p):
        # Bound as the page's server binds (SO_REUSEADDR): the last run's
        # closed connections on that port don't make it taken.
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", p))
            return False
        except OSError:
            return True
        finally:
            s.close()

    if saved and not taken(saved):
        return saved
    while True:
        p = 49200 + int.from_bytes(os.urandom(2), "big") % 12000
        if p != 62078 and not taken(p):
            return p


def show_page(url):
    if not ashell.show_page(url):
        say("Open this address in a browser:")
        say(url)


def leave_group_folder():
    """A command a Shortcut runs starts in a-Shell's shared App Group folder:
    the window then stays there after sideneko. Documents instead, where the
    terminal starts."""
    try:
        if "/Shared/AppGroup/" in os.getcwd():
            os.chdir(os.path.dirname(state.home()))
    except OSError:
        pass


def main(argv):
    os.makedirs(state.home(), mode=0o700, exist_ok=True)
    leave_group_folder()
    command = argv[0] if argv else None
    if command in ("--version", "-V"):
        say("sideneko %s" % VERSION)
        return 0
    if command in ("-h", "--help", "help") or (command not in (None, "update", "log")) or len(argv) > 1:
        say(USAGE)
        return 0 if command in ("-h", "--help", "help") else 2
    if command == "log":
        text = summary()
        say(text or "No diagnostics in this session.")
        return 0
    running = Running.load()
    there = running if running and running.answers() else None
    if command == "update":
        if there:
            say(style(BOLD, "SideNeko is running."))
            say(style(BOLD, "Type quit in its terminal, then run sideneko update again."))
            show_page(there.url())
            return 0
        return update()
    if there:
        say(style(BOLD, "sideneko is running already."))
        show_page(there.url())
        return 0
    return serve(running)


def update():
    from . import update as updater
    try:
        version = updater.run(lambda step: say(step))
    except RuntimeError as e:
        say(style(RED, "! %s" % e))
        return 1
    if version is None:
        say("sideneko %s is the newest." % VERSION)
    else:
        say(style(GREEN, "✓") + " " + style(BOLD, "Updated to %s." % version))
        say("Type sideneko to open it.")
    return 0


def read_lines(typed):
    """The window's lines into `typed`, then None at the input's end."""
    while True:
        line = read_line()
        typed.put(line)
        if line is None:
            return


def serve(saved):
    """Serve the installer until the user quits in the terminal."""
    from . import app as app_mod
    from . import web
    say(style(BOLD, "SideNeko %s" % VERSION))
    say(style(DIM, "by Thanking157"))
    local_network_first()
    port = free_port(saved.port if saved else None)
    running = Running(port, saved.key if saved else os.urandom(16).hex())
    held.start()
    app = app_mod.App()
    server = web.Web(app, port, running.key)
    try:
        server.start()
    except OSError as e:
        say("sideneko can't serve its page on port %d: %s" % (port, e))
        return 1
    running.save()
    threading.Thread(target=server.watch, daemon=True, name="watch").start()
    show_page(running.url())
    say(style(GREEN, "▶") + " " + style(BOLD, "SideNeko runs in this window."))
    say(style(DIM, "Type quit to close it, or log for diagnostic counts."))

    typed = queue.Queue()
    threading.Thread(target=read_lines, args=(typed,), daemon=True, name="stdin").start()
    try:
        while True:
            line = typed.get()
            if line is None:
                # A piped install may have no terminal input. Keep serving the page.
                threading.Event().wait()
            word = line.strip()
            if not word:
                continue
            if word in ("q", "quit", "exit"):
                break
            if word in ("log", "sideneko log"):
                say(summary() or "No diagnostics in this session.")
            else:
                lines("Type quit to close SideNeko, or log for diagnostic counts.")
    except KeyboardInterrupt:
        pass
    app.cancel_install()
    server.stop()
    app.drop_session()
    held.stop()
    log("quit")
    say("sideneko closed. Type sideneko to open it again.")
    return 0
