# -*- coding: utf-8 -*-
"""分层网格形变运行时（Live2D 思路，纯 numpy + PIL）。

和上一版（整张图一起动）的区别：按掩膜把图分成 头发 / 身体 两个权重区，
两套位移场在网格角点上加权混合，头发滞后于身体 —— 这就是"头发会飘"的观感来源。

每帧只做一次 PIL MESH 变换（C 实现的分片仿射），实测 ~10ms。
"""

from __future__ import annotations

import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "assets", "chibi2")


def _smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


class LayerRig:
    def __init__(self, height_px: int):
        sprite = Image.open(os.path.join(DIR, "sprite.png")).convert("RGBA")
        masks = Image.open(os.path.join(DIR, "masks.png")).convert("RGB")

        scale = height_px / sprite.height
        self.w = max(8, int(sprite.width * scale))
        self.h = max(8, int(sprite.height * scale))
        self.pad = max(6, int(self.h * 0.055))     # 脚下留白，放投影
        self.H = self.h + self.pad
        sprite = sprite.resize((self.w, self.h), Image.LANCZOS)
        masks = masks.resize((self.w, self.h), Image.LANCZOS)

        self.sprite = sprite
        m = np.asarray(masks).astype(np.float32) / 255.0
        self.w_hair = m[:, :, 0]
        self.m_skin = m[:, :, 1]
        self.w_cloth = m[:, :, 2]

        # 脸部/眼睛位置：只在上半区找皮肤（下半区的皮肤是手和腿）
        upper = self.m_skin.copy()
        upper[int(self.h * 0.45):, :] = 0
        ys, xs = np.where(upper > 0.5)
        if len(ys) > 50:
            fy0, fy1 = ys.min(), ys.max()
            fx0, fx1 = xs.min(), xs.max()
            self.face_y = (fy0 + (fy1 - fy0) * 0.52) / self.h
            self.face_x = (fx0 + fx1) / 2 / self.w
            self.face_w = (fx1 - fx0) / self.w
        else:
            self.face_y, self.face_x, self.face_w = 0.25, 0.5, 0.5

        # 网格
        self.cols, self.rows = 20, 26
        xs_n = np.linspace(0, self.w - 1, self.cols + 1)
        ys_n = np.linspace(0, self.h - 1, self.rows + 1)
        self.gx, self.gy = np.meshgrid(xs_n, ys_n)

        self.phase = 0.0

    # ------------------------------------------------------------------ #
    def _fields(self, breath=0.0, sway=0.0, hair_sway=0.0, tilt=0.0,
                look=0.0, stretch=0.0, blink=0.0, bob=0.0):
        stretch = max(-0.35, min(0.35, stretch))
        sway = max(-1.3, min(1.3, sway))
        hair_sway = max(-1.8, min(1.8, hair_sway))
        tilt = max(-0.8, min(0.8, tilt))
        W, H = float(self.w), float(self.h)
        X = self.gx / max(1, W - 1)
        Y = self.gy / max(1, H - 1)

        # ---------------- 身体 ----------------
        # 关键：脚必须钉死。权重用 (1-Y)^3，到脚踝(≈0.93)已经接近 0
        anchor = (1.0 - Y) ** 3.0
        torso = _smoothstep((Y - 0.30) / 0.42) * (1 - _smoothstep((Y - 0.80) / 0.20))
        head_w = _smoothstep((0.52 - Y) / 0.52)          # 只在脖子以上生效

        dx_b = (sway * 0.012 * anchor
                + look * 0.012 * head_w
                + tilt * (0.46 - Y) * 0.09 * head_w
                + (X - 0.5) * (-stretch) * 0.022 * anchor)
        dy_b = (breath * 0.005 * torso
                + (Y - 1.0) * stretch * 0.045
                + bob * 0.018 * anchor)

        # ---------------- 头发 ----------------
        # 头发允许比身体动得多，但幅度收敛，且越靠下越吃“发梢”的重量
        drop = _smoothstep((Y - 0.30) / 0.70)
        wave = math.sin(self.phase)
        dx_h = (hair_sway * 0.020 * (0.25 + 0.75 * drop)
                + 0.004 * wave * drop
                + tilt * (0.46 - Y) * 0.12 * head_w)
        dy_h = (0.010 * math.sin(self.phase * 0.7 + 1.1) * drop
                - abs(breath) * 0.003 * drop)

        # ---------------- 混合 ----------------
        wh = self._sample(self.w_hair, X, Y)
        wh = np.clip(wh * 1.15, 0, 1)
        dx = (dx_b * (1 - wh) + dx_h * wh) * W
        dy = (dy_b * (1 - wh) + dy_h * wh) * H

        # ---------------- 眨眼 ----------------
        if blink > 0.01:
            r = max(0.02, self.face_w * 0.19)
            for sgn in (-1, 1):
                cx = self.face_x + sgn * self.face_w * 0.22
                d = ((X - cx) / r) ** 2 + ((Y - self.face_y) / (r * 0.55)) ** 2
                wgt = np.exp(-d * 1.5) * blink
                dy -= (Y - self.face_y) * H * 0.60 * wgt
                dy += np.clip(Y - self.face_y, 0, 1) * H * 0.26 * wgt
        return dx, dy

    def _sample(self, mask, X, Y):
        h, w = mask.shape
        px = np.clip((X * (w - 1)).astype(int), 0, w - 1)
        py = np.clip((Y * (h - 1)).astype(int), 0, h - 1)
        return mask[py, px]

    # ------------------------------------------------------------------ #
    def _shadow(self, sway: float, bob: float) -> Image.Image:
        """脚下的软阴影：位置几乎不随摆动移动，用来“钉住”视觉重心。"""
        sh = Image.new("RGBA", (self.w, self.H), (0, 0, 0, 0))
        cx = self.w * 0.5 + sway * self.w * 0.010
        cy = self.h + self.pad * 0.45 + bob * self.h * 0.008
        rx = self.w * (0.255 - abs(sway) * 0.012)
        ry = max(3.0, self.h * 0.026)
        d = ImageDraw.Draw(sh)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(46, 32, 72, 100))
        return sh.filter(ImageFilter.GaussianBlur(max(1.5, self.h * 0.012)))

    def render(self, phase: float = 0.0, shadow: bool = True, **kw) -> Image.Image:
        self.phase = phase
        dx, dy = self._fields(**kw)
        mesh = []
        for r in range(self.rows):
            for c in range(self.cols):
                x0, y0 = self.gx[r, c], self.gy[r, c]
                x1, y1 = self.gx[r, c + 1], self.gy[r + 1, c + 1]
                x2, y2 = self.gx[r + 1, c], self.gy[r + 1, c]
                quad = (
                    int(round(x0 - dx[r, c])), int(round(y0 - dy[r, c])),
                    int(round(x0 - dx[r + 1, c])), int(round(y2 - dy[r + 1, c])),
                    int(round(x1 - dx[r + 1, c + 1])), int(round(y1 - dy[r + 1, c + 1])),
                    int(round(x1 - dx[r, c + 1])), int(round(y0 - dy[r, c + 1])),
                )
                box = (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)))
                mesh.append((box, quad))
        out = self.sprite.transform((self.w, self.h), Image.MESH, mesh, Image.BILINEAR)
        canvas = Image.new("RGBA", (self.w, self.H), (0, 0, 0, 0))
        if shadow:
            canvas.alpha_composite(self._shadow(kw.get("sway", 0.0), kw.get("bob", 0.0)))
        canvas.alpha_composite(out, (0, 0))
        return canvas
