# -*- coding: utf-8 -*-
"""把三视图正视图的「头发 + 帽子」描成对齐掩膜，并量出脸的包围盒。

思路：头发是冷色（B > R）、皮肤是暖色（R > B），用这个差异比色相窗口稳得多。
不去分割脸的像素（会被刘海、阴影切碎），只量它的包围盒——脸由 rig.py 程序化绘制。

输出：
  assets/head_masks.png   R=头发  B=帽子（都保留灰度，抗锯齿）
  assets/head_trace.json  掩膜尺寸、宽高比、脸包围盒（归一化）
  assets/_trace_debug.png 调试图
"""

from __future__ import annotations

import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHEET = os.path.join(ROOT, "素材", "880bfa5c7c9776444b66ff17da9318764168597.png")
OUT_MASK = os.path.join(ROOT, "assets", "head_masks.png")
OUT_JSON = os.path.join(ROOT, "assets", "head_trace.json")
DEBUG = os.path.join(ROOT, "assets", "_trace_debug.png")

CROP = (470, 5, 1000, 780)
MASK_W = 320


def largest(mask, min_area=500):
    h, w = mask.shape
    seen = np.zeros((h, w), dtype=bool)
    best, best_area = None, 0
    for y in range(h):
        row = mask[y]
        for x in range(w):
            if not row[x] or seen[y, x]:
                continue
            stack = [(y, x)]
            seen[y, x] = True
            comp = []
            while stack:
                cy, cx = stack.pop()
                comp.append((cy, cx))
                if cy > 0 and mask[cy - 1, cx] and not seen[cy - 1, cx]:
                    seen[cy - 1, cx] = True; stack.append((cy - 1, cx))
                if cy < h - 1 and mask[cy + 1, cx] and not seen[cy + 1, cx]:
                    seen[cy + 1, cx] = True; stack.append((cy + 1, cx))
                if cx > 0 and mask[cy, cx - 1] and not seen[cy, cx - 1]:
                    seen[cy, cx - 1] = True; stack.append((cy, cx - 1))
                if cx < w - 1 and mask[cy, cx + 1] and not seen[cy, cx + 1]:
                    seen[cy, cx + 1] = True; stack.append((cy, cx + 1))
            if len(comp) > best_area:
                best_area, best = len(comp), comp
    if best is None or best_area < min_area:
        return None
    out = np.zeros((h, w), dtype=bool)
    out[np.array([p[0] for p in best]), np.array([p[1] for p in best])] = True
    return out


