# -*- coding: utf-8 -*-
"""Windows 逐像素 Alpha 分层窗口工具（UpdateLayeredWindow + 预乘 BGRA）。

彻底替代 tkinter 的 `-transparentcolor`（1-bit 色键透明），实现：
  * 零锯齿、零紫边/白边抗锯齿透明
  * 柔和半透明地面投影与气泡阴影
  * 缓存 DIBSection，每帧仅一次 memmove + UpdateLayeredWindow（< 0.5ms）
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import tkinter as tk

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
DIB_RGB_COLORS = 0
BI_RGB = 0


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


# 显式声明 64-bit 指针参数类型，防止 ctypes 默认 c_int 截断指针
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]

user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND, wintypes.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE),
    wintypes.HDC, ctypes.POINTER(POINT), wintypes.COLORREF,
    ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD,
]
user32.UpdateLayeredWindow.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL

HWND_TOPMOST = wintypes.HWND(-1)
HWND_NOTOPMOST = wintypes.HWND(-2)
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010


def set_topmost(hwnd: int, enabled: bool):
    z = HWND_TOPMOST if enabled else HWND_NOTOPMOST
    user32.SetWindowPos(hwnd, z, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


def get_hwnd(win: tk.Misc) -> int:
    win.update_idletasks()
    parent = user32.GetParent(win.winfo_id())
    return parent if parent else win.winfo_id()


def get_dpi_scale(win: tk.Misc) -> float:
    try:
        return max(1.0, min(3.0, float(win.winfo_fpixels("1i")) / 96.0))
    except Exception:
        return 1.0


class LayeredSurface:
    """将 PIL RGBA 图像高速绘制到无边框分层窗口上。"""

    def __init__(self, win: tk.Misc, click_through: bool = False):
        self.win = win
        self.hwnd = get_hwnd(win)
        ex = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        ex |= WS_EX_LAYERED | WS_EX_TOOLWINDOW
        if click_through:
            ex |= WS_EX_TRANSPARENT
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex)

        self._w = 0
        self._h = 0
        self._mem_dc = None
        self._hbmp = None
        self._old_bmp = None
        self._bits = ctypes.c_void_p()

    def _ensure_dib(self, w: int, h: int):
        if w == self._w and h == self._h and self._mem_dc is not None:
            return
        self.close()
        screen_dc = user32.GetDC(0)
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB

        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(screen_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        old_bmp = gdi32.SelectObject(mem_dc, hbmp)
        user32.ReleaseDC(0, screen_dc)

        self._w = w
        self._h = h
        self._mem_dc = mem_dc
        self._hbmp = hbmp
        self._old_bmp = old_bmp
        self._bits = bits

    def update(self, img: Image.Image, x: int | None = None, y: int | None = None, master_alpha: int = 255):
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        w, h = img.size
        self._ensure_dib(w, h)

        # 转为预乘 BGRA
        arr = np.asarray(img, dtype=np.uint16)
        a = arr[:, :, 3:4]
        bgra = np.empty((h, w, 4), dtype=np.uint8)
        bgra[:, :, 0] = (arr[:, :, 2] * a[:, :, 0]) // 255
        bgra[:, :, 1] = (arr[:, :, 1] * a[:, :, 0]) // 255
        bgra[:, :, 2] = (arr[:, :, 0] * a[:, :, 0]) // 255
        bgra[:, :, 3] = arr[:, :, 3].astype(np.uint8)

        ctypes.memmove(self._bits, bgra.tobytes(), w * h * 4)

        screen_dc = user32.GetDC(0)
        pt_src = POINT(0, 0)
        sz = SIZE(w, h)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, max(0, min(255, master_alpha)), AC_SRC_ALPHA)

        if x is not None and y is not None:
            pt_dst = POINT(int(x), int(y))
            user32.UpdateLayeredWindow(
                self.hwnd, screen_dc, ctypes.byref(pt_dst), ctypes.byref(sz),
                self._mem_dc, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA,
            )
        else:
            user32.UpdateLayeredWindow(
                self.hwnd, screen_dc, None, ctypes.byref(sz),
                self._mem_dc, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA,
            )
        user32.ReleaseDC(0, screen_dc)

    def close(self):
        if self._mem_dc is not None:
            if self._old_bmp is not None:
                gdi32.SelectObject(self._mem_dc, self._old_bmp)
            if self._hbmp is not None:
                gdi32.DeleteObject(self._hbmp)
            gdi32.DeleteDC(self._mem_dc)
        self._mem_dc = None
        self._hbmp = None
        self._old_bmp = None
        self._w = 0
        self._h = 0


def _load_cjk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def render_speech_bubble(text: str, dpi_scale: float = 1.0, max_w: int = 240) -> Image.Image:
    """绘制与紫罗兰少女配色呼应的高清圆角气泡（支持 HiDPI）。"""
    s = dpi_scale
    font = _load_cjk_font(max(13, int(round(14 * s))))
    max_w_px = int(round(max_w * s))
    pad_x = int(round(14 * s))
    pad_y = int(round(9 * s))
    line_h = int(round(20 * s))
    dummy = Image.new("RGBA", (10, 10))
    d0 = ImageDraw.Draw(dummy)

    # 自动换行
    lines: list[str] = []
    cur = ""
    for ch in text:
        test = cur + ch
        bbox = d0.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] > max_w_px - pad_x * 2 and cur:
            lines.append(cur)
            cur = ch
        else:
            cur = test
    if cur:
        lines.append(cur)

    tw = max((d0.textbbox((0, 0), ln, font=font)[2] for ln in lines), default=int(40 * s))
    bw = max(int(64 * s), tw + pad_x * 2)
    bh = len(lines) * line_h + pad_y * 2

    pad = int(round(10 * s))
    tail_h = int(round(8 * s))
    radius = int(round(13 * s))
    border_w = max(1, int(round(1.5 * s)))
    W = bw + pad * 2
    H = bh + pad * 2 + tail_h

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle(
        (pad, pad + int(2 * s), pad + bw, pad + bh + int(2 * s)),
        radius=radius, fill=(10, 8, 24, 130),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(3.5 * s))

    card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle(
        (pad, pad, pad + bw, pad + bh),
        radius=radius,
        fill=(24, 19, 48, 248),
        outline=(232, 204, 152, 225),
        width=border_w,
    )
    tx = W // 2
    ty = pad + bh
    tw_half = int(round(7 * s))
    cd.polygon([(tx - tw_half, ty - 1), (tx + tw_half, ty - 1), (tx, ty + tail_h)], fill=(24, 19, 48, 248))
    cd.line([(tx - tw_half, ty), (tx, ty + tail_h), (tx + tw_half, ty)], fill=(232, 204, 152, 225), width=border_w)

    ty_text = pad + pad_y
    for ln in lines:
        cd.text((pad + pad_x, ty_text), ln, font=font, fill=(252, 250, 255, 255))
        ty_text += line_h

    return Image.alpha_composite(shadow, card)
