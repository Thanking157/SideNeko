"""One live connection to this device: control channel + TLS-PSK CDTunnel +
our TCP stack + RSD service map. LocalDevVPN loops 10.7.0.1 back to the
device's own RemotePairing service (port 49152, or another dynamic port).

a-Shell can run `ifconfig` whenever it likes, so Wi-Fi is read at every
check (rootshell could only note it at the start; Open Minis could not read
it at all): on mobile data LocalDevVPN carries the connection but the
device's services refuse it, so installing and refreshing need Wi-Fi, and
that is said at once, before any port is knocked on."""

import json
import os
import queue
import socket
import struct
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from .. import state
from ..log import line as log, stage
from ..pairing import mdns, netinfo
from . import wireguard, rppairing, tls_psk, xpc
from .tcp import Reassembler, Stack, TcpError

LOOPBACK = "10.7.0.1"
PAIRING_PORT = 49152

NO_WIFI = "尚未連上 Wi‑Fi，請連線後再試。"
NO_VPN = "請在 WireGuard 開啟 Loopback，或連接已安裝的 LocalDevVPN。"
NO_ROUTE = "無法連到裝置。請檢查 Wi‑Fi 與本機 VPN 是否已連線。"


class OpenError(Exception):
    pass


class NoRoute(OpenError):
    """Wi-Fi or LocalDevVPN is missing: the message says which."""


class NotPaired(OpenError):
    def __str__(self):
        return "this device no longer accepts sideneko's pairing; pair again"


def host_uuid():
    """The host UUID every RemoteXPC handshake presents (fixed per install)."""
    try:
        return uuid.UUID(state.read_text("host-uuid").strip()).bytes
    except ValueError:
        u = uuid.uuid4()
        try:
            state.write_private(state.path("host-uuid"), str(u))
        except OSError:
            pass
        return u.bytes


def override_endpoint():
    """SIDENEKO_DEVICE=host:port points at a mock device in tests."""
    v = os.environ.get("SIDENEKO_DEVICE", "")
    host, _, port = v.rpartition(":")
    return (host, int(port)) if host and port.isdigit() else None


def tcp_echo(host, wait):
    """Whether a connection to host:P reaches SideNeko's own listener on P: the
    loopback hands every connection for 10.7.0.1 back to this device with
    the addresses swapped and the ports unchanged (LocalDevVPN's
    PacketTunnelProvider, read 2026-11-28; SideNeko's WireGuard server). Without it nothing answers. The
    connection taken has to come from `host`: on a network whose own
    10.7.0.1 answered, nothing reaches the listener."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    dial = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("0.0.0.0", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        dial.settimeout(wait)
        try:
            dial.connect((host, port))
        except (socket.timeout, OSError):
            return False
        listener.settimeout(0.5)
        try:
            taken, peer = listener.accept()
        except (socket.timeout, OSError):
            return False
        taken.close()
        return peer[0] == host
    finally:
        dial.close()
        listener.close()


def udp_echo(host, data, wait):
    """Whether a datagram from a port P to host:P comes back to the socket
    that sent it: LocalDevVPN hands every IPv4 packet for 10.7.0.1 back to
    the device with source and destination address swapped, ports unchanged
    (its PacketTunnelProvider, read 2026-11-28); without it nothing comes
    back."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for _ in range(8):
            port = 49152 + int.from_bytes(os.urandom(2), "big") % 16383
            if port == 62078:
                continue
            try:
                s.bind(("0.0.0.0", port))
                break
            except OSError:
                continue
        else:
            raise OSError("no free UDP port")
        # Connected, so that only what comes from host:port is received.
        s.connect((host, port))
        s.send(data)
        end = time.monotonic() + wait
        got = b""
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return False
            s.settimeout(left)
            try:
                got += s.recv(256)
            except socket.timeout:
                return False
            except ConnectionRefusedError:
                return False
            if data in got:
                return True
    finally:
        s.close()


