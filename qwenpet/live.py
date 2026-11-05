# -*- coding: utf-8 -*-
"""Live2D 风格的实时网格形变运行时（纯 numpy 实现，无外部依赖）。

原理和 Live2D 一致：不做逐帧动画，而是每帧按参数计算一个「位移场」，
用双线性重采样把原图「推」到新形状：

    呼吸   -> 躯干轻微上下 + 横向收放
    摆头   -> 位移沿高度加权（脚不动，头动得最多）
    歪头   -> 头部区域的剪切
    拖拽   -> 整体拉长压扁
    眨眼   -> 眼睛附近的局部纵向压缩

位移场是解析式，天然平滑，不会有网格接缝。
"""

from __future__ import annotations

import math
import os

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, "assets", "chibi", "base.png")


def _smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


class LiveRig:
    """一张原画 + 参数化形变。"""

    def __init__(self, height_px: int, path: str | None = None):
        img = Image.open(path or BASE).convert("RGBA")
        self.src_h, self.src_w = img.height, img.width
        scale = height_px / self.src_h
        self.h = max(8, int(self.src_h * scale))
        self.w = max(8, int(self.src_w * scale))
        img = img.resize((self.w, self.h), Image.LANCZOS)
        self.base_img = img
        self.base = np.asarray(img).astype(np.float32)
        # 变形用网格（PIL 的 MESH 变换在 C 里做，比 numpy 逐像素快一个数量级）
        self.cols, self.rows = 16, 22
        yy, xx = np.mgrid[0:self.h, 0:self.w].astype(np.float32)
        self.Y = yy / max(1, self.h - 1)      # 0 顶部 -> 1 底部
        self.X = xx / max(1, self.w - 1)
        # 眼睛位置（按立绘比例估：脸在上部，双眼对称）
        self.eye_y = 0.30
        self.eye_dx = 0.085
        self.eye_rx = 0.075
        self.eye_ry = 0.045

    # ------------------------------------------------------------------ #
    def field(self, breath=0.0, sway=0.0, tilt=0.0, look=0.0,
              stretch=0.0, blink=0.0, bob=0.0):
        """返回 (dx, dy) 位移场（像素）。"""
        Y, X = self.Y, self.X
        dx = np.zeros_like(Y)
        dy = np.zeros_like(Y)

        # 呼吸：躯干中段轻微膨大
        torso = _smoothstep((Y - 0.18) / 0.5) * (1 - _smoothstep((Y - 0.62) / 0.38))
        dy += breath * 2.2 * torso
        dx += (X - 0.5) * breath * 3.0 * torso

        # 摆头：越靠上位移越大（脚基本不动）
        w_head = (1.0 - Y) ** 1.6
        dx += sway * self.w * 0.030 * w_head
        dy += bob * self.h * 0.006 * w_head

        # 歪头：头部区域的剪切（以脖子为支点）
        shear = (0.35 - Y) * tilt
        dx += shear * self.w * 0.22

        # 视线：只在头部，幅度更小
        dx += look * self.w * 0.020 * _smoothstep((0.42 - Y) / 0.42)

        # 拖拽：整体拉长/压扁
        dy += (Y - 1.0) * stretch * self.h * 0.10
        dx += (X - 0.5) * (-stretch) * self.w * 0.05

        # 眨眼：两只眼睛附近纵向压缩（按椭圆权重）
        if blink > 0.01:
            for sx in (-1, 1):
                cx = 0.5 + sx * self.eye_dx
                d = (((X - cx) / self.eye_rx) ** 2 + ((Y - self.eye_y) / self.eye_ry) ** 2)
                wgt = np.exp(-d * 1.6) * blink
                dy -= (Y - self.eye_y) * self.h * 0.55 * wgt
                # 上眼皮往下压
                dy += np.clip((Y - self.eye_y), 0, 1) * self.h * 0.28 * wgt
        return dx, dy

    # ------------------------------------------------------------------ #
    def _corner_field(self, **kw):
        """只在网格角点上算位移场。"""
        Y, X = self.Y, self.X
        h, w = self.h, self.w
        xs = np.linspace(0, w - 1, self.cols + 1)
        ys = np.linspace(0, h - 1, self.rows + 1)
        gx, gy = np.meshgrid(xs, ys)
        Xg, Yg = gx / max(1, w - 1), gy / max(1, h - 1)
        # 复用 field 的解析式，但只在角点上求值
        saved = (self.X, self.Y)
        self.X, self.Y = Xg, Yg
        try:
            dxs, dys = self.field(**kw)
        finally:
            self.X, self.Y = saved
        return gx, gy, dxs, dys

    def render(self, **kw) -> Image.Image:
        gx, gy, dxs, dys = self._corner_field(**kw)
        mesh = []
        for r in range(self.rows):
            for c in range(self.cols):
                x0, y0 = gx[r, c], gy[r, c]
                x1, y1 = gx[r, c + 1], gy[r + 1, c + 1]
                x2, y2 = gx[r + 1, c], gy[r + 1, c]
                d = ((dxs[r, c], dys[r, c]), (dxs[r, c + 1], dys[r, c + 1]),
                     (dxs[r + 1, c + 1], dys[r + 1, c + 1]), (dxs[r + 1, c], dys[r + 1, c]))
                # PIL 的 MESH 四边形顺序是 NW -> SW -> SE -> NE
                quad = (int(round(x0 - d[0][0])), int(round(y0 - d[0][1])),
                        int(round(x0 - d[3][0])), int(round(y1 - d[3][1])),
                        int(round(x1 - d[2][0])), int(round(y1 - d[2][1])),
                        int(round(x1 - d[1][0])), int(round(y0 - d[1][1])))
                mesh.append(((int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))), quad))
        out = self.base_img.transform((self.w, self.h), Image.MESH, mesh, Image.BILINEAR)
        return out

    def render_slow(self, **kw) -> Image.Image:
        dx, dy = self.field(**kw)
        h, w = self.h, self.w
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        sx = np.clip(xx - dx, 0, w - 1)
        sy = np.clip(yy - dy, 0, h - 1)

        x0 = sx.astype(np.int32); y0 = sy.astype(np.int32)
        x1 = np.minimum(x0 + 1, w - 1); y1 = np.minimum(y0 + 1, h - 1)
        wx = (sx - x0)[..., None]
        wy = (sy - y0)[..., None]

        b = self.base
        top = b[y0, x0] * (1 - wx) + b[y0, x1] * wx
        bot = b[y1, x0] * (1 - wx) + b[y1, x1] * wx
        out = top * (1 - wy) + bot * wy
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")
