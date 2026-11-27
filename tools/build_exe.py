# -*- coding: utf-8 -*-
"""使用 PyInstaller 将 CuteQwen 打包为单文件 Windows .exe。

用法：
    python tools/build_exe.py
输出：
    dist/CuteQwen.exe
"""

from __future__ import annotations

import os
import subprocess
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONT_PNG = os.path.join(ROOT, "assets", "pseudo3d", "front.png")
ICO_PATH = os.path.join(ROOT, "assets", "CuteQwen.ico")
ASSET_DIR = os.path.join(ROOT, "assets", "pseudo3d")
ENTRY = os.path.join(ROOT, "run_pet.py")


def make_icon():
    im = Image.open(FRONT_PNG).convert("RGBA")
    im.save(ICO_PATH, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("Icon ->", ICO_PATH)


def main():
    make_icon()
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--noconsole",
        "--name", "CuteQwen",
        "--icon", ICO_PATH,
        "--add-data", f"{ASSET_DIR};assets/pseudo3d",
        "--hidden-import", "PIL._tkinter_finder",
        "--distpath", ROOT,
        ENTRY,
    ]
    print("Running:", " ".join(cmd))
    subprocess.check_call(cmd, cwd=ROOT)
    exe_path = os.path.join(ROOT, "CuteQwen.exe")
    if os.path.exists(exe_path):
        mb = os.path.getsize(exe_path) / (1024 * 1024)
        print(f"Build OK -> {exe_path} ({mb:.1f} MB)")


if __name__ == "__main__":
    main()