def route(*, allow_without_wifi=False):
    """None when Wi-Fi and LocalDevVPN are there, else which one is missing
    (NO_WIFI, NO_VPN). LocalDevVPN's echo comes back on mobile data too, so
    Wi-Fi is asked first (`ifconfig`: en0 with an IPv4 address)."""
    if override_endpoint():
        return None
    if not allow_without_wifi and netinfo.wifi_joined() is False:
        log("device: not on Wi-Fi (no IPv4 address on LAN)")
        return NO_WIFI
    # Two tries: back in the foreground, the first can go nowhere while
    # LocalDevVPN comes back (BariStore 1.1.0's logs).
    for _ in range(2):
        word = ("sideneko %s" % os.urandom(8).hex()).encode()
        try:
            if tcp_echo(LOOPBACK, 0.8) or udp_echo(LOOPBACK, word, 0.6):
                return None
            log("device: nothing came back from %s" % LOOPBACK)
        except OSError as e:
            log("device: %s: %s" % (LOOPBACK, e))
        time.sleep(0.3)
    if (wireguard.status() or {}).get("error") and netinfo.wireguard_active():
        return "本機連接埠正被使用。請完全關閉其他側載工具，再點「重新檢查」。"
    return NO_VPN


ANSWERED, CLOSED, SILENT = "answered", "closed", "silent"


def knock(host, port, answer):
    """Does `port` answer an RPPairing handshake (the RemotePairing service)?
    ANSWERED; CLOSED (refused, or something else took it: look elsewhere);
    SILENT (nothing came back: LocalDevVPN is not carrying it)."""
    try:
        s = socket.create_connection((host, port), timeout=3)
    except (ConnectionRefusedError, ConnectionResetError):
        return CLOSED
    except OSError:
        return SILENT
    try:
        if s.getsockname()[1] == port:
            return CLOSED
        s.settimeout(answer)
        s.sendall(rppairing.frame({"message": {"plain": {"_0": rppairing.handshake()}},
                                  "originatedBy": "host", "sequenceNumber": 0}))
        header = rppairing.read_exact(s, 11)
        if header[:9] != b"RPPairing":
            return CLOSED
        reply = json.loads(rppairing.read_exact(s, int.from_bytes(header[9:], "big")))
        return ANSWERED if rppairing.answers_handshake(reply) else CLOSED
    except (OSError, ValueError, rppairing.VerifyError):
        return CLOSED
    finally:
        s.close()


def _saved_port():
    try:
        p = int(state.read_text("device-port").strip())
        return p if p != PAIRING_PORT and 0 < p < 65536 else None
    except ValueError:
        return None


def advertised_ports():
    """Ask this device's mDNS responder for its Remote Pairing service."""
    wifi = netinfo.discover().get("wifi")
    if not wifi:
        return []
    service = "_remotepairing._tcp.local"
    ports = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        def ask(name, kind):
            packet = mdns.header(0, flags=0, questions=1) + mdns.name(name) + struct.pack(">HH", kind, 1)
            sock.sendto(packet, (wifi["addr"], mdns.PORT))

        try:
            sock.bind(("0.0.0.0", 0))
            ask(service, mdns.PTR)
            asked = set()
            deadline = time.monotonic() + 2
            while (remaining := deadline - time.monotonic()) > 0:
                sock.settimeout(remaining)
                packet, source = sock.recvfrom(9000)
                if source[0] != wifi["addr"]:
                    continue
                try:
                    _, _, records = mdns.parse(packet)
                except (ValueError, struct.error, IndexError):
                    continue
                for _, owner, kind, _, _, data, target in records:
                    owner = owner.lower()
                    if kind == mdns.PTR and owner == service and target and target not in asked:
                        asked.add(target)
                        ask(target, mdns.SRV)
                    if kind == mdns.SRV and owner.endswith("." + service) and len(data) >= 6:
                        port = struct.unpack_from(">H", data, 4)[0]
                        if port:
                            ports.add(port)
                if ports:
                    break
        except OSError:
            stage("配對服務探索：未收到本機公告")
    return sorted(ports)


def _save_port(port):
    try:
        state.write_private(state.path("device-port"), str(port))
    except OSError:
        stage("配對服務探索：無法儲存連接埠")


