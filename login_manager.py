"""Muse 一键登录：弹出可见 Chrome，登录完成后自动抓取 Cookie 并加入账号池。

流程：
1. 用独立 profile 启动有头 Chrome（不影响生成用的 headless 实例）；
2. 打开 muse.ai；若用户填了邮箱/密码，尽力自动填入（多一步验证码仍需本人完成）；
3. 每 2 秒读取一次浏览器 Cookie，出现 hatch_sess 即视为登录成功；
4. 自动写入账号池并关闭登录窗口。
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import time

from cdp import CDP, http_json

SITE = "https://muse.ai/"
ESSENTIAL = "hatch_sess"
LOGIN_TIMEOUT = 300


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _kill_tree(proc) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=10)
        else:
            proc.terminate()
            proc.wait(timeout=5)
    except Exception:
        pass


class LoginSession:
    def __init__(self, cfg, store, label: str = "", email: str = "",
                 password: str = "", profile: str | None = None):
        self.cfg = cfg
        self.store = store
        self.label = (label or "").strip() or "muse-" + time.strftime("%m%d-%H%M")
        self.email = (email or "").strip()
        self.password = password or ""
        self.state = "starting"
        self.message = "正在打开浏览器…"
        self.account = None
        self.error = ""
        self._proc = None
        self._page = None
        self._stop = threading.Event()
        self._thread = None
        self._port = _free_port()
        self._ephemeral = profile is None
        self._profile = profile or os.path.join(
            cfg.data_dir, "login-profiles",
            "single-" + time.strftime("%Y%m%d-%H%M%S"))
        self._filled = False

    @property
    def running(self) -> bool:
        return self.state in ("starting", "waiting")

    def snapshot(self) -> dict:
        return {"state": self.state, "message": self.message,
                "label": self.label, "account": self.account,
                "error": self.error, "running": self.running}

    def start(self) -> None:
        os.makedirs(self._profile, exist_ok=True)
        args = [
            self.cfg.chromium,
            f"--remote-debugging-port={self._port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={self._profile}",
            "--new-window", "--start-maximized",
            "--no-first-run", "--no-default-browser-check",
            "--disable-background-networking",
            SITE,
        ]
        cwd = self.cfg.home_dir if os.path.isdir(self.cfg.home_dir) else None
        self._proc = subprocess.Popen(args, cwd=cwd,
                                      stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # ---------------- 内部 ----------------
    def _connect(self) -> None:
        deadline = time.time() + 30
        last = None
        while time.time() < deadline and not self._stop.is_set():
            try:
                targets = http_json(f"http://127.0.0.1:{self._port}/json", timeout=2)
                pages = [t for t in targets if t.get("type") == "page"
                         and (t.get("url") or "").startswith(("http://", "https://"))]
                if pages:
                    # 启动时常有 about:blank，优先连 muse.ai 页面
                    pages.sort(key=lambda t: 0 if "muse.ai" in (t.get("url") or "") else 1)
                    self._page = CDP(pages[0]["webSocketDebuggerUrl"], timeout=20)
                    return
            except Exception as exc:  # noqa: BLE001
                last = exc
            time.sleep(0.5)
        raise RuntimeError(f"浏览器界面未就绪: {last}")

    def _run(self) -> None:
        try:
            self._connect()
            self.message = "请在弹出的浏览器窗口登录 muse.ai，登录成功后会自动导入"
            self.state = "waiting"
            started = time.time()
            deadline = started + LOGIN_TIMEOUT
            while time.time() < deadline and not self._stop.is_set():
                if self._proc is not None and self._proc.poll() is not None:
                    self.state = "cancelled"
                    self.message = "浏览器窗口已关闭，已跳过该账号"
                    return
                cookies = self._read_cookies()
                if cookies.get(ESSENTIAL):
                    self._save(cookies)
                    return
                if self.email and self.password and not self._filled:
                    try:
                        self._autofill()
                    except Exception:  # noqa: BLE001
                        pass
                self.message = (f"等待你在浏览器里完成登录…已等待 "
                                f"{int(time.time() - started)} 秒"
                                f"（最多 {LOGIN_TIMEOUT} 秒）")
                self._stop.wait(2)
            if not self._stop.is_set():
                self.state = "timeout"
                self.message = "等待登录超时，请重试"
        except Exception as exc:  # noqa: BLE001
            if not self._stop.is_set():
                self.state = "error"
                self.message = f"登录失败：{exc}"
                self.error = str(exc)
        finally:
            self._close()
            if self._ephemeral:
                # 每次登录用全新 profile，避免带上前一个账号的登录态
                threading.Thread(target=self._cleanup_profile, daemon=True).start()

    def _cleanup_profile(self) -> None:
        """Chrome 退出后文件句柄才释放，重试几秒再删。"""
        for _ in range(20):
            if not os.path.isdir(self._profile):
                return
            try:
                shutil.rmtree(self._profile)
                return
            except OSError:
                time.sleep(0.5)

    def _read_cookies(self) -> dict:
        if not self._page:
            return {}
        try:
            reply = self._page.send("Network.getAllCookies", {}, timeout=10)
            items = reply.get("result", {}).get("cookies", [])
        except Exception:  # noqa: BLE001
            # 页面导航后 WS 可能失效，重连一次
            try:
                self._page.close()
            except Exception:  # noqa: BLE001
                pass
            self._page = None
            self._connect()
            return {}
        return {c["name"]: c for c in items
                if c.get("name") and "muse.ai" in (c.get("domain") or "")}

    def _save(self, cookies: dict) -> None:
        values = {name: c.get("value", "") for name, c in cookies.items()
                  if c.get("value")}
        expires = {name: int(c["expires"]) for name, c in cookies.items()
                   if isinstance(c.get("expires"), (int, float)) and c["expires"] > 0}
        acc = self.store.add_account(values, self.label, cookies_exp=expires)
        self.account = {"id": acc["id"], "label": acc["label"],
                        "cookie_count": len(values)}
        self.state = "success"
        self.message = "登录成功，账号已加入账号池"

    # ---------------- 尽力自动填写 ----------------
    @staticmethod
    def _js_value(selector: str, value: str) -> str:
        return (
            "(() => {"
            f"const el = document.querySelector({json.dumps(selector)});"
            "if (!el) return false;"
            "const setter = Object.getOwnPropertyDescriptor("
            "HTMLInputElement.prototype, 'value').set;"
            f"setter.call(el, {json.dumps(value)});"
            "el.dispatchEvent(new Event('input', {bubbles:true}));"
            "el.dispatchEvent(new Event('change', {bubbles:true}));"
            "el.focus();return true;"
            "})()"
        )

    def _press_enter(self) -> None:
        base = {"windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
                "key": "Enter", "code": "Enter"}
        self._page.send("Input.dispatchKeyEvent", {"type": "keyDown", **base})
        self._page.send("Input.dispatchKeyEvent", {"type": "keyUp", **base})

    def _click_login_entry(self) -> None:
        self._page.js(
            "(() => {"
            "const rx = /sign in|log in|login|continue|next|email|"
            "登录|继续|邮箱/i;"
            "const el = [...document.querySelectorAll('button,a,[role=button]')]"
            ".find(e => e.offsetParent !== null && rx.test((e.innerText||'').trim()));"
            "if (el) { el.click(); return el.innerText.trim(); }"
            "return '';"
            "})()")

    def _autofill(self) -> None:
        selector = ('input[type=email],input[name*="email" i],'
                    'input[autocomplete="username"],input[type=text]')
        found = False
        for _ in range(10):
            if self._stop.is_set():
                return
            if self._page.js(f"!!document.querySelector({json.dumps(selector)})"):
                found = True
                break
            try:
                self._click_login_entry()
            except Exception:  # noqa: BLE001
                pass
            self._stop.wait(2)
        if not found:
            self._filled = True
            return
        self._page.js(self._js_value(selector, self.email))
        self._press_enter()
        self._stop.wait(2)
        if self.password:
            pwd_selector = 'input[type=password]'
            if self._page.js(f"!!document.querySelector({json.dumps(pwd_selector)})"):
                self._page.js(self._js_value(pwd_selector, self.password))
                self._press_enter()
        self._filled = True

    def cancel(self) -> None:
        self._stop.set()
        if self.running:
            self.state = "cancelled"
            self.message = "已取消登录"
        self._close()

    def _close(self) -> None:
        page, self._page = self._page, None
        if page is not None:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
        proc, self._proc = self._proc, None
        _kill_tree(proc)


class LoginManager:
    """同一时间只允许一个登录窗口；批量时按顺序逐个弹出。"""

    def __init__(self, cfg, store):
        self.cfg = cfg
        self.store = store
        self._lock = threading.Lock()
        self._session: LoginSession | None = None
        self._queue: list[dict] = []
        self._done: list[dict] = []
        self._total = 0
        self._active = False
        self._cancel = threading.Event()
        self._batch_dir = ""

    def start(self, label: str = "", email: str = "", password: str = "") -> dict:
        with self._lock:
            if self._active or (self._session and self._session.running):
                return self._snapshot_locked()
            self._session = LoginSession(self.cfg, self.store, label, email, password)
            self._session.start()
            return self._snapshot_locked()

    def start_batch(self, items: list[dict]) -> dict:
        items = [i for i in items if (i.get("label") or i.get("email")
                                      or i.get("password"))][:50]
        with self._lock:
            if self._active or (self._session and self._session.running):
                return self._snapshot_locked()
            self._done = []
            self._total = len(items)
            self._cancel.clear()
            self._queue = items
            if not items:
                self._active = False
                return self._snapshot_locked()
            self._batch_dir = os.path.join(
                self.cfg.data_dir, "login-profiles",
                "batch-" + time.strftime("%Y%m%d-%H%M%S"))
            self._active = True
            self._spawn_locked()
            threading.Thread(target=self._drain, daemon=True).start()
            return self._snapshot_locked()

    def _spawn_locked(self) -> None:
        item = self._queue.pop(0)
        profile = os.path.join(self._batch_dir, str(self._total - len(self._queue)))
        self._session = LoginSession(
            self.cfg, self.store, item.get("label", ""),
            item.get("email", ""), item.get("password", ""), profile=profile)
        self._session.start()

    def _drain(self) -> None:
        while True:
            with self._lock:
                session = self._session
            if session is not None:
                session._thread.join()
                with self._lock:
                    snap = session.snapshot()
                    self._done.append({
                        "label": session.label, "state": snap["state"],
                        "message": snap["message"]})
                    if self._cancel.is_set() or not self._queue:
                        self._active = False
                        break
                    self._spawn_locked()
        with self._lock:
            batch_dir, self._batch_dir = self._batch_dir, ""
        if batch_dir:
            # ponytail: 整批目录直接删；Chrome 残留句柄删不掉就忽略，反正下次用新目录
            shutil.rmtree(batch_dir, ignore_errors=True)

    def _snapshot_locked(self) -> dict:
        if not self._session:
            out = {"state": "idle", "message": "", "label": "", "account": None,
                   "error": "", "running": False}
        else:
            out = self._session.snapshot()
        out["batch"] = {"active": self._active, "total": self._total,
                        "remaining": len(self._queue), "done": list(self._done)}
        return out

    def status(self) -> dict:
        with self._lock:
            return self._snapshot_locked()

    def cancel(self) -> dict:
        with self._lock:
            self._cancel.set()
            self._queue.clear()
            session = self._session
        if session is not None:
            session.cancel()
        return {"state": "cancelled"}
