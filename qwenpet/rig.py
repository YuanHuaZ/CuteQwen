# -*- coding: utf-8 -*-
"""Q 版角色绘制核心（按素材立绘 / 三视图还原）。

造型要点（对照三视图逐项落实）：
  1. 蓝紫长卷发 + 头顶编发 + 右侧前胸垂下的粗发辫
  2. 深靛色小圆帽 + 蓝宝石 + 帽下白色褶皱 + 流苏
  3. 象牙白立领长裙，金色镶边，胸前盘扣
  4. 深靛大袖外袍（前襟敞开、下摆尖角），回纹金边
  5. 蓝色腰带 + 圆形金框腰饰 + 蝴蝶结与流苏
  6. 左手折扇、紫色高跟

画布 320x320 逻辑单位，3 倍超采样后缩小，保证桌宠尺寸下的边缘质量。
"""

from __future__ import annotations

import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .palette import PAL

SS = 3
W = H = 320
CW, CH = W * SS, H * SS

GROUND_Y = 300.0
HEAD_CX, HEAD_CY = 160.0, 126.0
FACE_CX, FACE_CY = 160.0, 128.0
FACE_RX, FACE_RY = 54.0, 52.0
HEAD_RX, HEAD_RY = 58.0, 55.0
HEAD_PIVOT = (HEAD_CX, HEAD_CY + 54.0)


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def _s(pts):
    return [(x * SS, y * SS) for x, y in pts]


def bez(p0, p1, p2, p3, n=26):
    out = []
    for i in range(n + 1):
        t = i / n
        m = 1.0 - t
        x = m * m * m * p0[0] + 3 * m * m * t * p1[0] + 3 * m * t * t * p2[0] + t * t * t * p3[0]
        y = m * m * m * p0[1] + 3 * m * m * t * p1[1] + 3 * m * t * t * p2[1] + t * t * t * p3[1]
        out.append((x, y))
    return out


def chain(start, segs, n=26):
    pts = [start]
    cur = start
    for c1, c2, end in segs:
        pts += bez(cur, c1, c2, end, n)[1:]
        cur = end
    return pts


def mirror(pts, axis=HEAD_CX):
    return [(2 * axis - x, y) for x, y in pts]


def poly(img, pts, fill=None, line=None, lw=2.0, closed=True):
    d = ImageDraw.Draw(img, "RGBA")
    P = _s(pts)
    if fill:
        d.polygon(P, fill=fill)
    if line:
        d.line(P + ([P[0]] if closed else []), fill=line,
               width=max(1, int(round(lw * SS))), joint="curve")


def stroke(img, pts, color, lw=2.0):
    d = ImageDraw.Draw(img, "RGBA")
    d.line(_s(pts), fill=color, width=max(1, int(round(lw * SS))), joint="curve")


def ellipse(img, cx, cy, rx, ry, fill=None, line=None, lw=2.0, rot=0.0):
    if abs(rot) > 0.01:
        layer = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer, "RGBA")
        box = [(cx - rx) * SS, (cy - ry) * SS, (cx + rx) * SS, (cy + ry) * SS]
        if fill:
            d.ellipse(box, fill=fill)
        if line:
            d.ellipse(box, outline=line, width=max(1, int(round(lw * SS))))
        img.alpha_composite(layer.rotate(rot, resample=Image.BICUBIC,
                                         center=(cx * SS, cy * SS)))
        return
    d = ImageDraw.Draw(img, "RGBA")
    box = [(cx - rx) * SS, (cy - ry) * SS, (cx + rx) * SS, (cy + ry) * SS]
    if fill:
        d.ellipse(box, fill=fill)
    if line:
        d.ellipse(box, outline=line, width=max(1, int(round(lw * SS))))


def rrect(img, x0, y0, x1, y1, r, fill=None, line=None, lw=2.0):
    d = ImageDraw.Draw(img, "RGBA")
    box = [x0 * SS, y0 * SS, x1 * SS, y1 * SS]
    if fill:
        d.rounded_rectangle(box, radius=r * SS, fill=fill)
    if line:
        d.rounded_rectangle(box, radius=r * SS, outline=line, width=max(1, int(round(lw * SS))))


def limb(img, a, b, r, fill, line=None, lw=2.0):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-6
    nx, ny = -dy / L * r, dx / L * r
    poly(img, [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny),
               (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)], fill=fill)
    ellipse(img, a[0], a[1], r, r, fill=fill)
    ellipse(img, b[0], b[1], r, r, fill=fill)
    if line:
        stroke(img, [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny)], line, lw)
        stroke(img, [(a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny)], line, lw)


def egg_pts(cx, cy, rx, ry_t, ry_b, taper=0.18, n=76):
    pts = []
    for i in range(n):
        th = 2 * math.pi * i / n
        s, c = math.sin(th), math.cos(th)
        if c >= 0:
            ry, f = ry_t, 1.0
        else:
            ry, f = ry_b, 1.0 - taper * (-c) ** 1.5
        pts.append((cx + rx * s * f, cy - ry * c))
    return pts


def heart_pts(cx, cy, s):
    pts = []
    for i in range(41):
        t = math.pi * 2 * i / 40
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * s / 16.0, cy + y * s / 16.0))
    return pts