def main():
    im = Image.open(SHEET).convert("RGB").crop(CROP)
    a = np.asarray(im).astype(np.int16)
    hsv = np.asarray(im.convert("HSV")).astype(np.float32)
    S, V = hsv[:, :, 1] / 255.0, hsv[:, :, 2] / 255.0
    R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    h, w = S.shape

    bg = (a.min(axis=2) > 236) & (S < 0.10)
    fg = ~bg

    hair = fg & (B - R > 6) & (V > 0.38) & (S > 0.12)
    hair = largest(hair, 20000)
    if hair is not None:
        # 原图的线稿是深色，不属于“头发色”，会在掩膜里变成一堆洞；先闭运算填掉
        him = Image.fromarray((hair.astype(np.uint8) * 255))
        him = him.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(7))
        hair = np.asarray(him) > 128

    hat = fg & (B - R > 2) & (V < 0.52) & (S > 0.10)
    hat[: int(h * 0.06), :] = False
    hat[int(h * 0.45):, :] = False
    hat = largest(hat, 1200)
    if hat is not None and hair is not None:
        hair = hair & ~hat

    if hair is None:
        print("头发掩膜提取失败")
        return 1

    # 脸：暖色像素的包围盒（只要 bbox，不分割像素）
    warm = fg & (R - B > 12) & (V > 0.58) & (S < 0.5)
    warm[int(h * 0.60):, :] = False
    warm[:, : int(w * 0.12)] = False
    warm[:, int(w * 0.92):] = False
    ys, xs = np.where(warm)
    if len(ys) < 500:
        print("脸部包围盒提取失败")
        return 1
    fy0, fy1, fx0, fx1 = ys.min(), ys.max(), xs.min(), xs.max()

    union = hair | (hat if hat is not None else np.zeros_like(hair))
    ys, xs = np.where(union)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    mh = int(round(MASK_W * bh / bw))

    def cut(m):
        if m is None:
            return np.zeros((mh, MASK_W), dtype=np.uint8)
        sub = (m[y0:y1 + 1, x0:x1 + 1].astype(np.uint8) * 255)
        return np.asarray(Image.fromarray(sub).resize((MASK_W, mh), Image.LANCZOS))

    rgb = np.dstack([cut(hair), np.zeros((mh, MASK_W), dtype=np.uint8), cut(hat)])
    Image.fromarray(rgb).save(OUT_MASK)

    def hole_bbox(alpha_bool):
        hh, ww = alpha_bool.shape
        free = ~alpha_bool
        seen = np.zeros_like(free, dtype=bool)
        stack = []
        for x in range(ww):
            for y in (0, hh - 1):
                if free[y, x] and not seen[y, x]:
                    seen[y, x] = True; stack.append((y, x))
        for y in range(hh):
            for x in (0, ww - 1):
                if free[y, x] and not seen[y, x]:
                    seen[y, x] = True; stack.append((y, x))
        while stack:
            cy, cx = stack.pop()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < hh and 0 <= nx < ww and free[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True; stack.append((ny, nx))
        holes = free & ~seen
        if holes.sum() < 200:
            return None
        ys2, xs2 = np.where(holes)
        return xs2.min(), ys2.min(), xs2.max(), ys2.max()

    auto = hole_bbox((rgb[:, :, 0] > 110) | (rgb[:, :, 2] > 110))
    if auto:
        hx0, hy0, hx1, hy1 = auto
        print("自动脸洞", hx0, hy0, hx1, hy1)

    # 兜底：逐行取夹在左右发束之间的透明段
    alpha = (rgb[:, :, 0] > 120) | (rgb[:, :, 2] > 120)
    hx0, hx1, hy0, hy1 = MASK_W, 0, mh, 0
    for y in range(int(mh * 0.62)):
        xs = np.where(alpha[y])[0]
        if len(xs) < 30:
            continue
        seg = alpha[y, xs.min():xs.max() + 1]
        if seg.mean() > 0.62 or seg.mean() < 0.10:
            continue
        idx = np.where(~seg)[0]
        if len(idx) < 40:
            continue
        a0, a1 = idx.min() + xs.min(), idx.max() + xs.min()
        if a1 - a0 < MASK_W * 0.2:
            continue
        hx0, hx1 = min(hx0, a0), max(hx1, a1)
        hy0, hy1 = min(hy0, y), max(hy1, y)
    hole = dict(x0=round(hx0 / MASK_W, 4), x1=round(hx1 / MASK_W, 4),
                y0=round(hy0 / mh, 4), y1=round(hy1 / mh, 4))

    meta = dict(
        mask_w=MASK_W, mask_h=mh, aspect=round(bh / bw, 4), hole=hole,
        face=dict(x0=round((fx0 - x0) / bw, 4), y0=round((fy0 - y0) / bh, 4),
                  x1=round((fx1 - x0) / bw, 4), y1=round((fy1 - y0) / bh, 4)),
    )
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    dbg = Image.new("RGB", (MASK_W, mh), (248, 248, 251))
    dbg.paste(Image.new("RGB", (MASK_W, mh), (139, 130, 214)), (0, 0),
              Image.fromarray(rgb[:, :, 0]))
    dbg.paste(Image.new("RGB", (MASK_W, mh), (251, 223, 205)), (0, 0),
              Image.fromarray(rgb[:, :, 1]))
    dbg.paste(Image.new("RGB", (MASK_W, mh), (51, 45, 100)), (0, 0),
              Image.fromarray(rgb[:, :, 2]))
    d = ImageDraw.Draw(dbg)
    fb = meta["face"]
    d.rectangle([fb["x0"] * MASK_W, fb["y0"] * mh, fb["x1"] * MASK_W, fb["y1"] * mh],
                outline=(220, 60, 90), width=2)
    dbg.resize((MASK_W * 2, mh * 2), Image.LANCZOS).save(DEBUG)

    print("mask", MASK_W, "x", mh, "aspect", meta["aspect"])
    print("face bbox", meta["face"])
    print("->", OUT_MASK, OUT_JSON, DEBUG)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
