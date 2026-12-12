"""One pairing: announce sideneko as a pairable host, wait for the device to
tap "Pair with SideNeko", run pair-setup, save the pairing file.

What every rule here is for (each one was a failure on BariStore's owner's iPhone
before it was a rule; PAIRING.md tells the whole story):

* A fresh host identity for every pairing. The device keeps the identity it
  paired with; one it already holds is not listed again, or its entry opens
  pair-verify, which a pairable host does not answer: "tapping does nothing".
* TTL 120 s, sent every second for the first 30 s and every 3 s after.
  mDNSResponder takes a response that did not come as a multicast only while
  a question of its own is open (Settings' Developer Mode page asks while it
  is shown), so the entry appears within a second of the page asking; and an
  entry left behind when a-Shell is stopped dies within two minutes.
* Goodbyes (TTL 0) through every way when it ends, and at the next start for
  whatever the last one left announced (`live.json`), so no entry points at a
  closed port.
* The code is made when the device sends pair-setup M1 (after the tap), as
  sideneko always did; a wrong code means a new one at the next try.
* a-Shell must keep running while Settings is in front: that is the page's
  job (a silent sound and Picture in Picture, PAIRING.md); a second that took
  much longer than a second is reported as a suspension.
"""

import json
import os
import random
import select
import socket
import threading
import time

from . import host, identity, mdns, netinfo, ways

FAST_FOR = 30.0
HANDSHAKE_TIMEOUT = 20
CODE_TIMEOUT = 120
SERVICE = identity.SERVICE_TYPE + ".local"


def new_code():
    return "%06d" % random.SystemRandom().randrange(1000000)


