# -*- coding: utf-8 -*-
"""自定义高清右键菜单（支持 Windows HiDPI 缩放 + Win32 UpdateLayeredWindow）。"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from PIL import Image, ImageDraw, ImageFilter

from .layered_win import LayeredSurface, _load_cjk_font, get_dpi_scale


class LayeredContextMenu:
    """无边框逐像素 Alpha 圆角右键菜单（自动适配系统 DPI）。"""

    def __init__(self, parent: tk.Tk):
        self.parent = parent
        self.s = get_dpi_scale(parent)
        self.win = tk.Toplevel(parent)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.withdraw()
        self.surface = LayeredSurface(self.win, click_through=False)

        self._items: list[dict] = []
        self._hover_idx: int = -1
        self._hover_sub: int = -1
        self._visible = False
        self._pad = int(round(12 * self.s))
        self._w = int(round(220 * self.s))
        self._h = int(round(120 * self.s))
        self._row_rects: list[tuple[int, int, int, int]] = []
        self._size_rects: list[tuple[int, int, int, int]] = []

        self._font = _load_cjk_font(max(14, int(round(14 * self.s))))
        self._font_sm = _load_cjk_font(max(12, int(round(12 * self.s))))

        self.win.bind("<Motion>", self._on_motion)
        self.win.bind("<Leave>", self._on_leave)
        self.win.bind("<ButtonRelease-1>", self._on_click)
        self.win.bind("<FocusOut>", lambda e: self.hide())
        self.win.bind("<Escape>", lambda e: self.hide())

    def popup(self, x: int, y: int, items: list[dict]):
        self._items = items
        self._hover_idx = -1
        self._hover_sub = -1
        self._compute_layout()

        sw, sh = self.parent.winfo_screenwidth(), self.parent.winfo_screenheight()
        px = max(4, min(x - self._pad, sw - self._w - 4))
        py = max(4, min(y - self._pad, sh - self._h - 4))

        self.win.geometry(f"{self._w}x{self._h}+{px}+{py}")
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        self._visible = True
        self._redraw(px, py)

    def hide(self):
        if not self._visible:
            return
        self._visible = False
        try:
            self.win.withdraw()
        except tk.TclError:
            pass

    def close(self):
        self.hide()
        self.surface.close()

    def _compute_layout(self):
        s = self.s
        pad = self._pad
        inner_w = int(round(204 * s))
        y = pad + int(round(36 * s))
        row_h = int(round(32 * s))
        row_step = int(round(34 * s))
        sep_h = int(round(10 * s))
        mx = int(round(8 * s))

        self._row_rects = []
        self._size_rects = []
        for it in self._items:
            kind = it.get("kind", "action")
            if kind == "sep":
                self._row_rects.append((0, y, 0, y + sep_h))
                y += sep_h
            elif kind == "sizes":
                r = (pad + mx, y, pad + inner_w - mx, y + row_h + int(2 * s))
                self._row_rects.append(r)
                bx0 = pad + int(round(64 * s))
                bw = (pad + inner_w - int(round(12 * s)) - bx0) // 3
                gap = int(round(4 * s))
                for i in range(3):
                    self._size_rects.append((bx0 + i * bw, y + int(4 * s), bx0 + (i + 1) * bw - gap, y + row_h - int(2 * s)))
                y += row_step + int(2 * s)
            else:
                self._row_rects.append((pad + mx, y, pad + inner_w - mx, y + row_h))
                y += row_step
        self._w = inner_w + pad * 2
        self._h = y + int(round(8 * s)) + pad

    def _redraw(self, px: int | None = None, py: int | None = None):
        s = self.s
        W, H = self._w, self._h
        pad = self._pad
        rad = int(round(12 * s))
        bw = max(1, int(round(1.5 * s)))

        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        sd.rounded_rectangle(
            (pad, pad + int(3 * s), W - pad, H - pad + int(3 * s)),
            radius=rad, fill=(6, 4, 16, 170),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(4.0 * s))

        card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle(
            (pad, pad, W - pad, H - pad),
            radius=rad,
            fill=(22, 18, 44, 252),
            outline=(232, 204, 152, 220),
            width=bw,
        )

        # 标题栏
        cd.text((pad + int(14 * s), pad + int(10 * s)), "CuteQwen · 2.5D", font=self._font_sm, fill=(232, 204, 152, 240))
        cd.line([(pad + int(12 * s), pad + int(31 * s)), (W - pad - int(12 * s), pad + int(31 * s))],
                fill=(255, 255, 255, 42), width=max(1, int(s * 0.8)))

        for idx, it in enumerate(self._items):
            kind = it.get("kind", "action")
            x0, y0, x1, y1 = self._row_rects[idx]
            if kind == "sep":
                ym = (y0 + y1) // 2
                cd.line([(pad + int(14 * s), ym), (W - pad - int(14 * s), ym)],
                        fill=(255, 255, 255, 36), width=max(1, int(s * 0.8)))
                continue

            if kind == "sizes":
                cd.text((pad + int(14 * s), y0 + int(7 * s)), "大小", font=self._font, fill=(235, 232, 250, 255))
                active_size = it.get("active", "中")
                labels = it.get("options", ["小", "中", "大"])
                for si, lbl in enumerate(labels):
                    sx0, sy0, sx1, sy1 = self._size_rects[si]
                    is_act = lbl == active_size
                    is_hov = self._hover_sub == si
                    bg = (122, 100, 225, 245) if is_act else ((82, 68, 158, 220) if is_hov else (44, 37, 82, 220))
                    outline = (232, 204, 152, 230) if is_act else None
                    cd.rounded_rectangle((sx0, sy0, sx1, sy1), radius=int(7 * s), fill=bg, outline=outline, width=bw)
                    tb = cd.textbbox((0, 0), lbl, font=self._font_sm)
                    tw, th = tb[2] - tb[0], tb[3] - tb[1]
                    cd.text(((sx0 + sx1 - tw) // 2, (sy0 + sy1 - th) // 2 - int(1 * s)), lbl,
                            font=self._font_sm, fill=(255, 255, 255, 255))
                continue

            if idx == self._hover_idx:
                cd.rounded_rectangle((x0, y0, x1, y1), radius=int(8 * s), fill=(112, 92, 212, 220))

            label = it["label"]
            danger = it.get("danger", False)
            txt_col = (255, 165, 175, 255) if danger else (252, 250, 255, 255)
            cd.text((x0 + int(10 * s), y0 + int(6 * s)), label, font=self._font, fill=txt_col)

            if kind == "toggle":
                checked = bool(it.get("checked", False))
                badge = "开" if checked else "关"
                bcol = (140, 238, 188, 255) if checked else (165, 160, 195, 230)
                cd.text((x1 - int(26 * s), y0 + int(7 * s)), badge, font=self._font_sm, fill=bcol)
            elif it.get("hint"):
                hint = it["hint"]
                hw = cd.textbbox((0, 0), hint, font=self._font_sm)[2]
                cd.text((x1 - hw - int(10 * s), y0 + int(7 * s)), hint, font=self._font_sm, fill=(195, 190, 225, 230))

        img = Image.alpha_composite(shadow, card)
        self.surface.update(img, px, py)

    def _hit_test(self, mx: int, my: int) -> tuple[int, int]:
        for idx, it in enumerate(self._items):
            kind = it.get("kind", "action")
            if kind == "sep":
                continue
            x0, y0, x1, y1 = self._row_rects[idx]
            if x0 <= mx <= x1 and y0 <= my <= y1:
                if kind == "sizes":
                    for si, (sx0, sy0, sx1, sy1) in enumerate(self._size_rects):
                        if sx0 <= mx <= sx1 and sy0 <= my <= sy1:
                            return idx, si
                    return idx, -1
                return idx, -1
        return -1, -1

    def _on_motion(self, e):
        if not self._visible:
            return
        idx, sub = self._hit_test(e.x, e.y)
        if idx != self._hover_idx or sub != self._hover_sub:
            self._hover_idx = idx
            self._hover_sub = sub
            self._redraw()

    def _on_leave(self, e):
        if not self._visible:
            return
        if self._hover_idx != -1 or self._hover_sub != -1:
            self._hover_idx = -1
            self._hover_sub = -1
            self._redraw()

    def _on_click(self, e):
        if not self._visible:
            return
        idx, sub = self._hit_test(e.x, e.y)
        if idx < 0:
            self.hide()
            return
        it = self._items[idx]
        kind = it.get("kind", "action")
        if kind == "sizes":
            if 0 <= sub < len(it.get("options", [])):
                lbl = it["options"][sub]
                cb: Callable[[str], None] | None = it.get("command")
                self.hide()
                if cb:
                    cb(lbl)
            return
        cb0 = it.get("command")
        self.hide()
        if cb0:
            cb0()
