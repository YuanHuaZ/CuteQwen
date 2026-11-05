# -*- coding: utf-8 -*-
"""把抠出来的立绘「形变」成 Q 版比例（不重画，保真）。

做法：构造逆映射 —— 目标图像每个像素反查源图像坐标，
  * 竖直方向按分段平滑缩放：头部拉大、躯干压短、裙摆略收
  * 水平方向按高度给不同倍率：头部加宽、身体接近原宽
  * 用双线性插值取值，避免锯齿

输出 assets/chibi/base.png（RGBA），供 qwenpet/live.py 做实时网格形变。
"""

from __future__ import annotations

import os

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "orig", "idle_0.png")
OUT_DIR = os.path.join(ROOT, "assets", "chibi")
OUT = os.path.join(OUT_DIR, "base.png")

OUT_H = 460

# 竖直分段的缩放（相对源图高度比例 -> 目标倍率）
#   head: 0 .. 0.235   拉大
#   body: 0.235 .. 0.62 略压
#   skirt:0.62 .. 1.0   压短
SEGMENTS = [
    (0.000, 2.10),   # 头：大幅放大
    (0.235, 0.78),   # 胸腰：压
    (0.620, 0.55),   # 裙摆：再压
    (1.000, 0.55),
]


def smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def build_axis_map(n_src: int, n_dst: int):
    """返回 target 行 -> source 行的映射（逆映射，含边界钳制）。"""
    src = np.linspace(0, 1, n_src)
    # 每段的累计高度
    ys = [s[0] for s in SEGMENTS] + [1.0]
    scales = [s[1] for s in SEGMENTS]
    # 源图上每段的实际高度比例 * 缩放 = 目标高度比例
    heights = [(ys[i + 1] - ys[i]) * scales[i] for i in range(len(scales))]
    cum = np.cumsum(heights)
    total = cum[-1]
    # 目标坐标（0..1）-> 源坐标（0..1）
    t = np.linspace(0, 1, n_dst) * total
    out = np.zeros(n_dst)
    for i in range(len(scales)):
        lo = cum[i - 1] if i else 0.0
        hi = cum[i]
        m = (t >= lo) & (t <= hi)
        seg_t = (t[m] - lo) / max(hi - lo, 1e-9)
        out[m] = ys[i] + seg_t * (ys[i + 1] - ys[i])
    out = np.clip(out, 0.0, 1.0)
    # 平滑过渡（在段边界轻微模糊，避免折痕）
    k = max(1, n_dst // 120)
    ker = np.ones(k) / k
    out = np.convolve(out, ker, mode="same")
    return out


def main():
    im = Image.open(SRC).convert("RGBA")
    src_w, src_h = im.size
    # 横向基准宽 = 源图宽
    dst_w = int(src_w * 1.28)          # 头部会变宽，画布留点余量
    dst_h = OUT_H

    ys = build_axis_map(src_h, dst_h)
    xs_n = np.linspace(0, 1, dst_w)

    # 每个目标高度的横向倍率（头部宽、身体略窄）
    def hscale(sy):
        if sy < 0.235:
            return 1.95
        if sy < 0.62:
            return 0.88
        return 0.80

    arr = np.asarray(im).astype(np.float32)
    out = np.zeros((dst_h, dst_w, 4), dtype=np.float32)

    # 预计算每个目标行的源行与横向映射
    for j in range(dst_h):
        sy01 = ys[j]
        sy_px = sy01 * (src_h - 1)
        j0 = int(np.floor(sy_px))
        j1 = min(j0 + 1, src_h - 1)
        wy = sy_px - j0

        s = hscale(sy01)
        # 目标 x -> 源 x（以中心为基准缩放）
        sx_px = 0.5 * (src_w - 1) + (xs_n - 0.5) * (src_w - 1) / s
        sx_px = np.clip(sx_px, 0, src_w - 1)
        i0 = sx_px.astype(np.int32)
        i1 = np.minimum(i0 + 1, src_w - 1)
        wx = (sx_px - i0)[:, None]

        a = arr[j0, i0] * (1 - wx) + arr[j0, i1] * wx
        b = arr[j1, i0] * (1 - wx) + arr[j1, i1] * wx
        out[j] = a * (1 - wy) + b * wy

    # 二次压缩：整体高度贴合 OUT_H（保持底部对齐）
    res = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")
    bbox = res.getbbox()
    res = res.crop(bbox)
    os.makedirs(OUT_DIR, exist_ok=True)
    res.save(OUT)
    print("chibi base", res.size, "->", OUT)


if __name__ == "__main__":
    main()
