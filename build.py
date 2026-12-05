"""打包 Windows 桌面版 Muse2API.exe。

用法：.venv\\Scripts\\python.exe build.py
产物：dist\\Muse2API\\Muse2API.exe（整个 Muse2API 目录可打包分发）
"""
from __future__ import annotations

import os
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(ROOT, "app.ico")


def make_icon(path: str = ICON, size: int = 64) -> None:
    """生成一个橙底白色播放键的 ICO（纯标准库，无需 Pillow）。"""
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            dx = max(0, 14 - x, x - (size - 1 - 14))
            dy = max(0, 14 - y, y - (size - 1 - 14))
            inside = dx * dx + dy * dy <= 14 * 14
            triangle = 24 <= x <= 47 and abs(y - 32) <= (x - 24) * 0.7
            if not inside:
                row.append((0, 0, 0, 0))
            elif triangle:
                row.append((255, 255, 255, 255))
            else:
                row.append((244, 81, 30, 255))
        rows.append(row)

    xor = bytearray()
    for y in range(size - 1, -1, -1):
        for r, g, b, a in rows[y]:
            xor += bytes((b, g, r, a))
    and_mask = b"\x00" * (((size + 31) // 32) * 4 * size)
    bmp = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0,
                      len(xor) + len(and_mask), 0, 0, 0, 0)
    data = bmp + bytes(xor) + and_mask
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(data), 22)
    with open(path, "wb") as f:
        f.write(header + entry + data)


def main() -> None:
    os.chdir(ROOT)
    make_icon()
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onedir", "--windowed",
        "--name", "Muse2API",
        "--icon", ICON,
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "webview",
        "--hidden-import", "webview.platforms.edgechromium",
        "--hidden-import", "uvicorn.loops.auto",
        "--hidden-import", "uvicorn.protocols.http.auto",
        "--hidden-import", "uvicorn.protocols.websockets.auto",
        "--hidden-import", "uvicorn.lifespan.on",
        "--add-data", "admin.html;.",
        "--add-data", "version.json;.",
        "--add-data", ".env.example;.",
        "--add-data", "extension;extension",
        "--add-data", "tools;tools",
        "desktop.py",
    ]
    subprocess.check_call(args)


if __name__ == "__main__":
    main()
