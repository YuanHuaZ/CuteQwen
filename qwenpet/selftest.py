# -*- coding: utf-8 -*-
"""自检：真的把窗口开起来跑几秒，并截一张图，用来确认透明色键、气泡和尺寸都正常。

    python -m qwenpet.selftest
输出 assets/_selftest.png（若系统允许截屏）。
"""

from __future__ import annotations

import os
import time

from PIL import ImageGrab

from .app import Pet, enable_dpi_awareness

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "_selftest.png")


def pump(pet, seconds):
    end = time.time() + seconds
    while time.time() < end:
        pet.root.update_idletasks()
        pet.root.update()
        time.sleep(0.02)


def main():
    enable_dpi_awareness()
    pet = Pet()
    pet.root.geometry(f"{pet.size_px}x{pet.size_px}+120+120")
    pump(pet, 0.6)
    print("frame:", pet.label.cget("image")[:40] if pet.label.cget("image") else "(none)")

    # 依次切几个状态，确认不炸
    for st, wait in (("walk", 0.5), ("happy", 0.5), ("wave", 0.4), ("sleep", 0.4), ("land", 0.3)):
        pet.set_state(st)
        pump(pet, wait)
        print("ok:", st)

    pet.set_state("idle")
    pet.say("自检通过，我在右下角待机～")
    pump(pet, 0.8)

    w = pet.size_px
    x, y = pet.root.winfo_x(), pet.root.winfo_y()
    try:
        img = ImageGrab.grab(bbox=(x - 60, y - 110, x + w + 60, y + w + 20))
        img.save(OUT)
        print("screenshot ->", OUT)
    except Exception as e:  # 沙箱里可能拿不到屏幕
        print("screenshot failed:", e)

    pet.save_cfg()
    pet.root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
