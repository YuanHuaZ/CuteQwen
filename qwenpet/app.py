# -*- coding: utf-8 -*-
"""CuteQwen 伪 3D 桌宠主程序（Windows / Win32 分层窗口 + 2.5D 实时渲染）。

运行：
    python -m qwenpet.app
或双击仓库根目录的「启动桌宠.bat」。
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import random
import sys
import time
import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageDraw

from .effects import ParticleSystem
from .layered_win import LayeredSurface, _load_cjk_font, get_dpi_scale, render_speech_bubble, set_topmost
from .menu_win import LayeredContextMenu
from .note_win import StickyNoteWindow
from .renderer3d import True3DRenderer
from .sysinfo import AudioPeakMonitor, SystemMonitor, get_win_sys_status
from .timer_win import FocusTimerDialog

if getattr(sys, "frozen", False):
    ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config.json")

SIZES = {"小": 240, "中": 320, "大": 420}
DEFAULT_SIZE = "中"

LINES = [
    "今天也要好好写代码呀～",
    "转个圈给你看，正面侧面背面都好看吧？",
    "滚轮滑一下我可以 360° 转身哦～",
    "这里的光有点暗，记得护眼。",
    "我在这儿陪你，不吵你。",
    "要不要休息一下？伸个懒腰。",
    "这行 bug 不是我写出来的哦。",
    "喝口水吧，你已经坐很久了。",
    "别熬夜，明天还要继续。",
    "你好呀，我是千问。",
    "刚刚那下点得我有点痒。",
    "把鼠标移到旁边，我会跟着看你哦。",
    "需要我帮你盯着报错信息吗？虽然我也看不懂……",
    "写完这一段就奖励自己一口小蛋糕吧～",
    "帽子上的星星宝石今天也在闪闪发光呢。",
    "拖我去屏幕边缘的话，我会扒着墙偷看你哦。",
    "放首歌听听吧，我还会戴耳机跟着摇呢！",
    "记得把重要灵感记在快捷便签里～",
    "肩膀酸不酸？转转脖子放松一下。",
    "如果卡住了，先去倒杯温水再回来看看，灵感会自己跑出来的。",
    "开启番茄钟的话，我会搬出小书桌陪你一起码字！",
    "紫罗兰花茶的香气，感觉能让思路变清晰呢。",
    "又在悄悄改需求了吗？辛苦啦～",
    "Git 提交之前记得先跑一遍测试哦。",
    "今天的心情也是淡淡的紫罗兰色，温柔又安静。",
    "别一直盯着屏幕啦，眨眨眼睛～",
    "偶尔摸摸我的头，我可是会开心很久的。",
    "风把头发吹乱了……才没有，我随时都很精致！",
]


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def acquire_single_instance() -> bool:
    """同名互斥体，避免重复启动。"""
    try:
        ctypes.windll.kernel32.CreateMutexW(None, False, "CuteQwenDesktopPet")
        return ctypes.windll.kernel32.GetLastError() != 183
    except Exception:
        return True


def _shortest_angle_diff(target: float, current: float) -> float:
    return (target - current + 180.0) % 360.0 - 180.0


class BubbleWindow:
    """独立的逐像素 Alpha 气泡浮窗（点击穿透）。"""

    def __init__(self, parent: tk.Tk):
        self.win = tk.Toplevel(parent)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.withdraw()
        self.dpi_scale = get_dpi_scale(parent)
        self.surface = LayeredSurface(self.win, click_through=True)
        self._hide_job = None
        self._visible = False
        self._w = 0
        self._h = 0

    def show(self, text: str, anchor_cx: int, anchor_top_y: int, duration_ms: int = 3800):
        img = render_speech_bubble(text, dpi_scale=self.dpi_scale)
        self._w, self._h = img.size
        x = max(8, anchor_cx - self._w // 2)
        y = max(8, anchor_top_y - self._h + 8)
        self.win.deiconify()
        self.surface.update(img, x, y)
        set_topmost(self.surface.hwnd, True)
        self._visible = True
        if self._hide_job is not None:
            self.win.after_cancel(self._hide_job)
        self._hide_job = self.win.after(duration_ms, self.hide)

    def move_to(self, anchor_cx: int, anchor_top_y: int):
        if not self._visible:
            return
        x = max(8, anchor_cx - self._w // 2)
        y = max(8, anchor_top_y - self._h + 8)
        self.win.geometry(f"{self._w}x{self._h}+{x}+{y}")

    def hide(self):
        self._visible = False
        self._hide_job = None
        try:
            self.win.withdraw()
        except tk.TclError:
            pass

    def close(self):
        self.surface.close()


class Pet:
    def __init__(self):
        self.cfg = self.load_cfg()
        size_label = self.cfg.get("size", DEFAULT_SIZE)
        self.size_px = SIZES.get(size_label, SIZES[DEFAULT_SIZE])
        self.follow_mouse = bool(self.cfg.get("follow_mouse", True))
        self.topmost = bool(self.cfg.get("topmost", True))
        self.hourly_chime = bool(self.cfg.get("hourly_chime", True))
        self.edge_dock_enabled = bool(self.cfg.get("edge_dock_enabled", True))
        self.auto_walk = bool(self.cfg.get("auto_walk", True))
        self.music_sync = bool(self.cfg.get("music_sync", True))
        self.affection = int(self.cfg.get("affection", 0))
        self.focus_minutes = int(self.cfg.get("focus_minutes", 25))
        self.notes: list[str] = list(self.cfg.get("notes", []))

        self.root = tk.Tk()
        self.root.title("CuteQwen")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", self.topmost)

        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = self.cfg.get("x")
        y = self.cfg.get("y")
        if x is None or y is None:
            x, y = sw - self.size_px - 40, sh - self.size_px - 80
        self.pos_x = float(max(0, min(int(x), sw - self.size_px)))
        self.pos_y = float(max(0, min(int(y), sh - self.size_px)))
        self.root.geometry(f"{self.size_px}x{self.size_px}+{int(self.pos_x)}+{int(self.pos_y)}")

        self.surface = LayeredSurface(self.root, click_through=False)
        set_topmost(self.surface.hwnd, self.topmost)
        self.dpi_scale = get_dpi_scale(self.root)
        self._timer_font = _load_cjk_font(max(12, int(round(12 * self.dpi_scale))))
        self.renderer = True3DRenderer(self.size_px)
        self.particles = ParticleSystem(self.size_px)
        self.bubble = BubbleWindow(self.root)
        self.menu = LayeredContextMenu(self.root)
        self.note_win = StickyNoteWindow(
            self.root, self.notes,
            on_save=self._on_notes_save,
            on_remind=lambda txt: self.say(f"便签提醒：{txt}", 4500),
        )
        self.timer_win = FocusTimerDialog(
            self.root, self.focus_minutes,
            on_start=self.start_focus_timer,
        )
        self.sys_mon = SystemMonitor()
        self.audio_mon = AudioPeakMonitor()

        # 3D 姿态与弹簧物理状态
        self.yaw = 0.0
        self.yaw_target = 0.0
        self.pitch = 0.0
        self.pitch_target = 0.0
        self.roll = 0.0
        self.roll_target = 0.0
        self.hair_sway = 0.0
        self.hair_v = 0.0
        self.stretch = 0.0
        self.stretch_v = 0.0
        self.stretch_target = 0.0
        self.bob = 0.0
        self.blush = 0.0
        self.eye_x = 0.0
        self.eye_y = 0.0
        self.eye_tx = 0.0
        self.eye_ty = 0.0
        self.phase = 0.0

        self.blink_until = 0.0
        self.next_blink = time.time() + random.uniform(2.5, 4.5)
        self._last_t = time.time()

        # 交互与状态机
        self.state = "idle"
        self.state_until = 0.0
        self.walk_vx = 0.0
        self.spin_start_yaw = 0.0
        self.spin_t0 = 0.0
        self.spin_dur = 0.85
        self.dance_t0 = 0.0
        self.dance_base_x = self.pos_x
        self._last_line = ""
        self._curr_pose = "default"
        self._prev_pose = "default"
        self._pose_blend = 1.0
        self.edge_dock: str | None = None
        self.audio_level = 0.0
        self.next_note_fx = 0.0
        self._next_sys_check = time.time() + 20.0
        self._high_cpu_streak = 0
        self._last_bat_warn = 0.0
        self._last_cpu_warn = 0.0
        self.manual_yaw_until = 0.0
        self.last_interact = time.time()
        self.next_auto_action = time.time() + random.uniform(8.0, 15.0)
        self.focus_end = 0.0
        self.next_zzz = 0.0
        self.last_chime_hour = time.localtime().tm_hour
        self.next_break_remind = time.time() + 45 * 60.0
        self._next_topmost_sync = time.time() + 1.5

        self.dragging = False
        self._drag_off = (0, 0)
        self._drag_last_x = 0
        self._drag_vx = 0.0
        self._click_job = None

        self.build_menu()
        self.bind_events()
        self._render_frame(shadow_alpha=1.0)
        self.root.after(28, self.tick)

    # ---------------- 配置 ----------------
    def load_cfg(self) -> dict:
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def save_cfg(self):
        try:
            self.cfg["x"] = int(self.pos_x)
            self.cfg["y"] = int(self.pos_y)
            self.cfg["size"] = self.size_label
            self.cfg["follow_mouse"] = self.follow_mouse
            self.cfg["topmost"] = self.topmost
            self.cfg["hourly_chime"] = self.hourly_chime
            self.cfg["edge_dock_enabled"] = self.edge_dock_enabled
            self.cfg["auto_walk"] = self.auto_walk
            self.cfg["music_sync"] = self.music_sync
            self.cfg["affection"] = self.affection
            self.cfg["focus_minutes"] = self.focus_minutes
            self.cfg["notes"] = self.notes
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    @property
    def size_label(self) -> str:
        for k, v in SIZES.items():
            if v == self.size_px:
                return k
        return DEFAULT_SIZE

    # ---------------- 右键菜单 ----------------
    def build_menu(self):
        pass

    def toggle_follow(self):
        self.follow_mouse = not self.follow_mouse
        self.save_cfg()

    def toggle_topmost(self):
        self.topmost = not self.topmost
        self.root.attributes("-topmost", self.topmost)
        set_topmost(self.surface.hwnd, self.topmost)
        self.save_cfg()
        self.say("已开启始终置顶～" if self.topmost else "已取消始终置顶，不会被遮挡啦", 2200)

    def toggle_chime(self):
        self.hourly_chime = not self.hourly_chime
        self.save_cfg()

    def toggle_edge_dock(self):
        self.edge_dock_enabled = not self.edge_dock_enabled
        if not self.edge_dock_enabled:
            self.edge_dock = None
        self.save_cfg()

    def toggle_auto_walk(self):
        self.auto_walk = not self.auto_walk
        self.save_cfg()

    def toggle_music_sync(self):
        self.music_sync = not self.music_sync
        self.save_cfg()

    def _on_notes_save(self, notes: list[str]):
        self.notes = list(notes)
        self.save_cfg()

    def open_notes(self):
        self.last_interact = time.time()
        self.note_win.show(int(self.pos_x), int(self.pos_y))

    def set_size(self, label: str):
        self.size_px = SIZES[label]
        self.renderer = True3DRenderer(self.size_px)
        self.particles.resize(self.size_px)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.pos_x = max(0.0, min(self.pos_x, float(sw - self.size_px)))
        self.pos_y = max(0.0, min(self.pos_y, float(sh - self.size_px)))
        self.root.geometry(f"{self.size_px}x{self.size_px}+{int(self.pos_x)}+{int(self.pos_y)}")
        self.save_cfg()
        self._render_frame()

    def reset_position(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.pos_x = float(sw - self.size_px - 40)
        self.pos_y = float(sh - self.size_px - 80)
        self.yaw_target = 0.0
        self.save_cfg()

    def about(self):
        self.say("我是 CuteQwen 3D 桌宠！滚轮可以 360° 转我哦～", 4000)

    def quit(self):
        self.save_cfg()
        self.timer_win.close()
        self.note_win.close()
        self.menu.close()
        self.bubble.close()
        self.surface.close()
        self.root.destroy()

    # ---------------- 事件绑定 ----------------
    def bind_events(self):
        self.root.bind("<ButtonPress-1>", self.on_press)
        self.root.bind("<B1-Motion>", self.on_drag)
        self.root.bind("<ButtonRelease-1>", self.on_release)
        self.root.bind("<Button-3>", self.on_menu)
        self.root.bind("<MouseWheel>", self.on_wheel)

    def on_press(self, e):
        self._drag_off = (e.x_root - int(self.pos_x), e.y_root - int(self.pos_y))
        self._drag_last_x = e.x_root
        self._drag_vx = 0.0
        self.last_interact = time.time()
        try:
            self.root.grab_set()
        except tk.TclError:
            pass
        if self.state == "sleep":
            self.wake()

    def on_drag(self, e):
        self.dragging = True
        if self._click_job is not None:
            self.root.after_cancel(self._click_job)
            self._click_job = None
        if self.state != "drag":
            self.set_state("drag")
        dx = e.x_root - self._drag_last_x
        self._drag_last_x = e.x_root
        self._drag_vx = self._drag_vx * 0.65 + dx * 0.35
        self.pos_x = float(e.x_root - self._drag_off[0])
        self.pos_y = float(e.y_root - self._drag_off[1])
        self.bubble.move_to(int(self.pos_x + self.size_px * 0.5), int(self.pos_y + self.size_px * 0.08))

    def on_release(self, e):
        was_drag = self.dragging
        self.dragging = False
        try:
            self.root.grab_release()
        except tk.TclError:
            pass
        if was_drag:
            sw = self.root.winfo_screenwidth()
            if self.edge_dock_enabled and self.pos_x <= 4:
                self.edge_dock = "left"
            elif self.edge_dock_enabled and self.pos_x >= sw - self.size_px - 4:
                self.edge_dock = "right"
            else:
                self.edge_dock = None
            self.stretch_target = -0.35
            self.set_state("land", duration=0.35)
            self.save_cfg()
        else:
            self.on_single_click()

    def _pick_line(self) -> str:
        hr = time.localtime().tm_hour
        if 6 <= hr < 10:
            pool = LINES + ["早安呀～今天也要元气满满！", "早起写代码效率最高啦，记得吃早饭。"]
        elif 11 <= hr < 14:
            pool = LINES + ["快到午饭时间了，别忘了好好吃饭～", "中午小憩一会儿，下午更有精神。"]
        elif 18 <= hr < 22:
            pool = LINES + ["晚上好呀，今天辛苦啦～", "傍晚的光线变柔和了呢。"]
        elif hr >= 23 or hr < 6:
            pool = LINES + ["夜深了，早点休息不要熬夜哦…", "这么晚还在忙吗？注意护眼早点睡～"]
        else:
            pool = LINES
        if self.notes and random.random() < 0.22:
            return f"记得便签：{random.choice(self.notes)}"
        cands = [ln for ln in pool if ln != self._last_line] or pool
        chosen = random.choice(cands)
        self._last_line = chosen
        return chosen

    def on_single_click(self):
        self._click_job = None
        if self.state == "sleep":
            self.wake()
            return
        self.stretch_target = 0.25
        self.say(self._pick_line())

    def on_double_click(self, e):
        if self._click_job is not None:
            self.root.after_cancel(self._click_job)
            self._click_job = None
        self.pet_head()

    def on_wheel(self, e):
        self.last_interact = time.time()
        if self.state == "sleep":
            self.wake()
        step = 24.0 if e.delta > 0 else -24.0
        self.yaw_target = ((self.yaw_target + step + 180.0) % 360.0) - 180.0
        self.manual_yaw_until = time.time() + 3.2

    def on_menu(self, e):
        self.last_interact = time.time()
        sleep_item = (
            {"label": "叫醒", "command": self.wake}
            if self.state == "sleep"
            else {"label": "睡觉", "command": self.go_sleep}
        )
        if self.focus_end > time.time():
            rem = int(self.focus_end - time.time())
            timer_hint = f"{rem // 60:02d}:{rem % 60:02d}"
            timer_label = "取消专注计时"
        else:
            timer_hint = f"{self.focus_minutes}分"
            timer_label = "开启专注番茄钟"
        note_hint = f"{len(self.notes)}条" if self.notes else None
        items = [
            {"label": "转个圈", "hint": "360°", "command": self.do_spin},
            {"label": "跳支舞", "command": self.do_dance},
            {"label": "摸摸头", "command": self.pet_head},
            {"label": "喂小点心", "hint": f"好感 {self.affection}", "command": self.feed_snack},
            {"label": "散散步", "command": self.go_walk},
            {"kind": "sep"},
            {"label": "快捷便签", "hint": note_hint, "command": self.open_notes},
            {"label": timer_label, "hint": timer_hint, "command": self.toggle_focus_timer},
            {"label": "看看电脑状态", "command": self.show_sys_status},
            {"kind": "sep"},
            {"kind": "toggle", "label": "视线跟随鼠标", "checked": self.follow_mouse, "command": self.toggle_follow},
            {"kind": "toggle", "label": "随机自由活动", "checked": self.auto_walk, "command": self.toggle_auto_walk},
            {"kind": "toggle", "label": "听歌律动", "checked": self.music_sync, "command": self.toggle_music_sync},
            {"kind": "toggle", "label": "贴边探头隐藏", "checked": self.edge_dock_enabled, "command": self.toggle_edge_dock},
            {"kind": "toggle", "label": "窗口始终置顶", "checked": self.topmost, "command": self.toggle_topmost},
            {"kind": "toggle", "label": "整点与喝水提醒", "checked": self.hourly_chime, "command": self.toggle_chime},
            {"kind": "sizes", "options": ["小", "中", "大"], "active": self.size_label, "command": self.set_size},
            {"label": "回到右下角", "command": self.reset_position},
            {"kind": "sep"},
            sleep_item,
            {"label": "退出", "danger": True, "command": self.quit},
        ]
        self.menu.popup(e.x_root, e.y_root, items)

    # ---------------- 动作与状态 ----------------
    def set_state(self, st: str, duration: float = 0.0):
        self.state = st
        self.state_until = time.time() + duration if duration > 0 else 0.0

    def say(self, text: str, duration_ms: int = 3800):
        self.bubble.show(text, int(self.pos_x + self.size_px * 0.5), int(self.pos_y + self.size_px * 0.08), duration_ms)

    def do_spin(self):
        self.last_interact = time.time()
        self.spin_start_yaw = self.yaw
        self.spin_t0 = time.time()
        self.particles.emit_stars(6)
        self.set_state("spin", duration=self.spin_dur)
        self.say("看我转个圈～", 2400)

    def do_dance(self):
        self.last_interact = time.time()
        self.dance_t0 = time.time()
        self.dance_base_x = self.pos_x
        self.particles.emit_stars(8)
        self.particles.emit_hearts(4)
        self.set_state("dance", duration=3.6)
        self.say("啦啦啦～看我跳支舞 ♪", 3000)

    def pet_head(self):
        self.last_interact = time.time()
        self.stretch_target = -0.22
        self.affection += 1
        self.particles.emit_hearts(5)
        self.save_cfg()
        self.set_state("happy", duration=2.0)
        self.say(random.choice(["嘿嘿，好舒服～", "再多摸一会儿嘛～", "心情变好了！"]), 2600)

    def feed_snack(self):
        self.last_interact = time.time()
        snacks = [
            ("紫罗兰马卡龙", "甜甜的，好幸福～"),
            ("蓝莓小蛋糕", "谢谢投喂！最喜欢你了～"),
            ("花茶果冻", "清清爽爽的，超好吃！"),
        ]
        name, reply = random.choice(snacks)
        self.affection += 3
        self.save_cfg()
        self.stretch_target = -0.25
        self.particles.emit_hearts(6)
        self.set_state("eat", duration=2.6)
        self.say(f"收到{name}！{reply}（好感度 {self.affection}）", 3200)

    def toggle_focus_timer(self):
        self.last_interact = time.time()
        if self.focus_end > time.time():
            self.focus_end = 0.0
            self.say("已取消专注计时～", 2200)
        else:
            self.timer_win.show(int(self.pos_x), int(self.pos_y))

    def start_focus_timer(self, minutes: int):
        self.focus_minutes = max(1, min(240, int(minutes)))
        self.focus_end = time.time() + self.focus_minutes * 60.0
        self.save_cfg()
        self.particles.emit_stars(5)
        self.say(f"{self.focus_minutes} 分钟专注开始！我会认真陪你敲代码～", 3200)

    def show_sys_status(self):
        self.last_interact = time.time()
        self.say(get_win_sys_status(), 4200)

    def go_walk(self):
        self.last_interact = time.time()
        sw = self.root.winfo_screenwidth()
        # 往空间更大的一侧走
        if self.pos_x > sw * 0.55:
            self.walk_vx = -85.0
        elif self.pos_x < sw * 0.35:
            self.walk_vx = 85.0
        else:
            self.walk_vx = random.choice([-85.0, 85.0])
        self.set_state("walk", duration=random.uniform(2.4, 4.2))

    def go_sleep(self):
        self.set_state("sleep")
        self.say("困了，先眯一会儿… Zzz", 2800)

    def wake(self):
        if self.state == "sleep":
            self.set_state("idle")
            self.stretch_target = 0.25
            self.say("早安！精神满满～", 2400)

    # ---------------- 主循环 ----------------
    def tick(self):
        now = time.time()
        dt = max(0.005, min(0.08, now - self._last_t))
        self._last_t = now
        self.phase += dt * 2.4

        # 1. 状态超时与自动行为
        if self.state_until > 0 and now >= self.state_until:
            if self.state == "dance":
                self.pos_x = self.dance_base_x
            if self.state in ("walk", "happy", "eat", "land", "spin", "dance"):
                self.set_state("idle")
                self.yaw_target = 0.0
                self.roll_target = 0.0
                self.stretch_target = 0.0

        # 番茄钟到点提醒
        if self.focus_end > 0 and now >= self.focus_end:
            self.focus_end = 0.0
            self.wake()
            self.particles.emit_stars(10)
            self.do_spin()
            self.say(f"{self.focus_minutes} 分钟专注完成啦！起来喝口水休息一下吧～", 5000)

        # 整点报时与久坐喝水提醒
        if self.hourly_chime and self.state != "sleep":
            cur_h = time.localtime(now).tm_hour
            if cur_h != self.last_chime_hour:
                self.last_chime_hour = cur_h
                self.particles.emit_stars(4)
                self.say(f"整点啦，现在是 {cur_h:02d}:00～", 4000)
            elif now >= self.next_break_remind:
                self.next_break_remind = now + 45 * 60.0
                self.say("已经连续看屏幕 45 分钟啦，记得喝水护眼哦～", 4200)

        # 智能电脑状态主动提醒（低电量 / 高 CPU）
        if now >= self._next_sys_check and self.state != "sleep":
            self._next_sys_check = now + 25.0
            st = self.sys_mon.sample()
            if st.get("ok"):
                bat = st.get("bat")
                if bat is not None and not st.get("plugged") and bat <= 20 and (now - self._last_bat_warn) > 600.0:
                    self._last_bat_warn = now
                    self.say(f"电量只剩 {bat}% 啦，快插上充电器吧！", 4500)
                elif st["cpu"] >= 85.0:
                    self._high_cpu_streak += 1
                    if self._high_cpu_streak >= 2 and (now - self._last_cpu_warn) > 300.0:
                        self._last_cpu_warn = now
                        self.say(f"CPU 占用一直很高（{st['cpu']:.0f}%），电脑在努力干活呢～", 4000)
                else:
                    self._high_cpu_streak = 0

        if self.state == "idle":
            is_normal = (
                self.edge_dock is None
                and self.focus_end <= now
                and not (self.note_win.win is not None and self.note_win.win.winfo_exists())
                and not (self.music_sync and self.audio_level > 0.022)
            )
            if now - self.last_interact > 180.0 and self.focus_end <= now:
                self.go_sleep()
            elif now >= self.next_auto_action and is_normal and self.auto_walk:
                self.next_auto_action = now + random.uniform(10.0, 18.0)
                act = random.choice(("walk", "spin", "idle", "idle"))
                if act == "walk":
                    self.go_walk()
                elif act == "spin":
                    self.do_spin()

        # 2. 各状态的目标姿态
        shadow_alpha = 1.0
        if self.state == "spin":
            u = min(1.0, (now - self.spin_t0) / self.spin_dur)
            # easeInOutCubic
            eased = 4 * u * u * u if u < 0.5 else 1 - ((-2 * u + 2) ** 3) / 2
            self.yaw = self.spin_start_yaw + 360.0 * eased
            self.yaw_target = self.yaw
            self.pitch_target = 4.0 * math.sin(u * math.pi * 2.0)
            self.roll_target = 0.0
            self.bob = math.sin(u * math.pi * 2.0) * 0.25
        elif self.state == "walk":
            sw = self.root.winfo_screenwidth()
            self.pos_x += self.walk_vx * dt
            if self.pos_x < 10:
                self.pos_x = 10.0
                self.walk_vx = abs(self.walk_vx)
            elif self.pos_x > sw - self.size_px - 10:
                self.pos_x = float(sw - self.size_px - 10)
                self.walk_vx = -abs(self.walk_vx)
            # 走路时转向侧视图（-90° 朝左，+90° 朝右），配合迈步节奏起伏
            self.yaw_target = -90.0 if self.walk_vx < 0 else 90.0
            self.pitch_target = 2.0 * math.sin(self.phase * 6.0)
            forward_lean = -4.0 if self.walk_vx < 0 else 4.0
            self.roll_target = forward_lean + 2.5 * math.sin(self.phase * 3.0)
            self.bob = abs(math.sin(self.phase * 3.0)) * 0.60
            self.stretch_target = -0.08 * math.cos(self.phase * 6.0)
            self.bubble.move_to(int(self.pos_x + self.size_px * 0.5), int(self.pos_y + self.size_px * 0.08))
        elif self.state == "drag":
            # 拎起来时保持稳重，头部只做极轻微随动
            self.yaw_target = max(-10.0, min(10.0, self._drag_vx * 0.35))
            self.roll_target = max(-5.0, min(5.0, -self._drag_vx * 0.22))
            self.pitch_target = -3.0
            self.bob = 0.12
            shadow_alpha = 0.18
            self._drag_vx *= 0.78
        elif self.state == "happy":
            self.yaw_target = 10.0 * math.sin(self.phase * 2.5)
            self.roll_target = 7.0 * math.sin(self.phase * 2.5)
            self.pitch_target = 4.0
            self.bob = abs(math.sin(self.phase * 3.2)) * 0.35
        elif self.state == "eat":
            self.yaw_target = 0.0
            self.roll_target = 4.0 * math.sin(self.phase * 3.5)
            self.pitch_target = 3.0 * math.sin(self.phase * 7.0)
            self.bob = abs(math.sin(self.phase * 4.5)) * 0.25
            self.stretch_target = -0.06 * math.cos(self.phase * 7.0)
        elif self.state == "dance":
            # 4 节拍编舞：dance 蹦跳 -> 360°转圈(背身切 dance_flip) -> dance_flip 镜像蹦跳 -> 360°转圈回正
            dt_d = now - self.dance_t0
            if dt_d < 0.9:
                s = math.sin(dt_d / 0.9 * math.pi * 2.0)
                self.pos_x = self.dance_base_x + s * 16.0
                self.yaw_target = s * 18.0
                self.roll_target = s * 10.0
                self.bob = abs(s) * 1.4
                self.stretch_target = -0.14 * math.cos(dt_d / 0.9 * math.pi * 4.0)
            elif dt_d < 1.8:
                u = (dt_d - 0.9) / 0.9
                eased = 4 * u * u * u if u < 0.5 else 1 - ((-2 * u + 2) ** 3) / 2
                self.pos_x = self.dance_base_x
                self.yaw = 360.0 * eased
                self.yaw_target = self.yaw
                self.roll_target = 5.0 * math.sin(u * math.pi * 2.0)
                self.bob = math.sin(u * math.pi) * 1.6
                self.stretch_target = 0.12 * math.sin(u * math.pi)
            elif dt_d < 2.7:
                u = (dt_d - 1.8) / 0.9
                s = math.sin(u * math.pi * 2.0)
                self.pos_x = self.dance_base_x - s * 16.0
                self.yaw_target = -s * 18.0
                self.roll_target = -s * 10.0
                self.bob = abs(s) * 1.5
                self.stretch_target = -0.14 * math.cos(u * math.pi * 4.0)
            else:
                u = min(1.0, (dt_d - 2.7) / 0.9)
                eased = 4 * u * u * u if u < 0.5 else 1 - ((-2 * u + 2) ** 3) / 2
                self.pos_x = self.dance_base_x
                self.yaw = 360.0 * (1.0 - eased)
                self.yaw_target = self.yaw
                self.roll_target = -5.0 * math.sin(u * math.pi * 2.0)
                self.bob = math.sin(u * math.pi) * 1.6
                self.stretch_target = 0.12 * math.sin(u * math.pi)
            self.bubble.move_to(int(self.pos_x + self.size_px * 0.5), int(self.pos_y + self.size_px * 0.08))
        elif self.state == "sleep":
            self.yaw_target = 0.0
            self.pitch_target = -8.0
            self.roll_target = 4.0
            self.bob = 0.0
            if now >= self.next_zzz:
                self.next_zzz = now + 1.5
                self.particles.emit_zzz()
        else:
            # idle / land：贴边探头隐藏 + 听歌律动 + 跟随鼠标
            self.bob = 0.0
            if self.edge_dock is not None and self.edge_dock_enabled:
                sw = self.root.winfo_screenwidth()
                try:
                    mx = self.root.winfo_pointerx()
                    my = self.root.winfo_pointery()
                except Exception:
                    mx, my = sw // 2, 0
                target_x = 0.0 if self.edge_dock == "left" else float(sw - self.size_px)
                self.pos_x += (target_x - self.pos_x) * min(1.0, dt * 12.0)
                # 贴墙后保留极轻微的呼吸微晃（不转向露出侧面），眼睛继续跟随鼠标
                music_roll = math.sin(self.phase * 2.6) * min(3.5, self.audio_level * 12.0) if (self.music_sync and self.audio_level > 0.018) else 0.0
                self.yaw_target = math.sin(self.phase * 0.45) * 0.35
                self.roll_target = math.sin(self.phase * 0.60) * 0.40 + music_roll
                self.pitch_target = math.sin(self.phase * 0.55) * 0.35
                if self.follow_mouse:
                    eye_cx_frac = 0.26 if self.edge_dock == "left" else 0.74
                    cx = self.pos_x + self.size_px * eye_cx_frac
                    cy = self.pos_y + self.size_px * 0.38
                    dx = (mx - cx) / max(90.0, self.size_px * 0.45)
                    dy = (my - cy) / max(90.0, self.size_px * 0.45)
                    self.eye_tx = max(-1.0, min(1.0, dx))
                    self.eye_ty = max(-1.0, min(1.0, dy))
                else:
                    self.eye_tx = 0.0
                    self.eye_ty = 0.0

            # 系统音频律动（放音乐时跟着节奏轻晃并飘音符）
            if self.music_sync and self.state == "idle":
                pk = self.audio_mon.get_peak()
                self.audio_level = self.audio_level * 0.78 + pk * 0.22
                if self.audio_level > 0.018:
                    amp = min(1.0, self.audio_level * 4.5)
                    self.bob = abs(math.sin(self.phase * 2.6)) * (0.45 * amp)
                    if now >= self.next_note_fx:
                        self.next_note_fx = now + 1.3
                        self.particles.emit_note()
            else:
                self.audio_level *= 0.85

            idle_yaw = math.sin(self.phase * 0.45) * 0.9
            idle_roll = math.sin(self.phase * 0.60) * 0.9
            idle_pitch = math.sin(self.phase * 0.55) * 0.8
            music_roll = math.sin(self.phase * 2.6) * min(5.0, self.audio_level * 18.0) if (self.music_sync and self.audio_level > 0.018) else 0.0

            is_focusing = self.focus_end > now
            is_note_open = self.note_win.win is not None and self.note_win.win.winfo_exists()
            is_music_active = self.music_sync and self.audio_level > 0.022
            is_normal_pose = (self.edge_dock is None and not is_focusing and not is_note_open and not is_music_active)
            if self.follow_mouse and now > self.manual_yaw_until and is_normal_pose:
                try:
                    mx = self.root.winfo_pointerx()
                    my = self.root.winfo_pointery()
                    cx = self.pos_x + self.size_px * 0.5
                    cy = self.pos_y + self.size_px * 0.42
                    dx = (mx - cx) / max(180.0, self.size_px * 1.2)
                    dy = (my - cy) / max(180.0, self.size_px * 1.2)
                    self.yaw_target = max(-7.0, min(7.0, dx * 6.0 + idle_yaw))
                    self.pitch_target = max(-5.0, min(5.0, -dy * 4.0 + idle_pitch))
                    self.roll_target = max(-6.0, min(6.0, dx * 1.8 + idle_roll + music_roll))
                    self.eye_tx = max(-1.0, min(1.0, dx))
                    self.eye_ty = max(-1.0, min(1.0, dy))
                except Exception:
                    pass
            elif now > self.manual_yaw_until and self.edge_dock is None:
                self.yaw_target = idle_yaw
                self.pitch_target = idle_pitch
                self.roll_target = idle_roll + music_roll
                self.eye_tx = 0.0
                self.eye_ty = 0.0

        # 3. 平滑插值与弹簧物理（高响应速度，减少转身延迟）
        is_dancing_spin = self.state == "dance" and ((0.9 <= (now - self.dance_t0) < 1.8) or (2.7 <= (now - self.dance_t0) < 3.6))
        if self.state != "spin" and not is_dancing_spin:
            dyaw = _shortest_angle_diff(self.yaw_target, self.yaw)
            prev_yaw = self.yaw
            self.yaw = ((self.yaw + dyaw * min(1.0, dt * 16.0) + 180.0) % 360.0) - 180.0
            yaw_vel = _shortest_angle_diff(self.yaw, prev_yaw) / dt
        else:
            yaw_vel = 360.0 / self.spin_dur

        self.pitch += (self.pitch_target - self.pitch) * min(1.0, dt * 14.0)
        self.roll += (self.roll_target - self.roll) * min(1.0, dt * 14.0)
        if self.state != "idle":
            self.eye_tx = 0.0
            self.eye_ty = 0.0
        self.eye_x += (self.eye_tx - self.eye_x) * min(1.0, dt * 18.0)
        self.eye_y += (self.eye_ty - self.eye_y) * min(1.0, dt * 18.0)

        # 头发二次弹簧（受转头角速度 + 移动速度影响）
        hair_force = -yaw_vel * 0.008 - (self.walk_vx * 0.004 if self.state == "walk" else 0.0)
        self.hair_v += ((hair_force - self.hair_sway) * 28.0 - self.hair_v * 5.2) * dt
        self.hair_sway = max(-1.5, min(1.5, self.hair_sway + self.hair_v * dt))

        # 挤压拉伸弹簧
        self.stretch_v += ((self.stretch_target - self.stretch) * 65.0 - self.stretch_v * 8.5) * dt
        self.stretch = max(-0.4, min(0.4, self.stretch + self.stretch_v * dt))
        self.stretch_target *= max(0.0, 1.0 - dt * 5.0)

        # 腮红渐变
        blush_target = 1.0 if self.state in ("happy", "eat", "dance") else 0.0
        self.blush += (blush_target - self.blush) * min(1.0, dt * 5.0)
        self.particles.update(dt)

        # 眨眼（睡觉、吃东西、摸头、跳舞、拖拽、探头、听歌、记便签时不眨眼）
        is_music_pose = self.music_sync and self.state == "idle" and self.audio_level > 0.022
        is_note_pose = self.note_win.win is not None and self.note_win.win.winfo_exists()
        is_peek_pose = (self.state == "idle" and self.edge_dock is not None and self.edge_dock_enabled)
        if self.state == "sleep":
            blink = 1.0
        elif self.state in ("dance", "happy", "eat", "drag") or is_music_pose or is_peek_pose or is_note_pose:
            self.blink_until = 0.0
            blink = 0.0
        else:
            if now >= self.next_blink:
                self.blink_until = now + 0.24
                self.next_blink = now + random.uniform(2.8, 5.4)
            if now < self.blink_until:
                t_b = 1.0 - (self.blink_until - now) / 0.24
                # 前 35% 快速闭眼，中间 20% 停顿，后 45% 柔和睁眼
                if t_b < 0.35:
                    u = t_b / 0.35
                    blink = u * u * (3.0 - 2.0 * u)
                elif t_b < 0.55:
                    blink = 1.0
                else:
                    u = (1.0 - t_b) / 0.45
                    blink = u * u * (3.0 - 2.0 * u)
            else:
                blink = 0.0

        if self.topmost and not self.menu._visible and now >= self._next_topmost_sync:
            self._next_topmost_sync = now + 1.5
            set_topmost(self.surface.hwnd, True)

        t_render0 = time.perf_counter()
        walk_phase = self.phase * 3.0 if self.state == "walk" else 0.0
        if self.state == "dance":
            dt_d = now - self.dance_t0
            if dt_d < 1.35:
                pose = "dance"
            elif dt_d < 3.15:
                pose = "dance_flip"
            else:
                pose = "default"
        elif self.state in ("eat", "happy", "drag", "sleep"):
            pose = self.state
        elif is_peek_pose:
            pose = "peek" if self.edge_dock == "left" else "peek_right"
        elif is_note_pose:
            pose = "note"
        elif self.focus_end > now and "coding" in self.renderer.poses:
            pose = "coding"
        elif is_music_pose:
            pose = "music"
        else:
            pose = "default"
        if pose != self._curr_pose:
            self._prev_pose = self._curr_pose
            self._curr_pose = pose
            self._pose_blend = 0.0
            # 切换瞬间带一点弹性过渡感
            if abs(self.stretch_target) < 0.05:
                self.stretch_target = -0.10
        if self._pose_blend < 1.0:
            self._pose_blend = min(1.0, self._pose_blend + dt / 0.18)
        head_only = self.state in ("idle", "land") and now > self.manual_yaw_until
        self._render_frame(
            blink=blink, shadow_alpha=shadow_alpha, walk_phase=walk_phase,
            pose=self._curr_pose, prev_pose=self._prev_pose, pose_blend=self._pose_blend,
            head_only=head_only,
        )
        elapsed_ms = (time.perf_counter() - t_render0) * 1000.0
        self.root.after(max(4, 22 - int(elapsed_ms)), self.tick)

    def _render_frame(
        self,
        blink: float = 0.0,
        shadow_alpha: float = 1.0,
        walk_phase: float = 0.0,
        pose: str = "default",
        prev_pose: str = "default",
        pose_blend: float = 1.0,
        head_only: bool = False,
    ):
        breath = math.sin(self.phase * (0.55 if self.state == "sleep" else 1.0))
        img = self.renderer.render(
            yaw=self.yaw,
            pitch=self.pitch,
            roll=self.roll,
            breath=breath,
            hair_sway=self.hair_sway,
            stretch=self.stretch,
            blink=blink,
            bob=self.bob,
            phase=self.phase,
            blush=self.blush,
            shadow_alpha=shadow_alpha,
            walk_phase=walk_phase,
            eye_x=self.eye_x,
            eye_y=self.eye_y,
            pose=pose,
            prev_pose=prev_pose,
            pose_blend=pose_blend,
            head_only=head_only,
        )
        img = self.particles.draw(img)
        rem_sec = self.focus_end - time.time()
        if rem_sec > 0 and self.state != "sleep":
            img = self._draw_focus_badge(img, int(math.ceil(rem_sec)))
        self.surface.update(img, int(self.pos_x), int(self.pos_y))

    def _draw_focus_badge(self, img: Image.Image, rem_sec: int) -> Image.Image:
        """在番茄钟专注状态下，在脚下绘制简洁的 MM:SS 倒计时小徽章。"""
        txt = f"{rem_sec // 60:02d}:{rem_sec % 60:02d}"
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        tb = d.textbbox((0, 0), txt, font=self._timer_font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pad_x = max(8, int(round(10 * self.dpi_scale)))
        pad_y = max(3, int(round(4 * self.dpi_scale)))
        bw = tw + pad_x * 2
        bh = th + pad_y * 2
        cx = img.width // 2
        x0 = cx - bw // 2
        y1 = img.height - max(4, int(round(4 * self.dpi_scale)))
        y0 = y1 - bh
        d.rounded_rectangle(
            (x0, y0, x0 + bw, y1),
            radius=bh // 2,
            fill=(24, 19, 48, 232),
            outline=(232, 204, 152, 220),
            width=max(1, int(round(1.2 * self.dpi_scale))),
        )
        d.text((cx - tw // 2 - tb[0], y0 + pad_y - tb[1]), txt, font=self._timer_font, fill=(252, 248, 255, 255))
        return Image.alpha_composite(img, overlay)


def main():
    enable_dpi_awareness()
    if not acquire_single_instance():
        return
    pet = Pet()
    pet.root.mainloop()


if __name__ == "__main__":
    main()
