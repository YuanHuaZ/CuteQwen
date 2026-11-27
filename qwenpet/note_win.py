# -*- coding: utf-8 -*-
"""快捷桌面便签浮窗（与紫罗兰少女配色统一，支持 HiDPI）。"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from .layered_win import get_dpi_scale, get_hwnd, set_topmost


class StickyNoteWindow:
    """简洁的暗紫磨砂风快捷便签/待办窗。"""

    def __init__(
        self,
        parent: tk.Tk,
        notes: list[str],
        on_save: Callable[[list[str]], None],
        on_remind: Callable[[str], None],
    ):
        self.parent = parent
        self.notes = list(notes)
        self.on_save = on_save
        self.on_remind = on_remind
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
        w = int(round(270 * s))
        h = int(round(300 * s))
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

        # 标题栏（支持拖动）
        hdr = tk.Frame(win, bg="#221B42", height=int(34 * s))
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        lbl = tk.Label(hdr, text="✦ 快捷便签", fg="#E8CC98", bg="#221B42", font=f_title)
        lbl.pack(side="left", padx=int(10 * s))
        btn_close = tk.Button(
            hdr, text="✕", fg="#D8D2F0", bg="#221B42", activeforeground="#FFFFFF",
            activebackground="#483B7A", bd=0, font=f_body, command=self.close, cursor="hand2",
        )
        btn_close.pack(side="right", padx=int(8 * s))

        drag_pos = [0, 0]

        def _start_drag(e):
            drag_pos[0], drag_pos[1] = e.x_root - win.winfo_x(), e.y_root - win.winfo_y()

        def _do_drag(e):
            win.geometry(f"+{e.x_root - drag_pos[0]}+{e.y_root - drag_pos[1]}")

        for wgt in (hdr, lbl):
            wgt.bind("<ButtonPress-1>", _start_drag)
            wgt.bind("<B1-Motion>", _do_drag)

        # 输入栏
        inp_fr = tk.Frame(win, bg="#18132E")
        inp_fr.pack(fill="x", padx=int(10 * s), pady=(int(10 * s), int(6 * s)))
        self._entry = tk.Entry(
            inp_fr, bg="#262048", fg="#F8F6FF", insertbackground="#E8CC98",
            relief="flat", font=f_body,
        )
        self._entry.pack(side="left", fill="x", expand=True, ipady=int(4 * s), padx=(0, int(6 * s)))
        self._entry.bind("<Return>", lambda e: self._add_note())
        btn_add = tk.Button(
            inp_fr, text="记下", fg="#FFFFFF", bg="#6D58C8", activeforeground="#FFFFFF",
            activebackground="#8470DF", bd=0, font=f_sm, padx=int(10 * s), pady=int(4 * s),
            command=self._add_note, cursor="hand2",
        )
        btn_add.pack(side="right")

        # 便签列表区
        self._list_frame = tk.Frame(win, bg="#18132E")
        self._list_frame.pack(fill="both", expand=True, padx=int(10 * s), pady=(int(4 * s), int(10 * s)))
        self._render_list(f_body, f_sm)
        self._entry.focus_set()

    def _render_list(self, f_body, f_sm):
        if self.win is None:
            return
        for ch in self._list_frame.winfo_children():
            ch.destroy()
        s = self.s
        if not self.notes:
            tk.Label(
                self._list_frame, text="还没有便签，在上面写一条吧～\n点便签可以让千问冒泡提醒你",
                fg="#9E96C2", bg="#18132E", font=f_sm, justify="center",
            ).pack(expand=True)
            return

        for idx, text in enumerate(self.notes[:7]):
            row = tk.Frame(self._list_frame, bg="#231D42")
            row.pack(fill="x", pady=int(3 * s))
            lbl = tk.Label(
                row, text=f"• {text}", fg="#F4F1FF", bg="#231D42", font=f_body,
                anchor="w", padx=int(8 * s), pady=int(5 * s), cursor="hand2",
            )
            lbl.pack(side="left", fill="x", expand=True)
            lbl.bind("<Button-1>", lambda e, t=text: self._remind(t))
            btn_del = tk.Button(
                row, text="×", fg="#E69AA8", bg="#231D42", activeforeground="#FFFFFF",
                activebackground="#5A3352", bd=0, font=f_body, padx=int(6 * s),
                command=lambda i=idx: self._del_note(i), cursor="hand2",
            )
            btn_del.pack(side="right")

    def _add_note(self):
        txt = self._entry.get().strip()
        if not txt:
            return
        self.notes.insert(0, txt)
        self.notes = self.notes[:12]
        self._entry.delete(0, "end")
        self.on_save(self.notes)
        self._render_list(("Microsoft YaHei UI", 10), ("Microsoft YaHei UI", 9))

    def _del_note(self, idx: int):
        if 0 <= idx < len(self.notes):
            self.notes.pop(idx)
            self.on_save(self.notes)
            self._render_list(("Microsoft YaHei UI", 10), ("Microsoft YaHei UI", 9))

    def _remind(self, text: str):
        self.on_remind(text)

    def close(self):
        if self.win is not None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None