def star_pts(cx, cy, r, r2=None, n=4, rot=0.0):
    r2 = r * 0.34 if r2 is None else r2
    pts = []
    for i in range(n * 2):
        a = rot + math.pi * i / n
        rad = r if i % 2 == 0 else r2
        pts.append((cx + math.cos(a) * rad, cy + math.sin(a) * rad))
    return pts


def tassel(img, x, y, length=18, color=None, bead=None):
    """流苏：绳 + 结珠 + 穗。"""
    color = color or PAL["gold_mid"]
    stroke(img, [(x, y), (x, y + 3)], PAL["gold_deep"], 1.4)
    ellipse(img, x, y + 4.5, 2.6, 2.6, fill=bead or PAL["iris"], line=PAL["line"], lw=1.0)
    stroke(img, [(x, y + 7), (x, y + length)], color, 1.6)
    for k in range(3):
        dx = (k - 1) * 2.2
        stroke(img, [(x + dx, y + length - 4), (x + dx * 1.6, y + length + 4)], color, 1.2)


# --------------------------------------------------------------------------- #
# 头发
# --------------------------------------------------------------------------- #
def _ring_of(layer, px=2):
    """取 alpha 的环带，作为一条外轮廓。"""
    a = layer.getchannel("A")
    k = px * 2 + 1
    ring = ImageChops.subtract(a.filter(ImageFilter.MaxFilter(k)),
                               a.filter(ImageFilter.MinFilter(k)))
    return ring.filter(ImageFilter.GaussianBlur(0.5 * SS))


def _back_hair_layer(sway=0.0):
    """后发（画在身体后面）：宽、及腰、下缘分缕，被裙子和外袍挡住中间。"""
    s = sway * 3.5
    img = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))

    left = chain((160 + s, 40), [
        ((116 + s, 42), (92 + s, 82), (88 + s, 128)),
        ((84 + s, 170), (80 + s, 206), (86 + s, 236)),
        ((90 + s, 252), (98 + s, 242), (104 + s, 254)),      # 发梢
        ((112 + s, 244), (120 + s, 256), (128 + s, 250)),
        ((136 + s, 258), (146 + s, 248), (152 + s, 256)),
        ((157 + s, 250), (159 + s, 254), (160 + s, 252)),
    ])
    right = chain((160 + s, 40), [
        ((204 + s, 42), (228 + s, 82), (232 + s, 128)),
        ((236 + s, 170), (240 + s, 206), (234 + s, 236)),
        ((230 + s, 252), (222 + s, 242), (216 + s, 254)),
        ((208 + s, 244), (200 + s, 256), (192 + s, 250)),
        ((184 + s, 258), (174 + s, 248), (168 + s, 256)),
        ((163 + s, 250), (161 + s, 254), (160 + s, 252)),
    ])
    poly(img, left + right[::-1][1:], fill=PAL["hair"])

    # 内缘暗部 + 分缕线
    for sgn in (-1, 1):
        inner = chain((160 + sgn * 58, 92), [
            ((160 + sgn * 74, 140), (160 + sgn * 76, 192), (160 + sgn * 66, 232)),
            ((160 + sgn * 54, 246), (160 + sgn * 48, 232), (160 + sgn * 46, 214)),
            ((160 + sgn * 50, 168), (160 + sgn * 48, 126), (160 + sgn * 44, 96)),
        ])
        poly(img, inner, fill=PAL["hair_shadow"])
        for off, y0, y1 in ((54, 96, 180), (68, 120, 228), (78, 150, 244)):
            pts = chain((160 + sgn * off, y0), [
                ((160 + sgn * (off + 7), y0 + 28),
                 (160 + sgn * (off + 9), y1 - 24),
                 (160 + sgn * (off + 2), y1)),
            ], n=16)
            stroke(img, pts, PAL["hair_shadow"], 2.0)
        stroke(img, chain((160 + sgn * 44, 104), [
            ((160 + sgn * 58, 132), (160 + sgn * 60, 162), (160 + sgn * 56, 184)),
        ], n=16), PAL["hair_light"], 2.8)

    ring = Image.new("RGBA", (CW, CH), PAL["line"])
    ring.putalpha(_ring_of(img, 2))
    img.alpha_composite(ring)
    return img


