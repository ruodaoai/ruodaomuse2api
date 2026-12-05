"""Muse2API Windows 桌面入口：后台启动本地服务，用 WebView2 窗口打开管理台。

双击 Muse2API.exe 即用；再次双击只会把已有窗口唤到前台。
"""
from __future__ import annotations

import ctypes
import os
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

APP_NAME = "Muse2API"
WINDOW_TITLE = "Muse2API 管理台"
MUTEX_NAME = "Muse2API.Desktop.SingleInstance"
ERROR_ALREADY_EXISTS = 183


def _log_to_file():
    """--windowed 下 stdout/stderr 为 None，重定向到 data/app.log 以便排查。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from config import CFG
    CFG.ensure_dirs()
    path = os.path.join(CFG.data_dir, "app.log")
    stream = open(path, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _bootstrap_env():
    """首次运行时从内置 .env.example 生成 .env（不覆盖已有配置）。"""
    from config import CFG
    env_path = os.path.join(CFG.base_dir, ".env")
    if os.path.isfile(env_path):
        return
    sample = os.path.join(CFG.resource_dir, ".env.example")
    if os.path.isfile(sample):
        try:
            with open(sample, encoding="utf-8") as src, \
                    open(env_path, "w", encoding="utf-8") as dst:
                dst.write(src.read())
        except OSError:
            pass


def _acquire_single_instance():
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return None
    if ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        ctypes.windll.kernel32.CloseHandle(handle)
        return None
    return handle


def _focus_existing_window() -> bool:
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, WINDOW_TITLE)
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return True


def _health(port: int) -> bool:
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/healthz", timeout=0.8) as resp:
            return resp.status == 200
    except OSError:
        return False


def _is_ours(port: int, key: str) -> bool:
    """确认端口上跑的是本项目的管理服务，而不是别的程序。"""
    import json
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/admin/status",
        headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=1.2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return "stats" in data and "accounts" in data
    except (OSError, ValueError):
        return False


def _port_free(port: int) -> bool:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _start_server(port: int):
    """在后台线程跑 uvicorn，返回 (server, thread)。"""
    import uvicorn
    from app import app

    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="info", access_log=False))
    thread = threading.Thread(target=server.run, name="uvicorn", daemon=True)
    thread.start()
    return server, thread


def _open_window(url: str, on_close):
    import webview
    from config import CFG
    storage = os.path.join(CFG.data_dir, "webview")
    os.makedirs(storage, exist_ok=True)
    webview.create_window(WINDOW_TITLE, url, width=1280, height=840,
                          min_size=(960, 640))
    webview.start(private_mode=False, storage_path=storage)
    on_close()


def _fallback_window(url: str, on_close):
    """WebView2 不可用时的兜底：简单窗口 + 系统浏览器。"""
    import tkinter as tk

    root = tk.Tk()
    root.title(WINDOW_TITLE)
    root.geometry("460x180")
    tk.Label(root, text="无法启动内置浏览器（缺少 WebView2 运行时。\n"
                        "已用系统浏览器打开管理台。",
             justify="left").pack(padx=20, pady=16)
    tk.Button(root, text="打开管理台",
              command=lambda: webbrowser.open(url)).pack(pady=4)
    tk.Button(root, text="退出", command=root.destroy).pack(pady=4)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
    on_close()


def main() -> None:
    mutex = _acquire_single_instance()
    if mutex is None:
        if not _focus_existing_window():
            webbrowser.open("http://127.0.0.1:18610/admin")
        return

    _log_to_file()
    _bootstrap_env()
    from config import CFG

    port = CFG.port
    if not _port_free(port):
        if _is_ours(port, CFG.api_key):
            print(f"检测到已有服务在 {port} 端口运行，直接打开管理台。")
            url = f"http://127.0.0.1:{port}/admin?key={urllib.parse.quote(CFG.api_key)}"
            try:
                _open_window(url, lambda: None)
            except Exception:  # noqa: BLE001
                _fallback_window(url, lambda: None)
            return
        for candidate in range(port + 1, port + 21):
            if _port_free(candidate):
                port = candidate
                break
        else:
            ctypes.windll.user32.MessageBoxW(
                None, f"端口 {CFG.port}~{CFG.port + 20} 都被占用，请修改 .env 的 MUSE2API_PORT。",
                APP_NAME, 0x10)
            return

    if not CFG.public_base:
        CFG.public_base = f"http://127.0.0.1:{port}"

    server, thread = _start_server(port)
    for _ in range(120):
        if _health(port):
            break
        if not thread.is_alive():
            break
        time.sleep(0.25)

    url = f"http://127.0.0.1:{port}/admin?key={urllib.parse.quote(CFG.api_key)}"
    print(f"管理台: {url}")

    def shutdown():
        server.should_exit = True
        thread.join(timeout=10)

    try:
        _open_window(url, shutdown)
    except Exception as exc:  # noqa: BLE001
        print(f"内置窗口启动失败，改用系统浏览器：{exc}")
        _fallback_window(url, shutdown)


if __name__ == "__main__":
    main()

