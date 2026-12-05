"""Windows 一键启动入口：按 .env 配置启动服务，并自动打开管理页。"""
from __future__ import annotations

import os
import socket
import sys
import threading
import webbrowser

import uvicorn

from config import CFG


def _port_busy(host: str, port: int) -> bool:
    target = "127.0.0.1" if host in ("", "0.0.0.0", "::") else host
    try:
        with socket.create_connection((target, port), timeout=0.5):
            return True
    except OSError:
        return False


def main() -> None:
    if _port_busy(CFG.host, CFG.port):
        print(f"[提示] 端口 {CFG.port} 已被占用：服务可能已在运行，"
              f"直接访问 http://127.0.0.1:{CFG.port}/admin")
        print("       如果是其它程序占用，请修改 .env 中的 MUSE2API_PORT 后重试。")
        sys.exit(1)
    url = f"http://127.0.0.1:{CFG.port}/admin"
    print(f"管理页: {url}")
    print(f"API 地址: http://127.0.0.1:{CFG.port}/v1")
    if not CFG.api_key:
        print("首次启动会自动生成 API Key，请留意下方日志。")
    if os.environ.get("MUSE2API_NO_BROWSER", "").strip() != "1":
        threading.Timer(2.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("app:app", host=CFG.host, port=CFG.port, log_level="info")


if __name__ == "__main__":
    main()