def _front_hair_layer(p):
    """刘海 + 斜扫的一缕 + 头顶编发 + 肩前两缕（画在脸和身体上面）。"""
    s = p.get("hair_sway", 0.0) * 3.0
    img = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))

    # 刘海
    top = chain((92, 124), [
        ((96, 62), (126, 42), (160, 41)),
        ((194, 42), (224, 62), (228, 124)),
    ], n=30)
    bottom = chain((228, 124), [
        ((208, 100), (186, 94), (168, 94)),
        ((150, 94), (136, 100), (122, 106)),
        ((110, 112), (100, 118), (92, 124)),
    ], n=24)
    poly(img, top + bottom[1:], fill=PAL["hair"])

    # 斜扫过额头的一缕
    sweep = chain((150, 42), [
        ((176, 58), (198, 84), (208, 104)),
        ((210, 112), (202, 116), (196, 110)),
        ((186, 92), (172, 66), (156, 50)),
    ])
    poly(img, sweep, fill=PAL["hair"])

    # 头顶编发
    for i in range(7):
        t = i / 6.0
        x = 146 + t * 60
        y = 50 - math.sin(t * math.pi) * 8
        poly(img, [(x - 6, y - 3), (x, y - 7), (x + 6, y - 2), (x, y + 5)],
             fill=PAL["hair"])

    # 肩前两缕长发
    for sgn in (-1, 1):
        outer = chain((160 + sgn * 52, 88), [
            ((160 + sgn * 68 + s, 118), (160 + sgn * 72 + s, 158), (160 + sgn * 65 + s, 194)),
            ((160 + sgn * 61 + s, 214), (160 + sgn * 54 + s, 222), (160 + sgn * 50 + s, 212)),
            ((160 + sgn * 54 + s, 182), (160 + sgn * 52 + s, 138), (160 + sgn * 44, 94)),
        ])
        poly(img, outer, fill=PAL["hair"])
        stroke(img, chain((160 + sgn * 56, 108), [
            ((160 + sgn * 64 + s, 136), (160 + sgn * 64 + s, 168), (160 + sgn * 58 + s, 196)),
        ], n=14), PAL["hair_light"], 2.4)

    # 刘海内部的暗部与高光
    stroke(img, chain((126, 58), [((112, 76), (104, 94), (98, 108))], n=16),
           PAL["hair_shadow"], 2.4)
    stroke(img, chain((182, 56), [((194, 74), (202, 92), (206, 104))], n=16),
           PAL["hair_shadow"], 2.0)
    stroke(img, chain((102, 92), [((120, 56), (144, 48), (160, 48))], n=20),
           PAL["hair_light"], 3.4)
    stroke(img, chain((162, 58), [((182, 82), (192, 98), (196, 106))], n=14),
           PAL["hair_light"], 2.2)

    ring = Image.new("RGBA", (CW, CH), PAL["line"])
    ring.putalpha(_ring_of(img, 2))
    img.alpha_composite(ring)
    return img


def _hat(img):
    """深靛小圆帽（歪戴）：白褶边 + 金边 + 圆形金框徽章 + 珠坠。"""
    cx, cy, rot = 112.0, 62.0, -14.0
    band = chain((cx - 32, cy + 5), [
        ((cx - 16, cy + 15), (cx + 16, cy + 15), (cx + 32, cy + 4)),
        ((cx + 18, cy + 2), (cx - 18, cy + 2), (cx - 32, cy + 5)),
    ])
    poly(img, band, fill="#FBF7FB", line=PAL["line"], lw=1.4)
    for i in range(5):
        t = (i + 0.5) / 5.0
        px_ = cx - 26 + t * 52
        py_ = cy + 8 + 5.5 * math.sin(math.pi * t)
        ellipse(img, px_, py_, 5.2, 4.4, fill="#FFFFFF", line="#D9CFE2", lw=0.9)
    ellipse(img, cx, cy, 32, 12.0, fill=PAL["gold_mid"], rot=rot)
    ellipse(img, cx, cy - 1, 29, 10.0, fill=PAL["cloak"], line=PAL["line"], lw=1.8, rot=rot)
    ellipse(img, cx, cy - 8, 29, 9.0, fill=PAL["cloak_mid"], line=PAL["line"], lw=1.6, rot=rot)

    ex, ey = 84.0, 74.0
    ellipse(img, ex, ey, 12.5, 12.5, fill=PAL["gold"], line=PAL["line"], lw=1.6)
    ellipse(img, ex, ey, 9.2, 9.2, fill="#FBF7FB", line=PAL["gold_deep"], lw=1.2)
    poly(img, star_pts(ex, ey, 6.0, 2.6, n=4), fill=PAL["iris"])
    for i in range(3):
        ellipse(img, ex - 3 + i * 3.0, ey + 14 + i * 1.6, 1.5, 1.5,
                fill=PAL["gold"], line=PAL["gold_deep"], lw=0.8)
    poly(img, star_pts(ex, ey + 25, 4.4, 2.2, n=4), fill=PAL["iris"], line=PAL["line"], lw=1.0)
    tassel(img, ex, ey + 29, length=13)


def _front_braid(img, sway=0.0):
    """肩前垂下的粗辫子：从下颌外侧一路到胸前，避开脸。"""
    s = sway * 1.2
    segs = [(96, 152), (99, 162), (102, 172), (105, 182), (108, 192),
            (111, 202), (114, 212), (116, 221)]
    for i, (x, y) in enumerate(segs):
        rx = 8.8 - i * 0.26
        ellipse(img, x + s, y, rx, rx * 0.78, fill=PAL["hair"],
                line=PAL["line"], lw=1.3, rot=(i % 2) * 30 - 15)
    for i, (x, y) in enumerate(segs[:-1]):
        stroke(img, [(x + s - 5, y + 1), (x + s + 5, y + 8)], PAL["hair_shadow"], 1.6)
        stroke(img, [(x + s - 4, y), (x + s + 3, y + 5)], PAL["hair_light"], 1.4)
    x_end, y_end = segs[-1][0] + s, segs[-1][1] + 4
    ellipse(img, x_end, y_end, 3.6, 2.8, fill=PAL["ribbon"], line=PAL["line"], lw=1.2)
    tassel(img, x_end, y_end + 3, length=12)