def endpoint():
    """Where the RemotePairing service answers. Usually 49152, but iOS takes
    the first free dynamic port at boot: then the other dynamic ports are
    knocked on, 32 at a time (as sideneko 0.19.1 and Open Minis did), and the
    port found is remembered. This runs only on Wi-Fi (`route`), where a
    closed port refuses at once; the page answers meanwhile (threads)."""
    e = override_endpoint()
    if e:
        return e
    first = [p for p in (_saved_port(), PAIRING_PORT) if p]
    for port in first:
        k = knock(LOOPBACK, port, 5)
        stage("配對服務探索：%d %s" % (port, {
            ANSWERED: "握手驗證通過", CLOSED: "拒絕或回應不符", SILENT: "沒有回應"
        }[k]))
        if k == ANSWERED:
            return LOOPBACK, port
        log("device: port %d refused" % port)
    for port in advertised_ports()[:4]:
        if port not in first:
            first.append(port)
            if knock(LOOPBACK, port, 2) == ANSWERED:
                stage("配對服務探索：本機公告的連接埠已通過握手驗證")
                _save_port(port)
                return LOOPBACK, port
    stage("配對服務探索：檢查本機動態連接埠")
    if netinfo.mobile_only():
        raise NoRoute("行動網路下無法建立新通道。請先開啟飛航模式並保持 LocalDevVPN 連線。")
    log("device: %d is not the pairing service; knocking on the other dynamic ports" % PAIRING_PORT)
    started = time.monotonic()
    ports = [p for p in range(PAIRING_PORT + 1, 65536) if p != 62078 and p not in first]
    with ThreadPoolExecutor(32) as pool:
        pending = set()
        candidates = iter(ports)

        def submit():
            port = next(candidates, None)
            if port is not None:
                pending.add(pool.submit(lambda p: (p, knock(LOOPBACK, p, 0.3)), port))

        for _ in range(32):
            submit()
        while pending and time.monotonic() - started < 75:
            completed, pending = wait(pending, return_when=FIRST_COMPLETED)
            for result in completed:
                port, outcome = result.result()
                if outcome == ANSWERED:
                    _save_port(port)
                    stage("配對服務探索：已驗證動態連接埠")
                    return LOOPBACK, port
                submit()
    raise OpenError("找不到裝置的配對服務。請重新連接本機 VPN，再試一次。")


