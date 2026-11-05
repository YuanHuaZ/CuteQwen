# -*- coding: utf-8 -*-
"""把 Q 版三视图里的正视图抠成桌宠精灵，并生成分层掩膜。

输出（assets/chibi2/）：
  sprite.png  抠好的 RGBA 立绘
  masks.png   RGB 三通道权重：R=头发 G=皮肤 B=布料/其余
  meta.json   尺寸与关键位置（眼睛、腰部、脚底）

抠图用「从四边泛洪」，避免把白裙子当背景抠掉。
"""

from __future__ import annotations

import json
import os
from collections import deque

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHEET = os.path.join(ROOT, "素材", "紫罗兰梦境少女三视图.png")
OUT_DIR = os.path.join(ROOT, "assets", "chibi2")
OUT_H = 520


def split_views(im: Image.Image):
    """按列占用把三视图切开，返回正视图区域。"""
    a = np.asarray(im.convert("RGB")).astype(int)
    fg = a.min(axis=2) < 240
    col = fg.sum(axis=0)
    thr = max(2, col.max() * 0.01)
    on = col > thr
    runs, start = [], None
    for x, v in enumerate(on):
        if v and start is None:
            start = x
        elif not v and start is not None:
            if x - start > im.width * 0.05:
                runs.append((start, x))
            start = None
    if start is not None:
        runs.append((start, im.width))
    if not runs:
        return (0, im.width)
    return runs[0]


def cutout(im: Image.Image) -> Image.Image:
    a = np.asarray(im.convert("RGB")).astype(int)
    h, w, _ = a.shape
    near = a.min(axis=2) > 236
    out = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if near[y, x] and not out[y, x]:
                out[y, x] = True; q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if near[y, x] and not out[y, x]:
                out[y, x] = True; q.append((y, x))
    while q:
        cy, cx = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and near[ny, nx] and not out[ny, nx]:
                out[ny, nx] = True; q.append((ny, nx))
    alpha = np.where(out, 0, 255).astype(np.uint8)
    am = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(0.7))
    rgba = Image.merge("RGBA", (*im.convert("RGB").split(), am))
    return rgba.crop(rgba.getbbox())


def main():
    sheet = Image.open(SHEET).convert("RGB")
    x0, x1 = split_views(sheet)
    front = sheet.crop((max(0, x0 - 10), 0, min(sheet.width, x1 + 10), sheet.height))
    sprite = cutout(front)

    # 统一到目标高度
    scale = OUT_H / sprite.height
    sprite = sprite.resize((int(sprite.width * scale), OUT_H), Image.LANCZOS)

    os.makedirs(OUT_DIR, exist_ok=True)
    sprite.save(os.path.join(OUT_DIR, "sprite.png"))

    # ---- 掩膜（在缩放后的图上算）----
    a = np.asarray(sprite).astype(np.int16)
    rgb = np.asarray(sprite.convert("RGB")).astype(np.float32) / 255.0
    mx = rgb.max(axis=2); mn = rgb.min(axis=2)
    V = mx
    S = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    R, G, B = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    alpha = a[:, :, 3] > 60

    # 蓝紫发：B 明显大、有一定饱和、不是极暗（外袍更暗更蓝）
    hair = alpha & (B - R > 0.06) & (S > 0.12) & (V > 0.45)
    # 皮肤：暖色
    skin = alpha & (R - B > 0.06) & (V > 0.6)
    cloth = alpha & ~hair & ~skin

    def to_u8(m):
        return (m.astype(np.uint8) * 255)

    masks = np.dstack([to_u8(hair), to_u8(skin), to_u8(cloth)])
    Image.fromarray(masks).save(os.path.join(OUT_DIR, "masks.png"))

    meta = dict(w=sprite.width, h=sprite.height,
                hair=float(hair.mean()), skin=float(skin.mean()), cloth=float(cloth.mean()))
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    print("sprite", sprite.size, "hair %.2f skin %.2f cloth %.2f"
          % (meta["hair"], meta["skin"], meta["cloth"]))


if __name__ == "__main__":
    main()
