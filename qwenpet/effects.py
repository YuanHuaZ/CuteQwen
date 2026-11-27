# -*- coding: utf-8 -*-
"""轻量级漂浮粒子特效（爱心、四角星、睡觉 Zzz）。"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .layered_win import _load_cjk_font


@dataclass
class Particle:
    kind: str  # "heart", "star", "zzz"
    x: float
    y: float
    vx: float
    vy: float
    age: float
    life: float
    size: float
    color: tuple[int, int, int]


class ParticleSystem:
    def __init__(self, canvas_size: int):
        self.size = canvas_size
        self.items: list[Particle] = []
        self._font = _load_cjk_font(max(12, int(canvas_size * 0.065)))

    def resize(self, canvas_size: int):
        self.size = canvas_size
        self._font = _load_cjk_font(max(12, int(canvas_size * 0.065)))

    def emit_hearts(self, count: int = 5):
        S = self.size
        for _ in range(count):
            self.items.append(Particle(
                kind="heart",
                x=S * random.uniform(0.32, 0.68),
                y=S * random.uniform(0.16, 0.30),
                vx=random.uniform(-16.0, 16.0),
                vy=random.uniform(-48.0, -28.0),
                age=0.0,
                life=random.uniform(0.9, 1.4),
                size=S * random.uniform(0.036, 0.052),
                color=random.choice([(255, 130, 175), (235, 150, 255), (255, 165, 200)]),
            ))

    def emit_stars(self, count: int = 6):
        S = self.size
        for _ in range(count):
            self.items.append(Particle(
                kind="star",
                x=S * random.uniform(0.24, 0.76),
                y=S * random.uniform(0.14, 0.45),
                vx=random.uniform(-26.0, 26.0),
                vy=random.uniform(-52.0, -24.0),
                age=0.0,
                life=random.uniform(0.8, 1.3),
                size=S * random.uniform(0.035, 0.055),
                color=random.choice([(255, 226, 155), (185, 175, 255), (240, 232, 255)]),
            ))

    def emit_zzz(self):
        S = self.size
        self.items.append(Particle(
            kind="zzz",
            x=S * random.uniform(0.56, 0.66),
            y=S * 0.22,
            vx=random.uniform(8.0, 16.0),
            vy=random.uniform(-30.0, -22.0),
            age=0.0,
            life=1.8,
            size=S * 0.055,
            color=(215, 205, 255),
        ))

    def emit_note(self):
        S = self.size
        self.items.append(Particle(
            kind="note",
            x=S * random.uniform(0.28, 0.72),
            y=S * random.uniform(0.16, 0.28),
            vx=random.uniform(-14.0, 14.0),
            vy=random.uniform(-38.0, -24.0),
            age=0.0,
            life=1.4,
            size=S * 0.058,
            color=random.choice([(255, 212, 148), (195, 182, 255), (255, 168, 212)]),
        ))

    def update(self, dt: float):
        alive: list[Particle] = []
        for p in self.items:
            p.age += dt
            if p.age < p.life:
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.vx *= max(0.0, 1.0 - dt * 1.5)
                alive.append(p)
        self.items = alive

    def draw(self, img: Image.Image) -> Image.Image:
        if not self.items:
            return img
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        for p in self.items:
            t = p.age / p.life
            alpha = int(255 * math.sin(min(1.0, t) * math.pi))
            if alpha <= 4:
                continue
            r, g, b = p.color
            col = (r, g, b, alpha)
            x, y, sz = p.x, p.y, p.size
            if p.kind == "star":
                # 四角星（呼应帽子上的宝石）
                pts = [
                    (x, y - sz),
                    (x + sz * 0.28, y - sz * 0.28),
                    (x + sz, y),
                    (x + sz * 0.28, y + sz * 0.28),
                    (x, y + sz),
                    (x - sz * 0.28, y + sz * 0.28),
                    (x - sz, y),
                    (x - sz * 0.28, y - sz * 0.28),
                ]
                d.polygon(pts, fill=col)
            elif p.kind == "heart":
                r0 = sz * 0.42
                d.ellipse((x - r0 * 1.8, y - r0, x + r0 * 0.1, y + r0 * 0.9), fill=col)
                d.ellipse((x - r0 * 0.1, y - r0, x + r0 * 1.8, y + r0 * 0.9), fill=col)
                d.polygon([(x - r0 * 1.75, y + r0 * 0.25), (x + r0 * 1.75, y + r0 * 0.25), (x, y + sz * 1.15)], fill=col)
            elif p.kind == "note":
                d.text((x, y), "♪", font=self._font, fill=col)
            else:
                d.text((x, y), "Z", font=self._font, fill=col)
        return Image.alpha_composite(img, overlay)