class Tunnel:
    """Pair-verify, createListener, TLS-PSK, CDTunnel, and our TCP stack on
    it."""

    def __init__(self, record):
        stage("裝置連線：尋找配對服務")
        host, pairing_port = endpoint()
        stage("裝置連線：驗證已儲存的配對")
        try:
            self.control = rppairing.Control.open(host, pairing_port, record)
        except rppairing.NotPaired:
            stage("裝置連線：裝置拒絕既有配對")
            raise NotPaired()
        except rppairing.VerifyError as e:
            stage("裝置連線：配對驗證失敗")
            if "LocalDevVPN" in str(e):
                log("device: %s" % e)
                raise NoRoute(NO_ROUTE)
            raise OpenError("pair-verify: %s" % e)
        log("device: pair-verify ok")
        stage("裝置連線：配對驗證成功，建立通道")
        try:
            port = self.control.create_tcp_listener()
        except rppairing.VerifyError as e:
            self.control.close()
            raise OpenError("tunnel listener: %s" % e)
        try:
            self.sock = socket.create_connection((host, port), timeout=15)
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock.settimeout(15)
            reader, writer = tls_psk.connect(self.sock, self.control.psk)
        except (OSError, tls_psk.TlsError) as e:
            stage("裝置連線：TLS-PSK 握手中斷")
            self.close()
            raise OpenError("tunnel port %d: %s" % (port, e))
        log("device: TLS-PSK tunnel up on port %d" % port)
        stage("裝置連線：TLS-PSK 已完成，等待通道參數")
        try:
            request = json.dumps({"mtu": 16000, "type": "clientHandshakeRequest"}, separators=(",", ":")).encode()
            writer.write(b"CDTunnel" + len(request).to_bytes(2, "big") + request)
            got = b""
            while True:
                got += reader.read()
                if len(got) >= 10:
                    if got[:8] != b"CDTunnel":
                        raise OpenError("CDTunnel answer without its magic")
                    n = int.from_bytes(got[8:10], "big")
                    if len(got) >= 10 + n:
                        info, rest = json.loads(got[10:10 + n]), got[10 + n:]
                        break
        except (OSError, OpenError, tls_psk.TlsError, ValueError) as e:
            stage("裝置連線：未取得有效通道參數")
            self.close()
            raise OpenError("CDTunnel: %s" % e)

        def addr(v):
            try:
                return socket.inet_pton(socket.AF_INET6, str(v).split("/")[0])
            except (OSError, ValueError):
                return None

        client = addr((info.get("clientParameters") or {}).get("address"))
        server = addr(info.get("serverAddress"))
        try:
            rsd_port = int(info.get("serverRSDPort"))
        except (TypeError, ValueError):
            rsd_port = None
        if not client or not server or not rsd_port:
            self.close()
            raise OpenError("incomplete CDTunnel answer: %s" % json.dumps(info)[:300])
        mtu = (info.get("clientParameters") or {}).get("mtu") or 1280
        log("device: tunnel %s -> %s, RSD port %d, MTU %d" % (socket.inet_ntop(socket.AF_INET6, client),
                                                              socket.inet_ntop(socket.AF_INET6, server),
                                                              rsd_port, mtu))
        self.rsd_port = rsd_port
        self.outgoing = queue.Queue()
        self.stack = Stack(client, server, int(mtu), self.outgoing.put)
        self.closed = False
        self.sock.settimeout(None)
        threading.Thread(target=self._read, args=(reader, rest), daemon=True, name="tunnel-in").start()
        threading.Thread(target=self._write, args=(writer,), daemon=True, name="tunnel-out").start()

    def _read(self, reader, rest):
        assembler = Reassembler()
        for p in assembler.push(rest):
            self.stack.deliver(p)
        while True:
            try:
                data = reader.read()
            except tls_psk.TlsError as e:
                if not self.closed:
                    log("device: tunnel closed: %s" % e)
                self.stack.link_down("the tunnel closed: %s" % e)
                self.outgoing.put(None)
                return
            for p in assembler.push(data):
                self.stack.deliver(p)

    def _write(self, writer):
        while True:
            first = self.outgoing.get()
            if first is None:
                return
            batch = [first]
            size = len(first)
            while size < 256 * 1024:
                try:
                    p = self.outgoing.get_nowait()
                except queue.Empty:
                    break
                if p is None:
                    self.outgoing.put(None)
                    break
                batch.append(p)
                size += len(p)
            try:
                writer.write(b"".join(batch))
            except tls_psk.TlsError:
                return

    def close(self):
        self.closed = True
        if hasattr(self, "outgoing"):
            self.outgoing.put(None)
        for c in (getattr(self, "sock", None), getattr(self, "control", None)):
            if c is not None:
                try:
                    c.close()
                except OSError:
                    pass


class Session:
    def __init__(self, record):
        self.tunnel = Tunnel(record)
        stage("裝置連線：等待裝置服務清單")
        try:
            rsd = self.tunnel.stack.connect(self.tunnel.rsd_port)
            try:
                self.services, self.properties = xpc.rsd_handshake(rsd, host_uuid())
            finally:
                rsd.close()
        except (TcpError, xpc.XpcError, TimeoutError) as e:
            stage("裝置連線：RSD 交握失敗")
            self.close()
            raise OpenError("RSD: %s" % e)
        udid = self.properties.get("UniqueDeviceID")
        self.udid = udid if isinstance(udid, str) and udid else record.peer.udid
        log("device: RSD lists %d services" % len(self.services))
        stage("裝置連線：已取得裝置服務清單")

    def close(self):
        self.tunnel.close()

    def port(self, names):
        for name in names:
            if name in self.services:
                return self.services[name]
        raise OpenError("the device does not offer %s (Developer Mode off?)" % names[0])

    def connect(self, names):
        try:
            return self.tunnel.stack.connect(self.port(names))
        except TcpError as e:
            raise OpenError(str(e)) from e