# --------------------------------------------------------------------------- #
# 五官
# --------------------------------------------------------------------------- #
def _eye(img, cx, cy, rx, ry, open_amt=1.0, direction=0.0):
    if open_amt <= 0.22:
        pts = bez((cx - rx, cy - 1), (cx - rx * 0.4, cy + ry * 0.38),
                  (cx + rx * 0.4, cy + ry * 0.38), (cx + rx, cy - 1), 20)
        stroke(img, pts, PAL["line"], 3.0)
        return

    ry_e = ry * open_amt
    ellipse(img, cx, cy, rx, ry_e, fill=PAL["eye_white"])
    px = cx + direction * rx * 0.26
    py = cy + ry_e * 0.04
    irx, iry = rx * 0.80, ry_e * 0.86
    ellipse(img, px, py, irx, iry, fill=PAL["iris"])
    ellipse(img, px, py + iry * 0.46, irx * 0.90, iry * 0.46, fill=PAL["iris_light"])
    ellipse(img, px, py - iry * 0.34, irx * 0.96, iry * 0.62, fill=PAL["iris"])
    ellipse(img, px, py + iry * 0.14, irx * 0.38, iry * 0.40, fill=PAL["iris_dark"])
    ellipse(img, px - irx * 0.34, py - iry * 0.36, irx * 0.30, iry * 0.26, fill="#FFFFFF")
    ellipse(img, px + irx * 0.32, py + iry * 0.40, irx * 0.15, iry * 0.14, fill="#FFFFFF")

    lash = bez((cx - rx - 1.2, cy - ry_e * 0.20), (cx - rx * 0.5, cy - ry_e * 1.22),
               (cx + rx * 0.5, cy - ry_e * 1.18), (cx + rx + 1.2, cy - ry_e * 0.26), 22)
    stroke(img, lash, PAL["line"], 3.6)
    stroke(img, [(cx + rx, cy - ry_e * 0.28), (cx + rx + 4.2, cy - ry_e * 0.58)],
           PAL["line"], 2.6)
    stroke(img, [(cx - rx, cy - ry_e * 0.24), (cx - rx - 3.0, cy - ry_e * 0.50)],
           PAL["line"], 2.2)


def _earring(img, side):
    x = HEAD_CX + side * 59
    ellipse(img, x, HEAD_CY + 30, 2.2, 2.2, fill=None, line=PAL["gold_deep"], lw=1.2)
    stroke(img, [(x, HEAD_CY + 33), (x, HEAD_CY + 37)], PAL["gold_deep"], 1.1)
    poly(img, star_pts(x, HEAD_CY + 41, 3.2, 1.9, n=4), fill=PAL["gold"],
         line=PAL["gold_deep"], lw=0.9)


_MASK_CACHE = {}


def _load_mask():
    """载入从素材描出来的头发/帽子掩膜（R=头发, B=帽子, G 预留）。"""
    if not _MASK_CACHE:
        import json
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        _MASK_CACHE["img"] = Image.open(os.path.join(root, "assets", "head_masks.png")).convert("RGB")
        with open(os.path.join(root, "assets", "head_trace.json"), encoding="utf-8") as f:
            _MASK_CACHE["meta"] = json.load(f)
    return _MASK_CACHE["img"], _MASK_CACHE["meta"]


def _traced_hair_layer():
    """把素材里的头发/帽子掩膜按“脸的包围盒”对齐放大，直接着色。"""
    mask, meta = _load_mask()
    # 脸洞在掩膜里的真实比例（用网格量出来的：x 0.203~0.609，y 0.162~0.605）
    hx0, hy0, hx1 = 0.203, 0.162, 0.609
    sx = (FACE_RX * 2) / ((hx1 - hx0) * meta["mask_w"])
    sy = 0.62                      # 竖直方向压一点，长发才不会顶到脚底
    bw = meta["mask_w"] * sx
    bh = meta["mask_h"] * sy
    x0 = FACE_CX - ((hx0 + hx1) / 2) * bw
    y0 = (FACE_CY - FACE_RY) - hy0 * bh

    size = (max(1, int(bw * SS)), max(1, int(bh * SS)))
    m = mask.resize(size, Image.LANCZOS)
    hair_a = m.getchannel("R")
    # 清掉掩膜里残留的小洞（线稿留下的）
    hair_a = hair_a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(float(SS) * 0.5))
    # 把脸的位置从头发里挖出来，保证五官完全露出
    face_cut = Image.new("L", size, 0)
    fx = (FACE_CX - x0) * SS
    fy = (FACE_CY - y0) * SS
    ImageDraw.Draw(face_cut).ellipse(
        [fx - FACE_RX * SS * 1.02, fy - FACE_RY * SS * 1.06,
         fx + FACE_RX * SS * 1.02, fy + FACE_RY * SS * 1.06], fill=255)
    face_cut = face_cut.filter(ImageFilter.GaussianBlur(float(SS) * 1.2))
    hair_a = ImageChops.subtract(hair_a, face_cut)

    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    # 头发
    hair = Image.new("RGBA", size, PAL["hair"])
    hair.putalpha(hair_a)
    # 轮廓
    ring = Image.new("RGBA", size, PAL["line"])
    solid = hair.copy()
    solid.putalpha(hair_a.point(lambda v: 255 if v > 120 else 0))
    ring.putalpha(_ring_of(solid, max(1, int(1.2 * SS))))
    hair.alpha_composite(ring)

    out.alpha_composite(hair, (int(x0 * SS), int(y0 * SS)))

    return out


ART_HEAD = False         # True: 用素材里的头部（Q 版靠小身体成立）；False: 程序化头部
_HEAD_IMG = {}


