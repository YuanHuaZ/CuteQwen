# -*- coding: utf-8 -*-
"""从三视图正视图抠出人物，直接做成桌宠帧（保证「就是她」）。

白底抠图用「从边角泛洪」而不是全局阈值，避免把白裙子抠没。
输出 assets/orig/*.png 与 assets/orig.json（结构同 frames.json）。
"""

from __future__ import annotations

import json
import os
from collections import deque

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHEET = os.path.join(ROOT, "素材", "880bfa5c7c9776444b66ff17da9318764168597.png")
OUT_DIR = os.path.join(ROOT, "assets", "orig")
FRONT = (140, 20, 1250, 1875)      # 正视图区域
OUT_H = 480


def cutout() -> Image.Image:
    im = Image.open(SHEET).convert("RGB").crop(FRONT)
    a = np.asarray(im).astype(np.int16)
    h, w, _ = a.shape

    near_white = (a.min(axis=2) > 236).astype(np.uint8)
    # 从四边泛洪，标记“外部背景”
    out = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if near_white[y, x] and not out[y, x]:
                out[y, x] = True; q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if near_white[y, x] and not out[y, x]:
                out[y, x] = True; q.append((y, x))
    while q:
        cy, cx = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and near_white[ny, nx] and not out[ny, nx]:
                out[ny, nx] = True; q.append((ny, nx))

    alpha = np.where(out, 0, 255).astype(np.uint8)
    # 边缘一像素羽化，去掉白边
    am = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(0.8))
    rgba = Image.merge("RGBA", (*im.split(), am))
    bbox = rgba.getbbox()
    return rgba.crop(bbox)


def frames():
    fig = cutout()
    w, h = fig.size
    scale = OUT_H / h
    fig = fig.resize((int(w * scale), OUT_H), Image.LANCZOS)
    pad = 24
    canvas_w = fig.size[0] + pad * 2

    os.makedirs(OUT_DIR, exist_ok=True)
    out = {}

    def put(name, dy=0, squash=1.0, dx=0):
        c = Image.new("RGBA", (canvas_w, OUT_H + pad * 2), (0, 0, 0, 0))
        f = fig
        if squash != 1.0:
            nh = int(OUT_H * squash)
            f = fig.resize((fig.size[0], nh), Image.LANCZOS)
        c.alpha_composite(f, (pad + dx, pad + dy + (OUT_H - f.size[1])))
        c.save(os.path.join(OUT_DIR, name + ".png"))
        return {"file": name + ".png"}

    spec = {
        "idle": [dict(put("idle_0", 0)), dict(put("idle_1", -4, 0.995))],
        "walk": [dict(put("walk_0", 0)), dict(put("walk_1", -6)), dict(put("walk_2", 0)),
                 dict(put("walk_3", -2))],
        "wave": [dict(put("wave_0", -3)), dict(put("wave_1", 0))],
        "happy": [dict(put("happy_0", -8, 0.99)), dict(put("happy_1", 0))],
        "sleep": [dict(put("sleep_0", 2)), dict(put("sleep_1", 4))],
        "drag": [dict(put("drag_0", -10))],
        "land": [dict(put("land_0", 0)), dict(put("land_1", -3))],
    }
    meta = {"key": "#2E2140", "canvas": max(canvas_w, OUT_H + pad * 2), "states": {}}
    for st, lst in spec.items():
        meta["states"][st] = [{"file": d["file"], "ms": 420} for d in lst]
    with open(os.path.join(ROOT, "assets", "orig.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("orig 帧完成", canvas_w, "x", OUT_H + pad * 2)


if __name__ == "__main__":
    frames()
