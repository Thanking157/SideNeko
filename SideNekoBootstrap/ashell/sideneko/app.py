import copy
import os
import threading
import time

from . import VERSION, ashell, catalog, held, http, install, state
from .apple import gsa, portal as portal_mod
from .device import wireguard, jit, services, session as session_mod, tcp, tls_psk, xpc
from .log import line as log, stage
from .pairing import flow
from .sign import bundle, p12

# SideInstaller's eight steps, as its Install tab names them.
STEPS = ("download", "network", "pair", "connect", "signin", "sign", "install", "finish")
PENDING, ACTIVE, WAITING, DONE, FAILED = "pending", "active", "waiting", "done", "failed"

DEVMODE_OFF = "開發者模式尚未開啟。"
NO_DEVICE = "This device is not paired yet."
BUSY = "SideNeko 正在處理另一項操作，請稍後再試。"


class Failure(Exception):
    """A task's end, in words for the page, with SideInstaller's guide for it
    when there's one ({title, steps, action: [label, what] or None})."""

    def __init__(self, message, guide=None):
        super().__init__(message)
        self.guide = guide


class Cancelled(Failure):
    pass


class NotPairedYet(Exception):
    pass


def _bounded(f, secs, why, cleanup=None):
    """f() on a thread of its own, at most `secs` seconds: after a-Shell was
    in the background, a tunnel iOS took away may never answer."""
    out = {}
    lock = threading.Lock()
    expired = False

    def run():
        try:
            value = f()
            with lock:
                if not expired:
                    out["value"] = value
                    return
            if cleanup is not None:
                cleanup(value)
        except BaseException as e:
            out["error"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(secs)
    if t.is_alive():
        stage("連線操作：超過等待上限")
        with lock:
            expired = True
            value = out.pop("value", None)
        if value is not None and cleanup is not None:
            cleanup(value)
        raise session_mod.NoRoute(why)
    if "error" in out:
        raise out["error"]
    return out.get("value")


def words(e):
    """An exception in words for the page; one sideneko didn't expect is
    logged with where it happened."""
    known = (Failure, NotPairedYet, gsa.LoginError, portal_mod.PortalError, install.InstallError,
             catalog.CatalogError, http.HttpError, session_mod.OpenError, bundle.BundleError, p12.P12Error, jit.JitError,
             services.ServiceError, tcp.TcpError, xpc.XpcError, tls_psk.TlsError, RuntimeError, ValueError, OSError,
             TimeoutError)
    if isinstance(e, known):
        return str(e) or type(e).__name__
    log("app: unexpected error")
    return "SideNeko 遇到未預期的錯誤。"


BOOT = os.urandom(6).hex()


def boot_id():
    """This run's id: the page reloads when it changes (a new sideneko)."""
    return BOOT


def _text(d, k):
    v = d.get(k) if isinstance(d, dict) else None
    return v if isinstance(v, str) else ""


def display_name(d):
    """An installed app's name as its Home Screen shows it."""
    return _text(d, "CFBundleDisplayName") or _text(d, "CFBundleName") or _text(d, "CFBundleIdentifier")


def sign_failure(e):
    """A signing failure, with SideInstaller's guide for it when there's one."""
    m = str(e).lower()
    if "app id" in m and ("all 10" in m or "no app id left" in m):
        guide = {"title": "App ID 名額已用完", "action": None, "steps": [
            "免費 Apple 帳號每週最多可註冊 10 個 App ID，每個 App 使用一個。", "請等其中一個 App ID 到期，或使用另一個 Apple 帳號。"]}
    elif "1102" in m:
        guide = {"title": "Apple 不允許此帳號簽署", "action": None, "steps": [
            "這個 Apple 帳號無法使用開發者服務。", "請使用另一個 Apple 帳號。"]}
    elif "2160" in m:
        guide = {"title": "驗證 Apple 帳號的電子郵件", "action": None, "steps": [
            "請到 account.apple.com 驗證電子郵件。", "驗證後再安裝一次。"]}
    elif "register this iphone" in m or "註冊這台 iphone" in m or "8220" in m:
        guide = {"title": "Apple 無法註冊這台 iPhone", "action": None, "steps": [
            "每個團隊每年最多可註冊 100 台裝置。", "請稍後再試，或使用另一個 Apple 帳號。"]}
    else:
        guide = None
    if isinstance(e, install.InstallError):
        return Failure(str(e), guide)
    log("sign: %s" % e)
    return Failure("簽署失敗。請依畫面提示處理，或在 a-Shell 輸入 log 查看診斷摘要。", guide)

def saved_team():
    """The team saved for the signed-in Apple ID: (id, name, free or None)."""
    lines = [l.strip() for l in state.read_text("team").splitlines()]
    if not lines or not lines[0]:
        return None
    kind = lines[2] if len(lines) > 2 else ""
    return lines[0], lines[1] if len(lines) > 1 else "", True if kind == "free" else False if kind == "paid" else None


class App:
    def __init__(self):
        self.lock = threading.RLock()
        self.busy_lock = threading.Lock()
        self.session_lock = threading.Lock()
        self.apple_lock = threading.Lock()
        self.session = None
        self.apple_pair = None      # (GrandSlam, Account)
        self.answers = {}           # question id -> [Event, answer]
        self.job = 0                # which install or task runs: a cancelled one ends without a word
        self.current = None         # its Cancel (an Event), which its thread also has in `local`
        self.local = threading.local()
        self.i = {
            "device": {"paired": False, "name": "", "udid": "", "model": "", "ios": "", "devmode": None,
                       "vpn": None},
            "run": self._run(),
            "question": None, "next_id": 0, "pairing": None,
        }
        record = flow.load_record()
        if record is not None:
            self.i["device"].update(paired=True, udid=record.peer.udid, name=record.peer.name,
                                    model=record.peer.model)
        self.route_lock = threading.Lock()
        self.check_network()

    @staticmethod
    def _run():
        return {"running": False, "steps": [
            {"key": k, "title": t, "state": PENDING} for k, t in zip(STEPS, (
                "驗證 SideNeko IPA", "連接本機 VPN", "配對這台裝置", "建立本機連線",
                "登入 Apple 帳號", "簽署 SideNeko", "安裝 SideNeko", "完成設定"))
        ], "status": "", "progress": None, "error": "", "guide": None, "done": None}

    def snapshot(self):
        with self.lock:
            return copy.deepcopy({"boot": boot_id(), "vpn": self.i["device"]["vpn"],
                                  "run": self.i["run"], "question": self.i["question"],
                                  "pairing": self.i["pairing"], "busy": self.busy()})

    def ask(self, kind, title, message="", options=(), steps=(), notes=(), button="", email=""):
        """Shows a popup and waits for its answer (None: closed or cancelled)."""
        event = threading.Event()
        with self.lock:
            if self.stopped():
                return None
            self.i["next_id"] += 1
            qid = self.i["next_id"]
            self.answers[qid] = [event, None]
            self.i["question"] = {"id": qid, "kind": kind, "title": title, "message": message,
                                  "options": list(options), "steps": list(steps), "notes": list(notes),
                                  "button": button, "email": email}
        event.wait()
        with self.lock:
            answer = self.answers.pop(qid, [None, None])[1]
            if self.i["question"] and self.i["question"]["id"] == qid:
                self.i["question"] = None
        return answer

    def answer(self, qid, value):
        with self.lock:
            slot = self.answers.get(qid)
            if slot is None or slot[0].is_set():
                return False
            slot[1] = value
            slot[0].set()
            return True

    def _close_questions(self):
        """Every waiting popup answered with None (a cancel)."""
        with self.lock:
            for slot in self.answers.values():
                slot[1] = None
                slot[0].set()
            self.i["question"] = None

    def choose(self, title, message, options):
        v = self.ask("choice", title, message, options)
        return v if isinstance(v, str) else None

    def busy(self):
        if self.busy_lock.acquire(blocking=False):
            self.busy_lock.release()
            return False
        return True

    def stopped(self):
        """Whether the install or task of this thread was cancelled."""
        cancel = getattr(self.local, "cancel", None)
        return cancel is not None and cancel.is_set()

    def check_cancel(self):
        if self.stopped():
            raise Cancelled("Cancelled.")

    def show(self, text):
        """The run's or task's status line, whatever happened to it."""
        with self.lock:
            if self.i["run"]["running"]:
                self.i["run"].update(status=text, progress=None)

    def status(self, text):
        """The status line; a cancelled run's or task's thread stops here."""
        self.check_cancel()
        self.show(text)

    def progress(self, text, pct):
        self.check_cancel()
        with self.lock:
            if self.i["run"]["running"]:
                self.i["run"].update(status=text, progress=min(int(pct), 100))

    def _start(self):
        """Takes the busy lock for a new install or task: (its number, its
        Cancel), or None while another runs."""
        if not self.busy_lock.acquire(blocking=False):
            return None
        with self.lock:
            self.job += 1
            self.current = threading.Event()
            return self.job, self.current

    def check_network(self):
        """The header's tunnel dot: Wi-Fi and LocalDevVPN checked in the
        background, unless an install or a task is using them."""
        if self.busy() or not self.route_lock.acquire(blocking=False):
            return
        with self.lock:
            self.i["device"]["vpn"] = None

        if ashell.is_ashell():
            wireguard.start()

        def check():
            connected = False
            try:
                connected = session_mod.route() is None
            except OSError:
                pass
            finally:
                try:
                    with self.lock:
                        if not self.busy():
                            self.i["device"]["vpn"] = connected
                finally:
                    self.route_lock.release()

        threading.Thread(target=check, daemon=True, name="route").start()

    def check_route(self):
        why = session_mod.route()
        with self.lock:
            self.i["device"]["vpn"] = why is None
        if why:
            raise session_mod.NoRoute(why)

    def device(self):
        """A live session (reused while it answers), or why there's none."""
        with self.session_lock:
            s = self.session
            if s is not None:
                try:
                    dm = _bounded(lambda: services.developer_mode(s), 10, session_mod.NO_ROUTE)
                    with self.lock:
                        self.i["device"]["devmode"] = dm
                    return s
                except Exception:
                    log("device: the kept tunnel doesn't answer; opening a new one")
                    s.close()
                    self.session = None
            mobile = getattr(self.local, "mobile_data", False)
            if mobile:
                self.mobile_prompt("請開啟飛航模式，保持 Wi‑Fi 關閉，並確認 LocalDevVPN 已連線。")
                if session_mod.route(allow_without_wifi=True):
                    raise Failure("無法連到 LocalDevVPN。請確認飛航模式下 LocalDevVPN 仍已連線。")
            else:
                self.check_route()
            record = flow.load_record()
            if record is None:
                raise NotPairedYet(NO_DEVICE)
            s = _bounded(lambda: session_mod.Session(record), 100,
                         "建立裝置通道逾時。請確認本機 VPN 已連線再試。",
                         cleanup=lambda session: session.close())
            try:
                values = _bounded(lambda: services.device_values(s), 8, session_mod.NO_ROUTE)
            except Exception:
                stage("裝置資訊：讀取未完成，使用探索服務的資料")
                values = {}
            try:
                dm = _bounded(lambda: services.developer_mode(s), 8, session_mod.NO_ROUTE)
            except Exception:
                stage("開發者模式：未收到狀態")
                dm = None

            def field(k, rsd):
                for v in (values.get(k), s.properties.get(rsd)):
                    if isinstance(v, str) and v:
                        return v
                return ""

            with self.lock:
                d = self.i["device"]
                d.update(devmode=dm, paired=True, udid=field("UniqueDeviceID", "UniqueDeviceID") or s.udid,
                         name=field("DeviceName", "DeviceName") or record.peer.name,
                         model=field("ProductType", "ProductType") or record.peer.model,
                         ios=field("ProductVersion", "OSVersion"))
            self.session = s
            return s

    def mobile_prompt(self, message):
        if self.ask("mobile", "行動網路模式（Beta）", message=message, button="繼續") is not True:
            raise Cancelled("已取消行動網路安裝。若飛航模式仍開著，請關閉。")
        self.check_cancel()

    def drop_session(self):
        with self.session_lock:
            if self.session is not None:
                self.session.close()
            self.session = None

    def pair_now(self):
        """A new pairing: announced to Settings, the code shown when it asks
        (on the page, and in the Picture in Picture that keeps a-Shell
        running behind Settings)."""
        go = self.ask("pairing", "配對這台 iPhone", button="開始配對", steps=[
            "點「開始配對」，再開啟「設定 › 隱私權與安全性 › 開發者模式」。",
            "點最下方的「與 SideNeko 配對」（Pair with SideNeko）。",
            "輸入裝置解鎖密碼，再輸入 SideNeko 顯示的配對碼。",
            "回到 %s。" % ashell.app_name()], notes=[
            "若找不到開發者模式，請先開始配對，再回到「設定」查看。",
            "子母畫面會在你操作「設定」時讓安裝器繼續執行，並顯示配對碼。"]) is True
        if not go:
            raise Cancelled("Pairing cancelled.")

        def on_event(kind, value):
            # Called from the announcer's threads: shown, never raised from.
            if kind == "waiting":
                with self.lock:
                    self.i["pairing"] = {"code": None}
                self.show("正在等待「設定」回應")
            elif kind == "code":
                code, attempt = value
                with self.lock:
                    self.i["pairing"] = {"code": code}
                self.show("請在「設定」輸入新的配對碼" if attempt > 1 else "請在「設定」輸入配對碼")
            elif kind == "wrong":
                with self.lock:
                    self.i["pairing"] = {"code": None}
                self.show("配對碼不正確。請再點一次「與 SideNeko 配對」取得新配對碼（還能試 %d 次）。" % value)
            elif kind == "paired":
                self.show("裝置已配對")

        try:
            record = flow.run(on_event, getattr(self.local, "cancel", None))
        except flow.Failed as e:
            if str(e) == flow.CANCELLED:
                raise Cancelled("已取消配對。") from e
            log("pair: %s" % e)
            reason = str(e)
            if any("\u4e00" <= char <= "\u9fff" for char in reason):
                raise Failure(reason) from e
            raise Failure("配對失敗。請確認本機網路權限、開發者模式和配對碼，再試一次。") from e
        finally:
            with self.lock:
                self.i["pairing"] = None
        self.drop_session()
        with self.lock:
            self.i["device"].update(paired=True, udid=record.peer.udid, name=record.peer.name,
                                    model=record.peer.model)
        return record

    def apple(self):
        """The signed-in Apple ID: kept while its token lasts, the saved one
        renewed without a password, else a sign-in popup."""
        with self.apple_lock:
            if self.apple_pair and self.apple_pair[1].token_fresh():
                return self.apple_pair
            saved = gsa.Account.load()
            if saved is not None:
                self.status("正在使用已儲存的登入資料")
                try:
                    self.apple_pair = gsa.resume()
                    return self.apple_pair
                except Exception as e:
                    log("apple: the saved sign-in didn't work (%s); asking for the password" % e)
            answer = self.ask("signin", "登入你的 Apple 帳號",
                              "登入會使用 Apple 與第三方 Anisette 服務來驗證裝置。"
                              "密碼與驗證碼只會暫存在記憶體。",
                              email=saved.email if saved else "")
            if not isinstance(answer, dict):
                raise Cancelled("已取消登入。")
            email = str(answer.get("email") or "").strip().lower()
            password = str(answer.get("password") or "")
            if not email or not password:
                raise Cancelled("已取消登入。")

            def ask_code(prompt):
                v = self.ask("code", "驗證碼", prompt.message,
                             ["%s\t%s" % (value, label) for value, label in prompt.options])
                return v if isinstance(v, str) else None

            try:
                gs, account = gsa.login(email, password, ask_code, self.status, http.Client(timeout=60, user_agent="SideNeko/" + VERSION))
            except gsa.Cancelled:
                raise Cancelled("已取消登入。")
            except gsa.LoginError as error:
                log("apple: %s" % error)
                raise Failure("Apple 帳號登入失敗。請確認帳號、密碼及驗證碼，或稍後再試。") from error
            try:
                account.save()
            except OSError as e:
                raise Failure("登入成功，但無法儲存登入資料。（%s）" % e)
            self.apple_pair = (gs, account)
            return self.apple_pair

    def portal(self, apple):
        return portal_mod.Portal(apple[0], apple[1])

    def team(self, apple):
        """The team that signs: saved, or asked once when Apple lists several."""
        saved = saved_team()
        self.status("正在讀取你的開發者團隊")
        teams = self.portal(apple).teams()
        if not teams:
            raise Failure("這個 Apple 帳號沒有開發者團隊。")
        team = teams[0]
        matching = next((item for item in teams if saved and item.id == saved[0]), None)
        if matching:
            team = matching
        elif len(teams) > 1:
            labels = ["%s · %s (%s)" % ("免費" if t.free else "付費", t.name, t.id) for t in teams]
            pick = self.choose("要用哪個團隊簽署？", "免費團隊簽署的 App 有效期為 7 天，付費團隊通常為一年。", labels)
            if pick not in labels:
                raise Cancelled("Cancelled.")
            team = teams[labels.index(pick)]
        try:
            state.write_private(state.path("team"), "%s\n%s\n%s" % (team.id, team.name, "free" if team.free else "paid"))
        except OSError:
            pass
        return team

    def context(self, apple, team):
        with self.lock:
            udid, name = self.i["device"]["udid"], self.i["device"]["name"] or "iPhone"
        return install.Context(self.portal(apple), team, udid, name, self.choose, self.status, self.progress)

    def set_step(self, key, st):
        with self.lock:
            for s in self.i["run"]["steps"]:
                if s["key"] == key:
                    s["state"] = st

    def cancel_install(self):
        with self.lock:
            r = self.i["run"]
            if r["running"]:
                r.update(running=False, progress=None, error="Install cancelled.")
                for s in r["steps"]:
                    if s["state"] in (ACTIVE, WAITING):
                        s["state"] = PENDING
                if self.current is not None:
                    self.current.set()
            self.i["pairing"] = None
        self._close_questions()
        log("install: cancelled")

    def start_install(self, mobile_data=False):
        started_job = self._start()
        if started_job is None:
            raise Failure(BUSY)
        number, cancel = started_job
        with self.lock:
            self.i["run"] = dict(self._run(), running=True)

        def run():
            self.local.cancel = cancel
            self.local.mobile_data = mobile_data
            try:
                try:
                    done, error, guide = self.install_run(), None, None
                except Failure as e:
                    done, error, guide = None, str(e), e.guide
                except Exception as e:
                    log("install: %s" % words(e))
                    error = str(e) if isinstance(e, catalog.CatalogError) else (
                        "安裝遇到錯誤。請檢查網路後再試一次，也可在 a-Shell 輸入 log 查看診斷摘要。"
                    )
                    done, guide = None, None
                with self.lock:
                    if self.job != number or cancel.is_set():
                        log("install: ended after its cancel")
                        return
                    r = self.i["run"]
                    r.update(running=False, progress=None)
                    if error is None:
                        log("install: done: %s" % done["title"])
                        wireguard.stop()
                        r["done"] = done
                    else:
                        log("install: stopped: %s" % error)
                        # A cancel (a popup closed) isn't a failure: the step is left undone.
                        st = PENDING if error.endswith("cancelled.") or error.startswith("已取消") else FAILED
                        for s in r["steps"]:
                            if s["state"] in (ACTIVE, WAITING):
                                s["state"] = st
                                break
                        r["error"], r["guide"] = error, guide
                    self.i["question"], self.i["pairing"] = None, None
            finally:
                self.busy_lock.release()

        threading.Thread(target=run, daemon=True, name="install").start()


    def install_run(self):
        mobile = getattr(self.local, "mobile_data", False)
        self.status("正在檢查已發布的 SideNeko IPA")
        self.set_step("download", ACTIVE)
        ipa = catalog.download(self.progress, self.check_cancel)
        self.check_cancel()
        self.set_step("download", DONE)

        self.set_step("network", ACTIVE)
        if ashell.is_ashell():
            if mobile and session_mod.netinfo.wireguard_active():
                raise Failure("行動網路模式需要 LocalDevVPN。請切換 VPN 或改用 Wi‑Fi 安裝。")
            if not mobile:
                wireguard.start()
        why = None if mobile else session_mod.route()
        with self.lock:
            self.i["device"]["vpn"] = why is None
        if why:
            if self.ask("network", "請連接本機 VPN", message="已驗證下載檔。"+why, button="重新檢查") is not True:
                raise Cancelled("已取消安裝。")
            self.check_cancel()
            why = session_mod.route()
            if why:
                raise Failure(why)
            with self.lock:
                self.i["device"]["vpn"] = True
        self.set_step("network", DONE)
        # 2 · Get pairing file, 3 · Open the device link.
        paired_now = False
        while True:
            if flow.load_record() is None:
                self.set_step("pair", WAITING)
                try:
                    self.pair_now()
                except Cancelled:
                    raise
                except Failure as error:
                    if mobile and not str(error).startswith(("等待配對", "配對在", "無法儲存")):
                        log("mobile pairing: %s" % error)
                        raise Failure("無法完成首次配對。若設定未顯示配對入口，請先用 Wi‑Fi 配對一次。") from error
                    raise
                paired_now = True
            self.set_step("pair", DONE)
            self.set_step("connect", ACTIVE)
            self.status("正在建立本機連線")
            # An iPhone paired just now starts its pairing service then: looked for again a few times.
            last = None
            for attempt in range(3 if paired_now else 1):
                if attempt:
                    time.sleep(3)
                    self.check_cancel()
                try:
                    self.check_cancel()
                    s = self.device()
                    last = None
                    break
                except (session_mod.OpenError, NotPairedYet) as e:
                    last = e
            if last is None:
                session = s
                break
            if isinstance(last, session_mod.NotPaired) and not paired_now:
                if mobile:
                    raise Failure("裝置不接受既有配對。請透過 Wi‑Fi 重新配對，再試行動網路模式。")
                log("install: the iPhone no longer takes the saved pairing; pairing again")
                try:
                    os.remove(flow.record_path())
                except OSError:
                    pass
                self.set_step("connect", PENDING)
                continue
            if isinstance(last, session_mod.NoRoute):
                if mobile:
                    raise Failure("無法建立本機連線。請確認飛航模式及 LocalDevVPN，或改用 Wi‑Fi。")
                raise Failure(str(last))
            if mobile:
                raise Failure("無法連接這台裝置。請確認本機 VPN 已連線，或改用 Wi‑Fi。")
            raise Failure("無法連接這台裝置。請確認本機 VPN 已連線，再重試。（%s）" % last)
        with self.lock:
            devmode, ios = self.i["device"]["devmode"], self.i["device"]["ios"]
        if devmode is False:
            raise Failure(DEVMODE_OFF, {"title": "開啟開發者模式", "action": [
                "在「設定」顯示開發者模式", "devmode_show"], "steps": [
                "請到「設定 › 隱私權與安全性 › 開發者模式」開啟此功能。",
                "裝置重新啟動後，請解鎖並點「開啟」。",
                "在 %s 輸入 sideneko 再試一次。" % ashell.app_name()]})
        if ios and int(ios.split(".")[0]) < 27:
            raise Failure("SideNeko 安裝器需要 iOS 或 iPadOS 27 以上。")
        self.set_step("connect", DONE)
        if mobile:
            self.mobile_prompt("請關閉飛航模式，確認行動數據已恢復，再繼續登入與簽署。")

        self.set_step("signin", ACTIVE)
        apple = self.apple()
        team = self.team(apple)
        self.set_step("signin", DONE)
        try:
            self.set_step("sign", ACTIVE)
            ctx = self.context(apple, team)
            prepared = install.sign(ctx, install.shared(ctx), ipa)
            self.set_step("sign", DONE)
            self.set_step("install", ACTIVE)
            self.check_cancel()
            if mobile:
                session = self.device()
            install.install(session, prepared, lambda stage, pct: self.progress(stage, pct))
            self.set_step("install", DONE)
        except (install.InstallError, portal_mod.PortalError, bundle.BundleError, p12.P12Error) as e:
            raise sign_failure(e)
        finally:
            try:
                os.remove(install.signed_path())
            except FileNotFoundError:
                pass
        self.set_step("finish", DONE)
        return {"title": "SideNeko 安裝完成。若飛航模式仍開著，請關閉。" if mobile else "SideNeko 已安裝", "trust": True}
