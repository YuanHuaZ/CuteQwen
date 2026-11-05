# -*- coding: utf-8 -*-
"""CuteQwen 桌宠主程序（Windows / tkinter + Pillow）。

运行：
    python -m qwenpet.app
或双击仓库根目录的「启动桌宠.bat」。

实现要点：
  * 无边框 + 置顶 + 颜色键透明（`-transparentcolor`），透明区域点击可穿透
  * 只有一套形象：Q 版（会动）。每帧用 PIL.Image.MESH 做分层网格形变（qwenpet/live2.py），
    呼吸 / 摆头 / 头发滞后 / 眨眼都是实时算出来的，不是预烘焙帧
  * 左键单击说话、左键拖动拎起来（拖动期间姿态刚性，不形变）、双击摸头、右键菜单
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
from tkinter import font as tkfont
from tkinter import messagebox

from PIL import Image, ImageTk

from .live2 import LayerRig
from .palette import KEY_HEX

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config.json")
CHIBI_DIR = os.path.join(ROOT, "assets", "chibi2")

SIZES = {"小": 160, "中": 220, "大": 300}
DEFAULT_SIZE = "中"

LINES = [
    "今天也要好好写代码呀～",
    "扇子借你扇扇风？",
    "这里的光有点暗，记得护眼。",
    "我在这儿陪你，不吵你。",
    "要不要休息一下？伸个懒腰。",
    "这行 bug 不是我写出来的哦。",
    "我可以帮你看着屏幕……虽然我只会看。",
    "喝口水吧，你已经坐很久了。",
    "别熬夜，明天还要继续。",
    "转个圈给你看，开心一点。",
    "你好呀，我是千问。",
    "刚刚那下点得我有点痒。",
]


# --------------------------------------------------------------------------- #
# Windows 相关的小工具
# --------------------------------------------------------------------------- #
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
        handle = ctypes.windll.kernel32.CreateMutexW(None, False, "CuteQwenDesktopPet")
        return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


# --------------------------------------------------------------------------- #
# 桌宠
# --------------------------------------------------------------------------- #
class Pet:
    def __init__(self):
        self.cfg = self.load_cfg()
        size_label = self.cfg.get("size", DEFAULT_SIZE)
        self.size_px = SIZES.get(size_label, SIZES[DEFAULT_SIZE])

        self.root = tk.Tk()
        self.root.title("CuteQwen")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", KEY_HEX)
        self.root.configure(bg=KEY_HEX)

        self.rig = LayerRig(self.size_px)
        self.hair_sway = 0.0
        self.hair_v = 0.0
        self.sway = 0.0
        self.sway_v = 0.0
        self.stretch = 0.0
        self.stretch_target = 0.0
        self.blink_until = 0.0
        self.next_blink = time.time() + 3.0
        self._last_t = time.time()
        self.label = tk.Label(self.root, bd=0, bg=KEY_HEX, highlightthickness=0)
        self.label.pack()

        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = self.cfg.get("x")
        y = self.cfg.get("y")
        if x is None or y is None:
            x, y = sw - self.size_px - 40, sh - self.size_px - 80
        x = max(0, min(int(x), sw - self.size_px))
        y = max(0, min(int(y), sh - self.size_px))
        self.root.geometry(f"{self.size_px}x{self.size_px}+{x}+{y}")

        # 状态
        self.state = "idle"
        self.walk_vx = 0
        self.last_interact = time.time()
        self.next_action = time.time() + random.uniform(6, 12)
        self.dragging = False
        self._drag_off = (0, 0)
        self._click_job = None
        self._sleeping = False
        self.bubble = None

        self.build_menu()
        self.bind_events()
        self.set_state("idle")
        self.root.after(50, self.tick)

    # ---------------- 配置 ----------------
    def load_cfg(self):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            return {}
        cfg.pop("style", None)      # 只有 Q 版了，旧配置里的 style 丢掉
        return cfg

    def save_cfg(self):
        try:
            self.cfg["x"] = self.root.winfo_x()
            self.cfg["y"] = self.root.winfo_y()
            self.cfg["size"] = self.size_label
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    @property
    def size_label(self):
        for k, v in SIZES.items():
            if v == self.size_px:
                return k
        return DEFAULT_SIZE

    # ---------------- 菜单 ----------------
    def build_menu(self):
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="摸摸头", command=self.pet_head)
        self.menu.add_command(label="散散步", command=self.go_walk)
        self.menu.add_separator()
        size_menu = tk.Menu(self.menu, tearoff=0)
        for label in SIZES:
            size_menu.add_command(label=label, command=lambda l=label: self.set_size(l))
        self.menu.add_cascade(label="大小", menu=size_menu)
        self.menu.add_command(label="回到右下角", command=self.reset_position)
        self.menu.add_separator()
        self.menu.add_command(label="睡觉", command=self.go_sleep)
        self.menu.add_command(label="叫醒", command=self.wake)
        self.menu.add_separator()
        self.menu.add_command(label="关于 CuteQwen", command=self.about)
        self.menu.add_command(label="退出", command=self.quit)

    def set_size(self, label):
        self.size_px = SIZES[label]
        self.rig = LayerRig(self.size_px)
        self.hair_sway = 0.0
        self.hair_v = 0.0
        self.sway = 0.0
        self.sway_v = 0.0
        self.stretch = 0.0
        self.stretch_target = 0.0
        self.blink_until = 0.0
        self.next_blink = time.time() + 3.0
        self._last_t = time.time()
        self.root.geometry(f"{self.size_px}x{self.size_px}+{self.root.winfo_x()}+{self.root.winfo_y()}")
        self.save_cfg()
        self.set_state("idle")

    def reset_position(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"+{sw - self.size_px - 40}+{sh - self.size_px - 80}")

    def about(self):
        messagebox.showinfo(
            "关于",
            "CuteQwen v0.2\n\n"
            "形象：Q 版（会动），依据素材里的三视图还原。\n"
            "蓝紫长发 / 侧编发辫 / 小圆帽 / 立领白裙 /\n"
            "深靛大袖外袍 / 金边 / 折扇。\n\n"
            "图形由程序绘制（qwenpet/rig.py），身体与头发两套位移场\n"
            "用网格形变实时驱动（qwenpet/live2.py）。\n\n"
            "左键单击：说话　按住拖动：拎起来　双击：摸摸头　右键：菜单",
        )

    def quit(self):
        self.save_cfg()
        self.root.destroy()

    # ---------------- 事件 ----------------
    def bind_events(self):
        self.label.bind("<ButtonPress-1>", self.on_press)
        self.label.bind("<B1-Motion>", self.on_drag)
        self.label.bind("<ButtonRelease-1>", self.on_release)
        self.label.bind("<Double-Button-1>", lambda e: self.pet_head())
        self.label.bind("<Button-3>", self.on_menu)

    def on_press(self, e):
        self._drag_off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())
        self.last_interact = time.time()
        # 抓住鼠标：窗口一旦跟不上指针，指针就会跑到 220px 的窗口外面，
        # 不抓的话 <B1-Motion> 直接断掉，还会收不到 <ButtonRelease-1>
        try:
            self.label.grab_set()
        except tk.TclError:
            pass
        self.wake()

    def on_drag(self, e):
        self.dragging = True
        if self.state != "drag":
            self.set_state("drag")
            self._lift()
        self.root.geometry(f"+{e.x_root - self._drag_off[0]}+{e.y_root - self._drag_off[1]}")

    def _lift(self):
        """被拎起来的瞬间：把弹簧全部归零，画一张不形变的定帧。

        拖拽期间不再重建网格（见 _tick 里的 drag 分支），窗口只做平移，
        所以手里这只既不会跟着摆头，也不会被拉伸/压扁。
        """
        self.sway = self.sway_v = 0.0
        self.hair_sway = self.hair_v = 0.0
        self.stretch = self.stretch_target = 0.0
        img = self.rig.render(phase=0.0, breath=0.0, sway=0.0, hair_sway=0.0,
                              tilt=0.0, look=0.0, stretch=0.0, blink=0.0,
                              bob=0.0, shadow=False)
        ph = self._to_photo(img)
        self.label.configure(image=ph)
        self.label.image = ph

    def on_release(self, e):
        was_drag = self.dragging
        self.dragging = False
        try:
            self.label.grab_release()
        except tk.TclError:
            pass
        self.last_interact = time.time()
        if was_drag:
            # 落地时压一下再回弹：形变只发生在松手之后，拖动过程中是刚性的
            self.stretch_target = 0.0
            self.stretch = -0.20
            self.set_state("land")
        else:
            # 单击说话；延后一点，好让双击（摸摸头）把它取消掉
            self._cancel_click()
            self._click_job = self.root.after(220, self._say_on_click)

    def _cancel_click(self):
        if self._click_job is not None:
            try:
                self.root.after_cancel(self._click_job)
            except (tk.TclError, ValueError):
                pass
            self._click_job = None

    def _say_on_click(self):
        self._click_job = None
        self.last_interact = time.time()
        self.say_random()

    def on_menu(self, e):
        self.last_interact = time.time()
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    # ---------------- 状态 ----------------
    def set_state(self, state):
        if state == self.state:
            return
        self.state = state
        if state == "walk":
            self.walk_vx = random.choice([-1, 1]) * random.uniform(1.1, 1.9)

    def say_random(self):
        self.say(random.choice(LINES))

    def pet_head(self):
        self._cancel_click()        # 双击时别再补一句单击台词
        self.wake()
        self.last_interact = time.time()
        self.set_state("happy")
        self.say(random.choice(["诶嘿～", "痒痒的！", "好哦～", "谢谢你。", "再摸一下？"]))

    def go_walk(self):
        self.wake()
        self.set_state("walk")

    def go_sleep(self):
        self._sleeping = True
        self.set_state("sleep")

    def wake(self):
        if self._sleeping or self.state == "sleep":
            self._sleeping = False
            self.set_state("idle")

    # ---------------- 气泡 ----------------
    def say(self, text, ms=None):
        self.close_bubble()
        f = tkfont.Font(family="Microsoft YaHei UI", size=10)
        maxw = 200
        # 手动折行
        lines, cur = [], ""
        for ch in text:
            if f.measure(cur + ch) > maxw:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
        tw = max(f.measure(l) for l in lines)
        th = f.metrics("linespace") * len(lines)
        pad = 10
        w, h = tw + pad * 2 + 4, th + pad * 2
        tail = 9

        b = tk.Toplevel(self.root)
        b.overrideredirect(True)
        b.attributes("-topmost", True)
        b.attributes("-transparentcolor", KEY_HEX)
        b.configure(bg=KEY_HEX)
        cv = tk.Canvas(b, width=w, height=h + tail, bg=KEY_HEX, highlightthickness=0)
        cv.pack()
        cv.create_polygon(
            2, 2, w - 2, 2, w - 2, h - 2, w // 2 + 8, h - 2,
            w // 2, h + tail - 2, w // 2 - 8, h - 2, 2, h - 2,
            smooth=False, fill="#FDFAFF", outline="#8B82D6", width=2,
        )
        cv.create_text(pad + 2, pad, anchor="nw", text="\n".join(lines),
                       font=f, fill="#2A2350")

        px, py = self.root.winfo_x(), self.root.winfo_y()
        bx = px + self.size_px // 2 - w // 2
        by = py - h - tail - 4
        sw = self.root.winfo_screenwidth()
        bx = max(4, min(bx, sw - w - 4))
        if by < 4:
            by = py + self.size_px - 10
        b.geometry(f"{w}x{h + tail}+{bx}+{by}")
        self.bubble = b
        if ms is None:
            ms = max(2200, 900 + len(text) * 90)
        self.root.after(ms, lambda bb=b: self._drop_bubble(bb))

    def _drop_bubble(self, b):
        try:
            if b.winfo_exists():
                b.destroy()
        except Exception:
            pass
        if self.bubble is b:
            self.bubble = None

    def close_bubble(self):
        if self.bubble is not None:
            self._drop_bubble(self.bubble)

    # ---------------- 主循环 ----------------
    def tick(self):
        now = time.time()
        try:
            self._tick(now)
        except tk.TclError:
            return
        self.root.after(40, self.tick)

    def _tick(self, now):
        dt = min(0.12, max(0.001, now - self._last_t))
        self._last_t = now
        if self.state == "drag":
            return

        try:
            mx, _ = self.root.winfo_pointerxy()
            cx = self.root.winfo_x() + self.size_px // 2
            target = 0.6 * max(-1.0, min(1.0, (mx - cx) / (self.size_px * 1.8)))
        except tk.TclError:
            target = 0.0

        # 拉伸量用弹簧跟随，松手回弹而不是瞬间跳回
        self.stretch += (self.stretch_target - self.stretch) * min(1.0, 14 * dt)
        # 身体：较紧的弹簧
        self.sway_v += (target - self.sway) * 190 * dt - self.sway_v * 15 * dt
        self.sway += self.sway_v * dt
        self.sway = max(-1.3, min(1.3, self.sway))

        # 头发：更软、更慢，滞后于身体（这就是飘的来源）
        self.hair_v += (self.sway - self.hair_sway) * 55 * dt - self.hair_v * 6 * dt
        self.hair_sway += self.hair_v * dt
        self.hair_sway = max(-1.8, min(1.8, self.hair_sway))

        if now >= self.blink_until and now >= self.next_blink:
            self.blink_until = now + 0.16
            self.next_blink = now + random.uniform(2.8, 6.5)
        blink = 0.0
        if now < self.blink_until:
            t = (self.blink_until - now) / 0.16
            blink = 1.0 - abs(1.0 - 2 * t)

        bob = 0.0
        if self.state == "walk":
            bob = -abs(math.sin(now * 6.0))
            x = self.root.winfo_x() + self.walk_vx * 5
            sw = self.root.winfo_screenwidth()
            if x < 0 or x > sw - self.size_px:
                self.walk_vx = -self.walk_vx
                x = max(0, min(x, sw - self.size_px))
            self.root.geometry(f"+{int(x)}+{self.root.winfo_y()}")
            if random.random() < 0.008:
                self.set_state("idle")
        elif not self._sleeping and now >= self.next_action:
            self.next_action = now + random.uniform(9, 18)
            r = random.random()
            if r < 0.25:
                self.set_state("walk")
            elif r < 0.34:
                self.say(random.choice(LINES))

        img = self.rig.render(phase=now * 2.2, breath=math.sin(now * 1.5),
                              sway=self.sway, hair_sway=self.hair_sway,
                              tilt=self.sway * 0.30, bob=bob,
                              stretch=self.stretch, blink=blink, shadow=True)
        ph = self._to_photo(img)
        self.label.configure(image=ph)
        self.label.image = ph

        if not self._sleeping and now - self.last_interact > 200:
            self.go_sleep()

    def _to_photo(self, img):
        bg = Image.new("RGB", (self.size_px, self.size_px), KEY_HEX)
        w, h = img.size
        if w > self.size_px or h > self.size_px:
            sc = min(self.size_px / w, self.size_px / h)
            img = img.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.LANCZOS)
            w, h = img.size
        bg.paste(img, ((self.size_px - w) // 2, self.size_px - h), img)
        return ImageTk.PhotoImage(bg)

    def run(self):
        self.root.mainloop()


def main():
    enable_dpi_awareness()
    if not acquire_single_instance():
        return 1
    if not os.path.exists(os.path.join(CHIBI_DIR, "sprite.png")):
        print("缺少 Q 版形象资源 assets/chibi2/sprite.png，请先运行： python tools/build_chibi2.py",
              file=sys.stderr)
        return 2
    pet = Pet()
    # 测试用：设了 CUTEQWEN_AUTOCLOSE 就 N 秒后自动退出
    auto = os.environ.get("CUTEQWEN_AUTOCLOSE")
    if auto:
        pet.root.after(int(float(auto) * 1000), pet.quit)
    pet.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
