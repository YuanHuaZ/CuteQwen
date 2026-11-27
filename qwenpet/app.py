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
import time
import tkinter as tk
from tkinter import messagebox

from .layered_win import LayeredSurface, get_dpi_scale, render_speech_bubble
from .menu_win import LayeredContextMenu
from .renderer3d import True3DRenderer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config.json")

SIZES = {"小": 180, "中": 240, "大": 320}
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

        self.root = tk.Tk()
        self.root.title("CuteQwen")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = self.cfg.get("x")
        y = self.cfg.get("y")
        if x is None or y is None:
            x, y = sw - self.size_px - 40, sh - self.size_px - 80
        self.pos_x = float(max(0, min(int(x), sw - self.size_px)))
        self.pos_y = float(max(0, min(int(y), sh - self.size_px)))
        self.root.geometry(f"{self.size_px}x{self.size_px}+{int(self.pos_x)}+{int(self.pos_y)}")

        self.surface = LayeredSurface(self.root, click_through=False)
        self.renderer = True3DRenderer(self.size_px)
        self.bubble = BubbleWindow(self.root)
        self.menu = LayeredContextMenu(self.root)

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
        self.manual_yaw_until = 0.0
        self.last_interact = time.time()
        self.next_auto_action = time.time() + random.uniform(8.0, 15.0)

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

    def set_size(self, label: str):
        self.size_px = SIZES[label]
        self.renderer = True3DRenderer(self.size_px)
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
        self.menu.close()
        self.bubble.close()
        self.surface.close()
        self.root.destroy()

    # ---------------- 事件绑定 ----------------
    def bind_events(self):
        self.root.bind("<ButtonPress-1>", self.on_press)
        self.root.bind("<B1-Motion>", self.on_drag)
        self.root.bind("<ButtonRelease-1>", self.on_release)
        self.root.bind("<Double-Button-1>", self.on_double_click)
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
            self.stretch_target = -0.35
            self.set_state("land", duration=0.35)
            self.save_cfg()
        else:
            if self._click_job is not None:
                self.root.after_cancel(self._click_job)
            self._click_job = self.root.after(210, self.on_single_click)

    def on_single_click(self):
        self._click_job = None
        if self.state == "sleep":
            self.wake()
            return
        self.stretch_target = 0.25
        self.say(random.choice(LINES))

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
        items = [
            {"label": "转个圈", "hint": "360°", "command": self.do_spin},
            {"label": "摸摸头", "hint": "双击", "command": self.pet_head},
            {"label": "散散步", "command": self.go_walk},
            {"kind": "sep"},
            {"kind": "toggle", "label": "视线跟随鼠标", "checked": self.follow_mouse, "command": self.toggle_follow},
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
        self.set_state("spin", duration=self.spin_dur)
        self.say("看我转个圈～", 2400)

    def pet_head(self):
        self.last_interact = time.time()
        self.stretch_target = -0.22
        self.set_state("happy", duration=2.0)
        self.say(random.choice(["嘿嘿，好舒服～", "再多摸一会儿嘛～", "心情变好了！"]), 2600)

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
            if self.state in ("walk", "happy", "land", "spin"):
                self.set_state("idle")
                self.yaw_target = 0.0
                self.roll_target = 0.0
                self.stretch_target = 0.0

        if self.state == "idle":
            if now - self.last_interact > 180.0:
                self.go_sleep()
            elif now >= self.next_auto_action:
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
            self.yaw_target = 18.0 * math.sin(self.phase * 2.5)
            self.roll_target = 9.0 * math.sin(self.phase * 2.5)
            self.pitch_target = 5.0
            self.bob = abs(math.sin(self.phase * 3.2)) * 0.35
        elif self.state == "sleep":
            self.yaw_target = 0.0
            self.pitch_target = -8.0
            self.roll_target = 4.0
            self.bob = 0.0
        else:
            # idle / land：跟随鼠标视角
            self.bob = 0.0
            if self.follow_mouse and now > self.manual_yaw_until:
                try:
                    mx = self.root.winfo_pointerx()
                    my = self.root.winfo_pointery()
                    cx = self.pos_x + self.size_px * 0.5
                    cy = self.pos_y + self.size_px * 0.42
                    dx = (mx - cx) / max(180.0, self.size_px * 1.2)
                    dy = (my - cy) / max(180.0, self.size_px * 1.2)
                    self.yaw_target = max(-14.0, min(14.0, dx * 14.0))
                    self.pitch_target = max(-7.0, min(7.0, -dy * 7.0))
                    self.roll_target = max(-3.5, min(3.5, dx * 2.8))
                    self.eye_tx = max(-1.0, min(1.0, dx))
                    self.eye_ty = max(-1.0, min(1.0, dy))
                except Exception:
                    pass
            elif now > self.manual_yaw_until:
                self.yaw_target = 0.0
                self.pitch_target = 0.0
                self.roll_target = 0.0
                self.eye_tx = 0.0
                self.eye_ty = 0.0

        # 3. 平滑插值与弹簧物理（高响应速度，减少转身延迟）
        if self.state != "spin":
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
        blush_target = 1.0 if self.state == "happy" else 0.0
        self.blush += (blush_target - self.blush) * min(1.0, dt * 5.0)

        # 眨眼（0.24s 自然快闭慢睁曲线，避免短促抽搐感）
        if self.state == "sleep":
            blink = 1.0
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

        t_render0 = time.perf_counter()
        walk_phase = self.phase * 3.0 if self.state == "walk" else 0.0
        self._render_frame(blink=blink, shadow_alpha=shadow_alpha, walk_phase=walk_phase)
        elapsed_ms = (time.perf_counter() - t_render0) * 1000.0
        self.root.after(max(4, 22 - int(elapsed_ms)), self.tick)

    def _render_frame(self, blink: float = 0.0, shadow_alpha: float = 1.0, walk_phase: float = 0.0):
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
        )
        self.surface.update(img, int(self.pos_x), int(self.pos_y))


def main():
    enable_dpi_awareness()
    if not acquire_single_instance():
        return
    pet = Pet()
    pet.root.mainloop()


if __name__ == "__main__":
    main()