def listen(preferred_port=None):
    """A TCP listener on every address (IPv6 dual-stack when there is IPv6),
    on the previously announced port if available, otherwise a random port from 49200 to 61199."""
    last = None
    for attempt in range(30):
        port = preferred_port if attempt == 0 and preferred_port else random.randint(49200, 61199)
        for family in (socket.AF_INET6, socket.AF_INET):
            s = None
            try:
                s = socket.socket(family, socket.SOCK_STREAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if family == socket.AF_INET6:
                    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                    s.bind(("::", port))
                else:
                    s.bind(("0.0.0.0", port))
                s.listen(4)
                s.setblocking(False)
                return s
            except OSError as e:
                last = e
                if s is not None:
                    s.close()
    raise OSError("cannot listen: %s" % ways.err_text(last))


class Announcer:
    """state: starting → announcing → connected → code → paired, or failed /
    stopped. Callbacks: on_state(state, text), on_log(text)."""

    def __init__(self, data_dir, name="sideneko", way_ids=ways.DEFAULT, ttl=120, interval=3.0,
                 on_state=None, on_log=None, net_info=None):
        self.dir = data_dir
        self.name = name
        self.way_ids = list(way_ids)
        self.ttl = ttl
        self.interval = interval
        self.on_state = on_state or (lambda state, text: None)
        self.log = on_log or (lambda text: None)
        self.info = net_info
        self.state = "starting"
        self.code = ""
        self.tries = 0
        self.peer = None
        self.record = None
        self.error = ""
        self.ways = []
        self.listener = None
        self.ann = None
        self.stop_flag = threading.Event()
        self.thread = None
        self.connection = None
        self.worker = None
        self.connection_lock = threading.Lock()
        self.started = 0.0
        self.fast_since = 0.0
        self.renew = threading.Event()
        self.sent_once = False

    def _set(self, state, text=""):
        self.state = state
        self.on_state(state, text)

    # -- start ----------------------------------------------------------------------

    def start(self):
        os.makedirs(self.dir, exist_ok=True)
        self.sweep()
        info = self.info or netinfo.discover()
        net = ways.Net(info)
        if not net.ip:
            self.error = "no Wi-Fi IPv4 address: join Wi-Fi"
            self._set("failed", self.error)
            return False
        self.ways = self._open_ways(net)
        if not self.ways:
            self.error = "no way to announce on this network"
            self._set("failed", self.error)
            return False
        try:
            self.listener = listen()
        except OSError:
            self.error = "無法開啟配對連接埠，請重新開始配對。"
            for way in self.ways:
                way.close()
            self._set("failed", self.error)
            return False
        self.identity = identity.HostIdentity.generate()
        self.label = "sideneko-%s.local" % self.identity.identifier.lower().replace("-", "")[:8]
        self._announcement(net.ip)
        self.started = self.fast_since = time.monotonic()
        self._set("announcing")
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        threading.Thread(target=self._watch, daemon=True).start()
        return True

    def _open_ways(self, net):
        opened = []
        for wid in self.way_ids:
            way = ways.Way(net, wid)
            try:
                way.open()
                opened.append(way)
            except (OSError, ValueError) as error:
                self.log("way %s not used: %s" % (wid, error))
        return opened

    def _announcement(self, ip):
        port = self.listener.getsockname()[1]
        self.ann = mdns.Announcement(SERVICE, self.identity.identifier, self.label, [ip], port,
                                     self.identity.txt(self.name))
        self._remember()

    def _send(self, ttl):
        packet = self.ann.packet(ttl)
        sent = False
        for way in self.ways:
            before = way.sent
            error = way.send(packet)
            sent = sent or way.sent > before
            if error and way.failed == 1:
                self.log("way %s: %s" % (way.id, error))
        if ttl and sent and not self.sent_once:
            self.sent_once = True
            self.log("announcement sent")
        return sent

    def _reopen(self):
        net = ways.Net(self.info or netinfo.discover())
        fresh = self._open_ways(net) if net.ip else []
        if not fresh:
            return False
        self.listener.close()
        try:
            self.listener = listen(self.ann.port)
        except OSError:
            for way in fresh:
                way.close()
            return False
        for way in self.ways:
            way.close()
        self.ways = fresh
        self._announcement(net.ip)
        self.fast_since = time.monotonic()
        self.log("announcement restarted")
        return True

    def _loop(self):
        due = next_renew = 0.0
        misses = accept_failures = 0
        try:
            while not self.stop_flag.is_set():
                now = time.monotonic()
                if self.renew.is_set() and now >= next_renew:
                    self.renew.clear()
                    next_renew = now + 3
                    if self._reopen():
                        due = misses = accept_failures = 0
                    else:
                        self.renew.set()
                        self.stop_flag.wait(0.2)
                        continue
                if now >= due:
                    if self._send(self.ttl):
                        misses = 0
                    else:
                        misses += 1
                        if misses == 3:
                            self.log("announcement send failures")
                            self.renew.set()
                    due = now + (1.0 if now - self.fast_since < FAST_FOR else self.interval)
                for way in self.ways:
                    way.drain()
                try:
                    ready = select.select([self.listener], [], [], 0.2)[0]
                    if not ready:
                        accept_failures = 0
                        continue
                    conn, _ = self.listener.accept()
                    accept_failures = 0
                except (OSError, ValueError):
                    accept_failures += 1
                    if accept_failures == 3:
                        self.log("announcement listener failures")
                        self.renew.set()
                    self.stop_flag.wait(0.2)
                    continue
                with self.connection_lock:
                    if self.stop_flag.is_set() or self.connection is not None:
                        conn.close()
                        continue
                    self.connection = conn
                    self._set("connected")
                    self.worker = threading.Thread(target=self._session, args=(conn,), daemon=True)
                    self.worker.start()
        finally:
            self._close()

    def _issue(self):
        self.code = new_code()
        self.tries += 1
        self.log("pairing code made (try %d)" % self.tries)
        self._set("code", self.code)
        return self.code

    def _session(self, conn):
        h = host.PairableHost(conn, self.identity, self.name, self.log)
        try:
            conn.settimeout(HANDSHAKE_TIMEOUT)

            def issue():
                conn.settimeout(CODE_TIMEOUT)
                return self._issue()

            peer = h.accept(issue)
        except host.WrongCode:
            self.log("wrong code typed on the device; the next try gets a new one")
            self._set("wrong")
        except Exception as e:
            if not self.stop_flag.is_set():
                self.log("connection ended at %s: %s" % (h.stage, type(e).__name__))
                if isinstance(e, host.VerifyAsked) or self.state == "connected":
                    self._set("announcing")
                else:
                    self.error = "配對在驗證或交換資料時中斷。請回到安裝器重新開始配對。"
                    if isinstance(e, TimeoutError):
                        self.error = "等待配對回應逾時。請回到安裝器重新開始配對。"
                    self._set("failed", self.error)
                    self.stop_flag.set()
        else:
            if not self.stop_flag.is_set():
                self._paired(peer)
        finally:
            with self.connection_lock:
                conn.close()
                self.connection = None

    def _paired(self, peer):
        self.peer = peer
        self.record = identity.PairingRecord(self.identity, peer)
        self.log("paired with %s (%s) in %.1f s" % (peer.name, peer.model, time.monotonic() - self.started))
        self._set("paired", peer.name)
        self.stop_flag.set()

    def _watch(self):
        last = time.monotonic()
        while not self.stop_flag.wait(1.0):
            now = time.monotonic()
            if now - last > 3.5:
                self.renew.set()
                self.log("a-Shell was suspended for %.0f s: nothing was announced meanwhile" % (now - last - 1))
            last = now

    # -- the end -----------------------------------------------------------------------

    def _close(self):
        for _ in range(2):
            self._send(0)
        for w in self.ways:
            w.close()
        try:
            self.listener.close()
        except OSError:
            pass
        self._forget()
        self.log("announcement withdrawn")
        if self.state not in ("paired", "failed"):
            self._set("stopped")

    def stop(self):
        self.stop_flag.set()
        with self.connection_lock:
            if self.connection is not None:
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        if self.thread:
            self.thread.join(5)
        if self.worker:
            self.worker.join(2)

    def wait(self, timeout=None):
        if self.thread:
            self.thread.join(timeout)
        return self.state

    # -- what an earlier start left announced --------------------------------------------

    def _live(self):
        return os.path.join(self.dir, "live.json")

    def _remember(self):
        a = self.ann
        try:
            with open(self._live(), "w") as f:
                json.dump({"service": a.service, "instance": a.instance, "host": a.host, "addresses": a.addresses,
                           "port": a.port, "txt": a.txt, "ways": [w.id for w in self.ways]}, f)
        except OSError:
            pass

    def _forget(self):
        try:
            os.remove(self._live())
        except OSError:
            pass

    def sweep(self):
        """Goodbyes for a name the last run left announced (a-Shell closed
        or suspended before its own goodbye)."""
        try:
            with open(self._live()) as f:
                r = json.load(f)
        except (OSError, ValueError):
            return
        a = mdns.Announcement(r["service"], r["instance"], r["host"], r["addresses"], r["port"],
                              [tuple(kv) for kv in r["txt"]])
        net = ways.Net(self.info or netinfo.discover())
        for wid in dict.fromkeys(r.get("ways", []) + list(ways.WAYS)):
            w = ways.Way(net, wid)
            try:
                w.open()
            except (OSError, ValueError):
                continue
            for _ in range(2):
                w.send(a.packet(0))
            w.close()
        self._forget()
        self.log("withdrew “%s”, left announced by an earlier run" % dict(a.txt).get("name", a.instance))