def _art_head(size_h=130.0):
    key = (size_h,)
    if key not in _HEAD_IMG:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        im = Image.open(os.path.join(root, "assets", "chibi", "bust.png")).convert("RGBA")
        w = int(im.width * size_h / im.height)
        _HEAD_IMG[key] = im.resize((w, int(size_h)), Image.LANCZOS)
    return _HEAD_IMG[key]


def _head_layer(p):
    layer = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    op = p.get("eye_open", 1.0)
    dirv = p.get("eye_dir", 0.0)

    if ART_HEAD:
        im = _art_head(210.0 * SS)
        layer.alpha_composite(im, (int((CW - im.width) / 2), int(230 * SS - im.height)))
        # 接缝处的软阴影，藏住原画被裁断的边缘
        seam = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
        ellipse(seam, 160, 232, 76, 9, fill=(60, 44, 90, 60))
        layer.alpha_composite(seam.filter(ImageFilter.GaussianBlur(3.0 * SS)))
        # 原画自带腰封，这里不再叠加，避免“双层腰带”
        tilt0 = p.get("head_tilt", 0.0)
        if abs(tilt0) > 0.05:
            layer = layer.rotate(tilt0, resample=Image.BICUBIC,
                                 center=(HEAD_PIVOT[0] * SS, HEAD_PIVOT[1] * SS))
        return layer

    # 1) 前发（刘海等）在脸之后单独合成

    # 2) 脸
    poly(layer, egg_pts(FACE_CX, FACE_CY + 2, FACE_RX, FACE_RY, FACE_RY + 2, 0.22),
         fill=PAL["skin"], line=PAL["line"], lw=2.0)

    # 3) 刘海投影
    sh = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    poly(sh, chain((100, 90), [
        ((120, 112), (150, 118), (176, 114)),
        ((198, 110), (212, 98), (218, 90)),
        ((196, 76), (118, 76), (100, 90)),
    ]), fill=PAL["skin_shadow"])
    sh.putalpha(sh.getchannel("A").point(lambda v: int(v * 0.42)))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2.0 * SS)))

    _earring(layer, -1)
    _earring(layer, 1)

    _eye(layer, HEAD_CX - 23, HEAD_CY + 12, 15.0, 15.5, op, dirv)
    _eye(layer, HEAD_CX + 23, HEAD_CY + 12, 15.0, 15.5, op, dirv)

    for sgn in (-1, 1):
        bx = HEAD_CX + sgn * 23
        stroke(layer, bez((bx - 9, HEAD_CY - 4), (bx - 3, HEAD_CY - 9),
                          (bx + 4, HEAD_CY - 8), (bx + 9, HEAD_CY - 4), 14),
               PAL["hair_shadow"], 2.0)

    ellipse(layer, HEAD_CX + 1, HEAD_CY + 28, 1.5, 1.1, fill=PAL["skin_line"])
    mouth = p.get("mouth", "smile")
    my = HEAD_CY + 36
    if mouth == "smile":
        stroke(layer, bez((HEAD_CX - 5, my), (HEAD_CX - 2, my + 4.4),
                          (HEAD_CX + 2, my + 4.4), (HEAD_CX + 5, my), 14),
               PAL["line"], 1.9)
    elif mouth == "open":
        poly(layer, chain((HEAD_CX - 6, my - 1), [
            ((HEAD_CX - 3, my + 8), (HEAD_CX + 3, my + 8), (HEAD_CX + 6, my - 1)),
            ((HEAD_CX + 2, my - 4), (HEAD_CX - 2, my - 4), (HEAD_CX - 6, my - 1)),
        ]), fill="#B55C74", line=PAL["line"], lw=1.4)
    elif mouth == "sleep":
        ellipse(layer, HEAD_CX, my + 1, 2.8, 2.6, fill="#B55C74", line=PAL["line"], lw=1.2)
    elif mouth == "flat":
        stroke(layer, [(HEAD_CX - 4, my + 1), (HEAD_CX + 4, my + 1)], PAL["line"], 1.7)

    blush = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    ellipse(blush, HEAD_CX - 34, HEAD_CY + 24, 10.5, 5.2, fill=PAL["blush"])
    ellipse(blush, HEAD_CX + 34, HEAD_CY + 24, 10.5, 5.2, fill=PAL["blush"])
    blush.putalpha(blush.getchannel("A").point(lambda v: int(v * 0.5)))
    layer.alpha_composite(blush.filter(ImageFilter.GaussianBlur(1.2 * SS)))

    # 4) 真图头发 / 帽子（掩膜里已经挖掉了脸）
    layer.alpha_composite(_traced_hair_layer())


    tilt = p.get("head_tilt", 0.0)
    if abs(tilt) > 0.05:
        layer = layer.rotate(tilt, resample=Image.BICUBIC,
                             center=(HEAD_PIVOT[0] * SS, HEAD_PIVOT[1] * SS))
    return layer


# --------------------------------------------------------------------------- #
# 服装
# --------------------------------------------------------------------------- #
def _neck(img):
    rrect(img, 154, 150, 166, 186, 6, fill=PAL["skin"], line=PAL["line"], lw=1.6)
    ellipse(img, 160, 174, 6, 4, fill=PAL["skin_shadow"])


