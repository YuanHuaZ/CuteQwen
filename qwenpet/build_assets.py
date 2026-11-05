# -*- coding: utf-8 -*-
"""烘焙所有动画帧到 assets/frames/，并生成索引与预览拼图。

用法：
    python -m qwenpet.build_assets          # 生成帧
    python -m qwenpet.build_assets --sheet  # 额外输出 spritesheet.png / preview.png
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from PIL import Image

from . import rig
from .palette import KEY_HEX

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES = os.path.join(ROOT, "assets", "frames")
OUT_SIZE = 480          # 保存尺寸（显示时再缩到 160~260）


# --------------------------------------------------------------------------- #
# 帧定义：每个状态 -> [(参数, 持续毫秒)]
# --------------------------------------------------------------------------- #
def build_plan():
    plan = {}

    # 待机：视线三向 × 呼吸两相 × 睁眼四度（含闭眼，做眨眼用）
    idle = []
    for d in (-1, 0, 1):
        for b in (0.0, 1.0):
            for e in (1.0, 0.55, 0.2, 0.0):
                idle.append((f"idle_d{d}_b{int(b)}_e{int(e * 100):03d}",
                             dict(eye_dir=float(d), breath=b, eye_open=e), 110))
    plan["idle"] = idle

    # 走路：腿部相位 + 手臂微摆 + 身体起伏
    walk = []
    for i, ph in enumerate((-1.0, -0.6, -0.2, 0.2, 0.6, 1.0)):
        walk.append((f"walk_{i}",
                     dict(leg_phase=ph, breath=abs(ph) * 0.8,
                          arm_l=14.0 + ph * 4, arm_r=14.0 - ph * 4,
                          hem_dy=abs(ph) * 1.2), 90))
    plan["walk"] = walk

    # 挥扇（打招呼）
    wave = []
    for i, a in enumerate((-40.0, -20.0, -2.0, -20.0, -40.0, -20.0)):
        wave.append((f"wave_{i}",
                     dict(fan_angle=a, arm_l=22.0, head_tilt=-4.0 + i * 1.6,
                          mouth="open" if i % 2 else "smile", breath=0.4), 130))
    plan["wave"] = wave

    # 被摸 / 开心
    happy = []
    for i, sq in enumerate((0.0, 0.28, 0.5, 0.28)):
        extras = [dict(kind="heart", x=118 - i * 8, y=96 - i * 14, s=11 + i * 2),
                  dict(kind="heart", x=204 + i * 6, y=88 - i * 12, s=9 + i * 2)]
        happy.append((f"happy_{i}",
                      dict(squash=sq, mouth="open", breath=0.0,
                           eye_dir=float(i % 2), extras=extras), 150))
    plan["happy"] = happy

    # 睡觉
    sleep = []
    for i, b in enumerate((0.0, 0.6, 1.0, 0.6)):
        extras = [dict(kind="zzz", x=210, y=110 - i * 6, s=9)]
        sleep.append((f"sleep_{i}",
                      dict(eye_open=0.0, mouth="sleep", breath=b,
                           head_tilt=4.0, extras=extras), 420))
    plan["sleep"] = sleep

    # 被拎起来（拉长 + 手张开示意）
    drag = [
        ("drag_0", dict(squash=-0.35, eye_open=0.85, mouth="open", arm_l=34, arm_r=34), 200),
        ("drag_1", dict(squash=-0.18, eye_open=0.85, mouth="open", arm_l=30, arm_r=30), 200),
    ]
    plan["drag"] = drag

    # 落地 / 弹一下
    plan["land"] = [
        ("land_0", dict(squash=0.55, eye_open=0.0, breath=0.0), 90),
        ("land_1", dict(squash=0.2, eye_open=0.5, breath=0.0), 90),
        ("land_2", dict(squash=0.0, eye_open=1.0, breath=0.0), 90),
    ]
    return plan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", action="store_true", help="额外输出 spritesheet / preview")
    args = ap.parse_args()

    os.makedirs(FRAMES, exist_ok=True)
    plan = build_plan()
    index = {}
    t0 = time.time()
    total = 0

    for state, frames in plan.items():
        index[state] = []
        for name, params, ms in frames:
            img = rig.render(params)
            img = img.resize((OUT_SIZE, OUT_SIZE), Image.LANCZOS)
            path = os.path.join(FRAMES, name + ".png")
            img.save(path, optimize=True)
            index[state].append({"file": name + ".png", "ms": ms})
            total += 1
        print(f"  {state:6s} {len(frames):3d} 帧")

    meta = {"key": KEY_HEX, "canvas": OUT_SIZE, "states": index}
    with open(os.path.join(ROOT, "assets", "frames.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    print(f"共 {total} 帧，用时 {time.time() - t0:.1f}s -> {FRAMES}")

    if args.sheet:
        make_sheet(index)


def make_sheet(index):
    # 每个状态各取前几帧拼一张
    picks = []
    for st, limit in (("idle", 6), ("walk", 6), ("wave", 6), ("happy", 4), ("sleep", 4), ("drag", 2)):
        picks += [f["file"] for f in index[st][:limit]]
    cols = 7
    cell = 200
    rows = (len(picks) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * cell), (232, 236, 246))
    for i, fn in enumerate(picks):
        im = Image.open(os.path.join(FRAMES, fn)).convert("RGBA").resize((cell, cell), Image.LANCZOS)
        sheet.paste(im, ((i % cols) * cell, (i // cols) * cell), im)
    sheet.save(os.path.join(ROOT, "assets", "spritesheet.png"))
    print("spritesheet -> assets/spritesheet.png")


if __name__ == "__main__":
    sys.exit(main())
