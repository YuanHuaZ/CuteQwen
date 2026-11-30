# -*- coding: utf-8 -*-
"""自检：启动伪 3D 桌宠跑一遍所有状态（待机、转圈、散步、摸摸头、睡觉、气泡），确认无异常。

    python -m qwenpet.selftest
"""

from __future__ import annotations

import os
import time

from PIL import ImageGrab

from .app import Pet, enable_dpi_awareness

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "_selftest.png")


def pump(pet: Pet, seconds: float):
    end = time.time() + seconds
    while time.time() < end:
        pet.root.update_idletasks()
        pet.root.update()
        time.sleep(0.02)


def main() -> int:
    enable_dpi_awareness()
    pet = Pet()
    pet.pos_x = 180.0
    pet.pos_y = 180.0
    pump(pet, 0.4)
    print("init ok, size:", pet.size_px)

    pet.do_spin()
    pump(pet, 0.9)
    print("ok: spin yaw=%.1f" % pet.yaw)

    pet.go_walk()
    pump(pet, 0.6)
    print("ok: walk yaw=%.1f pos_x=%.1f" % (pet.yaw, pet.pos_x))

    pet.pet_head()
    pump(pet, 0.4)
    print("ok: happy blush=%.2f particles=%d" % (pet.blush, len(pet.particles.items)))

    pet.do_dance()
    pump(pet, 0.4)
    print("ok: dance")

    pet.feed_snack()
    pump(pet, 0.4)
    print("ok: feed affection=%d" % pet.affection)

    pet.show_sys_status()
    pump(pet, 0.3)
    print("ok: sys_status")

    pet.start_focus_timer(15)
    pump(pet, 0.3)
    pet.toggle_focus_timer()
    print("ok: focus_timer")

    pet.go_sleep()
    pump(pet, 0.4)
    print("ok: sleep")

    pet.wake()
    pet.say("真·3D 桌宠自检通过～")
    # 测试弹出自定义右键菜单
    class _E:
        x_root = int(pet.pos_x + pet.size_px * 0.72)
        y_root = int(pet.pos_y + pet.size_px * 0.25)
    pet.on_menu(_E())
    pump(pet, 0.5)

    w = pet.size_px
    x, y = int(pet.pos_x), int(pet.pos_y)
    try:
        img = ImageGrab.grab(bbox=(max(0, x - 40), max(0, y - 90), x + w + 220, y + w + 80))
        img.save(OUT)
        print("screenshot ->", OUT)
    except Exception as e:
        print("screenshot skipped:", e)

    pet.save_cfg()
    pet.menu.close()
    pet.bubble.close()
    pet.surface.close()
    pet.root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