def _dress(img, p):
    """象牙白立领长裙。"""
    hem = p.get("hem_dy", 0.0)
    body = chain((132, 186), [
        ((127, 210), (124, 232), (120, 250 + hem)),
        ((110, 262 + hem), (102, 268 + hem), (94, 270 + hem)),
        ((124, 276 + hem), (142, 272 + hem), (160, 274 + hem)),
        ((178, 272 + hem), (198, 276 + hem), (226, 270 + hem)),
        ((218, 268 + hem), (210, 262 + hem), (204, 250 + hem)),
        ((196, 232), (193, 210), (188, 186)),
        ((172, 194), (148, 194), (132, 186)),
    ])
    poly(img, body, fill=PAL["ivory"], line=PAL["line"], lw=2.2)

    # 裙摆右侧暗部（柔和过渡）
    sh = chain((160, 214), [
        ((172, 228), (186, 248), (196, 268 + hem)),
        ((184, 274 + hem), (172, 274 + hem), (160, 274 + hem)),
        ((163, 252), (162, 232), (160, 214)),
    ])
    poly(img, sh, fill="#E9DFEA")

    # 裙面暗纹（素材上的花纹，极简表达）
    for cx_, cy_, r_ in ((134, 246, 4.0), (186, 252, 3.4)):
        poly(img, star_pts(cx_, cy_ + hem, r_, n=5), fill=PAL["ivory_shade"])

    # 下摆金边
    stroke(img, chain((104, 270 + hem), [
        ((124, 276 + hem), (142, 272 + hem), (160, 274 + hem)),
        ((178, 272 + hem), (198, 276 + hem), (226, 270 + hem)),
    ], n=20), PAL["gold_mid"], 2.2)

    # 立领：不加描边的白色领圈，靠金边和阴影和裙子分开
    rrect(img, 150, 174, 170, 191, 5, fill=PAL["ivory"])
    stroke(img, [(151, 177), (169, 177)], PAL["gold_mid"], 1.5)
    stroke(img, [(152, 189), (168, 189)], "#D9CCDD", 1.0)
    # 领口两侧一小段竖线，暗示立领合口
    stroke(img, [(152, 176), (152, 188)], "#D9CCDD", 1.0)
    stroke(img, [(168, 176), (168, 188)], "#D9CCDD", 1.0)

    # 前襟 + 盘扣
    stroke(img, [(160, 186), (160, 268 + hem)], PAL["ivory_shade"], 2.0)
    for by in (198, 214, 230):
        stroke(img, [(154, by), (166, by)], PAL["gold_mid"], 1.4)
        ellipse(img, 160, by, 2.2, 2.2, fill=PAL["gold"], line=PAL["gold_deep"], lw=0.8)


def _cloak(img, p):
    """深靛大袖外袍：两片前襟 + 回纹金边。"""
    hem = p.get("hem_dy", 0.0)
    for sgn in (-1, 1):
        outer = chain((160 + sgn * 38, 186), [
            ((160 + sgn * 54, 196), (160 + sgn * 64, 214), (160 + sgn * 72, 236)),
            ((160 + sgn * 78, 254 + hem), (160 + sgn * 84, 266 + hem), (160 + sgn * 88, 276 + hem)),
            ((160 + sgn * 74, 278 + hem), (160 + sgn * 66, 272 + hem), (160 + sgn * 58, 268 + hem)),
            ((160 + sgn * 50, 250 + hem), (160 + sgn * 44, 226), (160 + sgn * 40, 206)),
            ((160 + sgn * 38, 196), (160 + sgn * 38, 190), (160 + sgn * 38, 186)),
        ])
        poly(img, outer, fill=PAL["cloak"], line=PAL["line"], lw=2.2)

        # 内侧折光
        inner = chain((160 + sgn * 40, 200), [
            ((160 + sgn * 50, 226), (160 + sgn * 56, 252 + hem), (160 + sgn * 60, 266 + hem)),
            ((160 + sgn * 54, 268 + hem), (160 + sgn * 48, 262 + hem), (160 + sgn * 46, 248 + hem)),
            ((160 + sgn * 44, 224), (160 + sgn * 42, 206), (160 + sgn * 41, 198)),
        ])
        poly(img, inner, fill=PAL["cloak_mid"])

        # 金边：外缘一条 + 内缘一条（代替零散回纹，缩小后更干净）
        stroke(img, chain((160 + sgn * 38, 186), [
            ((160 + sgn * 54, 196), (160 + sgn * 64, 214), (160 + sgn * 72, 236)),
            ((160 + sgn * 78, 254 + hem), (160 + sgn * 84, 266 + hem), (160 + sgn * 88, 276 + hem)),
        ], n=22), PAL["gold_mid"], 2.4)
        stroke(img, chain((160 + sgn * 51, 200), [
            ((160 + sgn * 62, 216), (160 + sgn * 70, 238), (160 + sgn * 76, 262 + hem)),
        ], n=16), PAL["gold"], 1.2)
        # 下摆尖角的流苏
        tassel(img, 160 + sgn * 84, 274 + hem, length=12, color=PAL["ribbon"])


