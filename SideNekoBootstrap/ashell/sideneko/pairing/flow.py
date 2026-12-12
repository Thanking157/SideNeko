"""One pairing run in a-Shell: announce sideneko as a pairable host through
the ways a-Shell has (announcer.py; BariStore's docs/pairing.md) and wait for
Settings to connect. The code is made when the iPhone asks for it (after
"Pair with SideNeko" and the passcode), as Open Minis and rootshell did, and
shown in the page's Picture in Picture over Settings: a-Shell posts no
notifications, and the Picture in Picture is also what keeps a-Shell running
behind Settings. Up to three tries, each with a new code."""

import threading
import time

from .. import ashell, state
from ..log import line as log, stage
from . import announcer, identity, ways

DISPLAY_NAME = "SideNeko"
TRIES = 3
WAIT_FOR_DEVICE = 10 * 60
# The first sends happen with a-Shell in front (the tap on Pair), where iOS
# asks for Local Network access; nothing sent by then means it was refused.
LOCAL_NETWORK_WAIT = 20
CANCELLED = "Pairing cancelled."
LOCAL_NETWORK = "%s may not use the local network: turn it on in Settings › Privacy & Security › Local Network." % \
    ashell.app_name()


def record_path():
    return state.path("pairing.plist")


def load_record():
    try:
        with open(record_path(), "rb") as f:
            return identity.PairingRecord.from_bytes(f.read())
    except OSError:
        return None


class Failed(Exception):
    pass


def run(on_event, cancelled=None):
    """Pairs; the PairingRecord. `on_event(kind, value)`: ("waiting", None),
    ("code", (code, attempt)), ("wrong", tries_left), ("paired", name).
    `cancelled` (an Event): the page's Cancel, within a second."""
    done = threading.Event()
    seen = {"wrong": 0}

    def on_state(st, text):
        stage("配對：" + st)
        if st == "announcing":
            on_event("waiting", None)
        elif st == "code":
            on_event("code", (text, ann.tries))
        elif st == "wrong":
            seen["wrong"] += 1
            on_event("wrong", TRIES - seen["wrong"])
            if seen["wrong"] >= TRIES:
                done.set()
        elif st in ("paired", "failed", "stopped"):
            done.set()

    broadcast_stages = {
        "announcement sent": "配對廣播：已交給系統傳送，等待設定連入",
        "announcement restarted": "配對廣播：已重建網路連線並重新廣播",
        "announcement send failures": "配對廣播：連續傳送失敗，準備重新廣播",
        "announcement listener failures": "配對廣播：無法接受連線，準備重建連接埠",
    }

    def pairing_log(message):
        log("pair: %s" % message)
        if message in broadcast_stages:
            stage(broadcast_stages[message])
        elif message in {"waiting for M1", "waiting for M3", "M3 received", "M4 sent",
                       "waiting for M5", "M5 received", "M6 sent: paired"}:
            stage("配對握手：" + message)
        elif message.startswith("a-Shell was suspended"):
            stage("配對：偵測到背景執行中斷")
        elif message.startswith("connection ended at "):
            stage("配對握手中斷：" + message.removeprefix("connection ended at "))

    ann = announcer.Announcer(state.home(), DISPLAY_NAME, ways.DEFAULT, on_state=on_state,
                              on_log=pairing_log)
    if not ann.start():
        raise Failed(_why(ann.error))
    try:
        started = time.monotonic()
        while not done.wait(1):
            if cancelled is not None and cancelled.is_set():
                raise Failed(CANCELLED)
            waited = time.monotonic() - started
            if waited > LOCAL_NETWORK_WAIT and ann.state == "announcing" and not ann.sent_once:
                log("pair: nothing could be sent (%s): no Local Network access" % "; ".join(
                    w.last_error for w in ann.ways if w.last_error))
                raise Failed(LOCAL_NETWORK)
            if waited > WAIT_FOR_DEVICE:
                log("pair: overall deadline reached")
                raise Failed("等待配對逾時。請回到安裝器重新開始配對。")
        if cancelled is not None and cancelled.is_set():
            raise Failed(CANCELLED)
        if ann.state == "paired" and ann.record:
            try:
                encoded = ann.record.to_xml()
                state.write_private(record_path(), encoded)
                saved = load_record()
                if saved is None or saved.to_xml() != encoded:
                    raise OSError("pairing record could not be read back")
            except OSError as error:
                log("pair: record write or read-back failed")
                raise Failed("無法儲存配對紀錄。請確認裝置有可用空間，再重新配對。") from error
            log("pair: record saved and read back")
            stage("配對紀錄：儲存與讀回成功")
            on_event("paired", ann.record.peer.name)
            return ann.record
        if seen["wrong"] >= TRIES:
            raise Failed("Pairing failed after three tries")
        raise Failed(_why(ann.error) if ann.error else "pairing stopped")
    finally:
        ann.stop()


def _why(error):
    if "Wi-Fi" in error:
        return "首次配對需要 Wi‑Fi。請連上 Wi‑Fi，再開始配對。"
    return error
