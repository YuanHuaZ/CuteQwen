# -*- coding: utf-8 -*-
"""自定义专注番茄钟时间弹窗（暗紫磨砂风，支持 HiDPI 与快捷预设）。"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from .layered_win import get_dpi_scale, get_hwnd, set_topmost


class FocusTimerDialog:
    """支持预设（15/25/45/60分）和自定义分钟数输入。"""

    def __init__(self, parent: tk.Tk, default_minutes: int, on_start: Callable[[int], None]):
        self.parent = parent
        self.default_minutes = max(1, min(240, int(default_minutes)))
        self.on_start = on_start
        self.s = get_dpi_scale(parent)
        self.win: tk.Toplevel | None = None

    def show(self, anchor_x: int, anchor_y: int):
        if self.win is not None:
            try:
                self.win.deiconify()
                self.win.lift()
                self.win.focus_force()
                return
            except tk.TclError:
                self.win = None

        s = self.s
        w = int(round(256 * s))
        h = int(round(172 * s))
        sw, sh = self.parent.winfo_screenwidth(), self.parent.winfo_screenheight()
        px = max(12, min(anchor_x - w - int(12 * s), sw - w - 12))
        if px < 20:
            px = min(sw - w - 12, anchor_x + int(40 * s))
        py = max(12, min(anchor_y, sh - h - 20))

        win = tk.Toplevel(self.parent)
        win.overrideredirect(True)
        win.configure(bg="#18132E", highlightbackground="#E8CC98", highlightthickness=max(1, int(round(1.5 * s))))
        win.geometry(f"{w}x{h}+{px}+{py}")
        set_topmost(get_hwnd(win), True)
        self.win = win

        f_title = ("Microsoft YaHei UI", 11, "bold")
        f_body = ("Microsoft YaHei UI", 10)
        f_sm = ("Microsoft YaHei UI", 9)

        hdr = tk.Frame(win, bg="#221B42", height=int(32 * s))
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        lbl = tk.Label(hdr, text="✦ 自定义专注时长", fg="#E8CC98", bg="#221B42", font=f_title)
        lbl.pack(side="left", padx=int(10 * s))
        tk.Button(
            hdr, text="✕", fg="#D8D2F0", bg="#221B42", activeforeground="#FFFFFF",
            activebackground="#483B7A", bd=0, font=f_body, command=self.close, cursor="hand2",
        ).pack(side="right", padx=int(8 * s))

        # 快捷预设按钮
        pre_fr = tk.Frame(win, bg="#18132E")
        pre_fr.pack(fill="x", padx=int(10 * s), pady=(int(10 * s), int(6 * s)))
        for mins in (15, 25, 45, 60):
            tk.Button(
                pre_fr, text=f"{mins}分", fg="#F4F1FF", bg="#2A2350", activeforeground="#FFFFFF",
                activebackground="#6D58C8", bd=0, font=f_sm, padx=int(7 * s), pady=int(4 * s),
                command=lambda m=mins: self._pick(m), cursor="hand2",
            ).pack(side="left", expand=True, padx=int(2 * s))

        # 自定义输入行
        inp_fr = tk.Frame(win, bg="#18132E")
        inp_fr.pack(fill="x", padx=int(12 * s), pady=(int(8 * s), int(6 * s)))
        tk.Label(inp_fr, text="分钟：", fg="#D8D2F0", bg="#18132E", font=f_body).pack(side="left")
        self._var = tk.StringVar(value=str(self.default_minutes))
        entry = tk.Entry(
            inp_fr, textvariable=self._var, bg="#262048", fg="#F8F6FF",
            insertbackground="#E8CC98", relief="flat", font=f_body, width=6, justify="center",
        )
        entry.pack(side="left", ipady=int(3 * s), padx=(int(4 * s), int(8 * s)))
        entry.bind("<Return>", lambda e: self._confirm())
        entry.select_range(0, "end")

        tk.Button(
            inp_fr, text="开始专注", fg="#FFFFFF", bg="#6D58C8", activeforeground="#FFFFFF",
            activebackground="#8470DF", bd=0, font=f_sm, padx=int(12 * s), pady=int(5 * s),
            command=self._confirm, cursor="hand2",
        ).pack(side="right")

        tk.Label(win, text="范围 1 ~ 240 分钟（回车开始）", fg="#9E96C2", bg="#18132E", font=f_sm).pack(pady=(int(2 * s), 0))
        entry.focus_set()

    def _pick(self, mins: int):
        self._var.set(str(mins))
        self._confirm()

    def _confirm(self):
        try:
            mins = int(self._var.get().strip())
        except Exception:
            mins = self.default_minutes
        mins = max(1, min(240, mins))
        self.default_minutes = mins
        self.close()
        self.on_start(mins)

    def close(self):
        if self.win is not None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None