def _sash(img, p):
    """腰带 + 圆形金框腰饰 + 蝴蝶结。"""
    hem = p.get("hem_dy", 0.0)
    y = 226 + hem * 0.2
    poly(img, chain((124, y), [
        ((140, y - 3), (180, y - 3), (196, y)),
        ((196, y + 9), (180, y + 12), (160, y + 12)),
        ((140, y + 12), (124, y + 9), (124, y)),
    ]), fill=PAL["ribbon_dark"], line=PAL["line"], lw=1.8)
    stroke(img, [(126, y + 2), (194, y + 2)], PAL["gold"], 1.2)
    stroke(img, [(126, y + 10), (194, y + 10)], PAL["gold_mid"], 1.2)

    # 圆形腰饰
    ellipse(img, 160, y + 6, 9.5, 9.5, fill=PAL["ivory"], line=PAL["gold_mid"], lw=2.0)
    ellipse(img, 160, y + 6, 5.6, 5.6, fill=PAL["iris"], line=PAL["line"], lw=1.2)
    # 腰饰内的小纹样（素材上的水纹/鲸形，简化为双弧）
    stroke(img, bez((156, y + 7), (158, y + 3), (162, y + 3), (164, y + 6), 12), "#EDE6FF", 1.2)

    # 蝴蝶结（她左侧腰际）
    bx, by = 181, y + 3
    for sgn in (-1, 1):
        poly(img, chain((bx, by), [
            ((bx + sgn * 8, by - 7), (bx + sgn * 14, by - 1), (bx + sgn * 12, by + 4)),
            ((bx + sgn * 8, by + 7), (bx + sgn * 3, by + 4), (bx, by)),
        ]), fill=PAL["ribbon"], line=PAL["line"], lw=1.5)
    ellipse(img, bx, by, 3.4, 3.4, fill=PAL["ribbon_dark"], line=PAL["line"], lw=1.1)
    stroke(img, [(bx + 2, by + 4), (bx + 7, by + 24)], PAL["ribbon"], 2.8)
    stroke(img, [(bx - 2, by + 4), (bx - 6, by + 22)], PAL["ribbon"], 2.4)
    tassel(img, bx + 7, by + 24, length=11, color=PAL["ribbon"])


def _legs(img, p):
    phase = p.get("leg_phase", 0.0)
    for sgn, off in ((-1, phase), (1, -phase)):
        cx = 160 + sgn * 12 + off * 6
        lift = max(0.0, off) * 4
        rrect(img, cx - 6, 264 - lift, cx + 6, 284 - lift, 6,
              fill=PAL["skin"], line=PAL["line"], lw=1.8)
        # 紫色高跟
        ellipse(img, cx + sgn * 1, 287 - lift, 9, 5.6,
                fill="#544A9E", line=PAL["line"], lw=1.7)
        rrect(img, cx - 1.5, 289 - lift, cx + 1.5, 294 - lift, 1.2,
              fill="#3F3778", line=PAL["line"], lw=1.0)
        ellipse(img, cx - 3, 284.5 - lift, 2.0, 1.6, fill=PAL["gold"])


def _arms(img, p):
    """喇叭形宽袖 + 袖口金边 + 露出的手；返回左右手坐标供折扇定位。"""
    hands = {}
    for sgn, key in ((-1, "arm_l"), (1, "arm_r")):
        ang = math.radians(p.get(key, 12.0))
        sx, sy = 160 + sgn * 30, 192
        L = 50
        hx = sx + sgn * math.sin(ang) * L
        hy = sy + math.cos(ang) * L
        poly(img, [
            (sx - 11, sy - 4), (sx + 11, sy - 4),
            (hx + sgn * 8, hy - 2), (hx + sgn * 13, hy + 7),
            (hx - sgn * 12, hy + 7), (hx - sgn * 8, hy - 2),
        ], fill=PAL["cloak"], line=PAL["line"], lw=2.0)
        # 袖内折光
        poly(img, [(sx + sgn * 2, sy), (sx + sgn * 9, sy),
                   (hx + sgn * 11, hy + 5), (hx + sgn * 4, hy + 5)],
             fill=PAL["cloak_mid"])
        # 袖口金边
        stroke(img, [(hx - sgn * 12, hy + 7), (hx + sgn * 13, hy + 6)], PAL["gold_mid"], 2.2)
        # 手
        ellipse(img, hx, hy + 10, 5.4, 5.0, fill=PAL["skin"], line=PAL["line"], lw=1.6)
        hands[key] = (hx, hy + 10)
    return hands


def _fan(img, hand, angle=0.0):
    """折扇：扇形 + 金骨架 + 花纹。"""
    if hand is None:
        return
    px, py = hand
    r = 26.0
    a0, a1 = math.radians(-152 + angle), math.radians(-30 + angle)
    arc = [(px + math.cos(a0 + (a1 - a0) * i / 24) * r,
            py + math.sin(a0 + (a1 - a0) * i / 24) * r) for i in range(25)]
    poly(img, [(px, py)] + arc, fill="#6A5FC4", line=PAL["line"], lw=2.0)
    # 内圈
    inner = [(px + (x - px) * 0.55, py + (y - py) * 0.55) for x, y in arc]
    poly(img, [(px, py)] + inner, fill="#7E74D6")
    # 扇骨
    for i in range(7):
        a = a0 + (a1 - a0) * i / 6
        stroke(img, [(px, py), (px + math.cos(a) * r, py + math.sin(a) * r)],
               PAL["gold_mid"], 1.4)
    # 外弧金边
    stroke(img, arc + [arc[0]], PAL["gold"], 2.0)
    # 花纹点缀
    for t, s in ((0.22, 3.0), (0.45, 2.4), (0.68, 3.2)):
        a = a0 + (a1 - a0) * t
        cx_, cy_ = px + math.cos(a) * r * 0.78, py + math.sin(a) * r * 0.78
        poly(img, star_pts(cx_, cy_, s, n=5, rot=a), fill="#E8E2FF")
    # 扇柄
    stroke(img, [(px, py + 2), (px + 2, py + 12)], PAL["gold_deep"], 2.2)
    ellipse(img, px + 2, py + 13, 2.6, 2.6, fill=PAL["iris"], line=PAL["line"], lw=1.0)


def _pouch(img, hand):
    """右手提的小荷包（素材里她另一只手拎着的白色小包）。"""
    if hand is None:
        return
    px, py = hand
    # 提环
    stroke(img, bez((px - 1, py - 1), (px - 6, py + 6), (px - 4, py + 12), (px + 2, py + 12), 14),
           PAL["gold_deep"], 1.6)
    # 袋身
    ellipse(img, px + 3, py + 22, 13.0, 11.5, fill="#FBF7FB", line=PAL["line"], lw=1.8)
    stroke(img, [(px - 8, py + 16), (px + 14, py + 16)], PAL["gold_mid"], 1.3)
    ellipse(img, px + 3, py + 23, 6.0, 6.0, fill=PAL["iris"], line=PAL["gold_mid"], lw=1.3)
    ellipse(img, px + 1.4, py + 21.4, 1.6, 1.6, fill=PAL["hair_shine"])
    # 结口 + 流苏
    poly(img, [(px - 5, py + 11), (px + 11, py + 11), (px + 3, py + 15)],
         fill=PAL["ribbon"], line=PAL["line"], lw=1.0)
    tassel(img, px + 3, py + 33, length=10, color=PAL["ribbon"])


def _ground_shadow(img, alpha=50):
    sh = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    ellipse(sh, 160, GROUND_Y - 3, 54, 8.5, fill=(38, 26, 62, alpha))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4.2 * SS)))


def _extras(img, p):
    for e in p.get("extras", []):
        kind = e.get("kind")
        if kind == "heart":
            a = int(e.get("alpha", 235))
            poly(img, heart_pts(e["x"], e["y"], e["s"]), fill=(255, 138, 174, a))
            poly(img, heart_pts(e["x"] - e["s"] * 0.3, e["y"] - e["s"] * 0.3, e["s"] * 0.3),
                 fill=(255, 255, 255, a))
        elif kind == "zzz":
            s = e["s"]
            for i in range(3):
                x = e["x"] + i * s * 1.4
                y = e["y"] - i * s * 1.2
                ImageDraw.Draw(img, "RGBA").line(
                    _s([(x, y), (x + s, y), (x, y + s), (x + s, y + s)]),
                    fill=(150, 140, 220, 220), width=max(1, int(2.2 * SS)), joint="curve")
        elif kind == "star":
            poly(img, star_pts(e["x"], e["y"], e["s"], rot=e.get("rot", 0.0)),
                 fill=(255, 244, 205, int(e.get("alpha", 230))))


def _apply_squash(img, s):
    if abs(s) < 0.01:
        return img
    sy = 1.0 - 0.10 * s
    sx = 1.0 + 0.07 * s
    nw, nh = int(CW * sx), int(CH * sy)
    out = img.resize((max(1, nw), max(1, nh)), Image.LANCZOS)
    canvas = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    canvas.alpha_composite(out, (int((CW - nw) / 2), int(CH - nh - 5 * SS)))
    return canvas


# --------------------------------------------------------------------------- #
def DEFAULTS(**over):
    d = dict(breath=0.0, head_tilt=0.0, eye_open=1.0, eye_dir=0.0,
             arm_l=14.0, arm_r=14.0, leg_phase=0.0, mouth="smile",
             hair_sway=0.0, hem_dy=0.0, squash=0.0, extras=(), fan_angle=0.0)
    d.update(over)
    return d


def render(params=None) -> Image.Image:
    p = DEFAULTS(**(params or {}))
    img = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    br = p["breath"]

    _ground_shadow(img)

    body = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    if ART_HEAD:
        # Q 版：下半身整体收窄，形成“头大身小”
        narrow = body.resize((int(CW * 0.82), CH), Image.LANCZOS)
        body = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
        body.alpha_composite(narrow, ((CW - narrow.width) // 2, 0))
    else:
        body.alpha_composite(_back_hair_layer(p["hair_sway"]))
    _neck(body)
    _legs(body, p)
    _dress(body, p)
    _cloak(body, p)
    _sash(body, p)
    hands = _arms(body, p)

    if abs(br) > 0.01:
        body = body.transform((CW, CH), Image.AFFINE, (1, 0, 0, 0, 1, -br * 1.5 * SS),
                              resample=Image.BICUBIC)
    img.alpha_composite(body)

    head = _head_layer(p)
    if abs(br) > 0.01:
        head = head.transform((CW, CH), Image.AFFINE, (1, 0, 0, 0, 1, -br * 2.4 * SS),
                              resample=Image.BICUBIC)
    img.alpha_composite(head)

    if p.get("show_fan", True):
        _fan(img, (hands["arm_l"][0] - 5, hands["arm_l"][1] - 4),
             p.get("fan_angle", -16.0))

    _extras(img, p)
    return _apply_squash(img, p["squash"])
