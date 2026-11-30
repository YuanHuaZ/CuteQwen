# -*- coding: utf-8 -*-
"""Live2D 风格分层 2.5D 伪 3D 渲染引擎（纯 NumPy + PIL）。

100% 忠实还原三视图原画造型与发丝细节，不做球体/圆锥强行包覆导致五官变形：
  * 将每个视角拆分为「后发层 / 身体与头部层 / 帽子层」，各层按 Z 深度产生干净的 2.5D 视差位移
  * 正视图 (0°)、左侧视图 (-90°)、右侧视图 (+90°)、背视图 (±180°) 之间带透视微缩平滑过渡
  * 呼吸、眨眼、头发二次弹簧滞后、歪头、摸摸头腮红、落地挤压拉伸与柔和地面投影
"""

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

if getattr(sys, "frozen", False):
    ROOT = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(ROOT, "assets", "pseudo3d")


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _norm_angle(deg: float) -> float:
    deg = (deg + 180.0) % 360.0 - 180.0
    return 180.0 if deg <= -180.0 else deg


@dataclass
class LayeredView:
    angle: float
    full: np.ndarray        # (S, S, 4) float32 完整原画
    back_hair: np.ndarray   # (S, S, 4) float32 后发层（用于反向视差与飘动）
    hat: np.ndarray         # (S, S, 4) float32 帽子前景层（用于正向视差）
    hair_w: np.ndarray      # (S, S) float32
    eyes: list[tuple[float, float, float, float]]


class True3DRenderer:
    """忠实原画的分层 2.5D 伪 3D 渲染器（内部 196px 高速管线，40+ FPS）。"""

    def __init__(self, size_px: int):
        self.out_size = int(size_px)
        self.size = min(self.out_size, 210)
        with open(os.path.join(ASSET_DIR, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)

        csize = meta["canvas_size"]
        self.foot_y = (meta["foot_y"] / csize) * self.size
        self.char_h = (meta["char_height"] / csize) * self.size
        # 2.2 头身比下巴/脖子真实位置在底部往上 56.5% 处（之前 0.47 落到了腰部，导致上半身跟着扭）
        self.neck_y = self.foot_y - self.char_h * 0.565
        self.cx = self.size * 0.5

        self.views: dict[str, LayeredView] = {
            "front": self._load_view("front", 0.0, meta["views"]["front"], flip=False),
            "side_left": self._load_view("side", -90.0, meta["views"]["side"], flip=False),
            "side_right": self._load_view("side", 90.0, meta["views"]["side"], flip=True),
            "back": self._load_view("back", 180.0, meta["views"]["back"], flip=False),
        }
        self.poses: dict[str, LayeredView] = {}
        for pname, pmeta in meta.get("poses", {}).items():
            if os.path.exists(os.path.join(ASSET_DIR, f"{pname}.png")):
                self.poses[pname] = self._load_view(pname, 0.0, pmeta, flip=False)
                if pname == "dance":
                    self.poses["dance_flip"] = self._load_view(pname, 0.0, pmeta, flip=True)
                elif pname == "peek":
                    self.poses["peek_right"] = self._load_view(pname, 0.0, pmeta, flip=True)
        # 眼周纯肤色（来自正面鼻梁采样，保证眨眼上眼睑与脸部无缝融合）
        skin_rgb = meta["views"]["front"].get("skin_rgb", [253.0, 248.0, 246.0])
        self.eye_skin_rgb = np.array(skin_rgb, dtype=np.float32)

        yy, xx = np.mgrid[0:self.size, 0:self.size].astype(np.float32)
        self.gx = xx
        self.gy = yy
        t_head = np.clip((self.neck_y - yy) / (self.size * 0.06) + 0.5, 0.0, 1.0)
        self.head_w = t_head * t_head * (3.0 - 2.0 * t_head)
        t_foot = np.clip((self.foot_y - yy) / max(1.0, self.foot_y), 0.0, 1.0)
        self.anchor_w = t_foot ** 1.4

        # 预计算中心钟形权重与透视曲线，避免每帧重复算 exp/tanh
        nx_c = np.clip((xx - self.cx) / (self.size * 0.24), -1.4, 1.4)
        self._nx_c = nx_c
        self._center_bell = np.exp(-0.9 * nx_c * nx_c).astype(np.float32)
        self._tanh_nx = np.tanh(nx_c * 1.4).astype(np.float32)
        self._rim_edge = np.clip(np.abs(nx_c) - 0.55, 0.0, 1.0).astype(np.float32)
        self._hat_y1 = min(self.size, int(self.size * 0.36))
        self._drop_base = np.clip((yy - self.neck_y * 0.5) / (self.size * 0.6), 0.0, 1.0).astype(np.float32)

        # 柔和地面投影
        rx_s = self.size * 0.21
        ry_s = self.size * 0.042
        cy_s = self.foot_y + self.size * 0.015
        d2 = ((xx - self.cx) / rx_s) ** 2 + ((yy - cy_s) / ry_s) ** 2
        self._shadow_base = np.exp(-d2 * 1.9).astype(np.float32)

    def _load_view(self, src_name: str, angle: float, vmeta: dict, flip: bool) -> LayeredView:
        S = self.size
        img = Image.open(os.path.join(ASSET_DIR, f"{src_name}.png")).convert("RGBA")
        m_img = Image.open(os.path.join(ASSET_DIR, f"{src_name}_mask.png")).convert("RGB")
        if flip:
            img = img.transpose(Image.FLIP_LEFT_RIGHT)
            m_img = m_img.transpose(Image.FLIP_LEFT_RIGHT)

        img = img.resize((S, S), Image.LANCZOS)
        m_img = m_img.resize((S, S), Image.BILINEAR)

        full = np.asarray(img, dtype=np.float32)
        # 转为预乘 RGBA，合成时无需除法
        full[:, :, :3] *= (full[:, :, 3:4] / 255.0)
        m_arr = np.asarray(m_img, dtype=np.float32) / 255.0
        hair_raw = m_arr[:, :, 0]
        cloth_raw = m_arr[:, :, 2]

        yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
        lower_or_side = np.clip((yy - (self.neck_y - self.char_h * 0.10)) / (self.char_h * 0.12), 0.0, 1.0)
        side_out = np.clip((np.abs(xx - self.cx) - self.char_h * 0.17) / (self.char_h * 0.06), 0.0, 1.0)
        bh_mask = hair_raw * np.maximum(lower_or_side, side_out)
        bh_blur = np.asarray(
            Image.fromarray((bh_mask * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(2.0))
        ).astype(np.float32) / 255.0
        back_hair = full * bh_blur[:, :, None]

        hat_zone = np.clip(((self.foot_y - self.char_h * 0.72) - yy) / (self.char_h * 0.08), 0.0, 1.0)
        hat_mask = cloth_raw * hat_zone
        hat_blur = np.asarray(
            Image.fromarray((hat_mask * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(1.2))
        ).astype(np.float32) / 255.0
        hat = full * hat_blur[:, :, None]

        hair_w = np.asarray(
            Image.fromarray((hair_raw * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(2.0))
        ).astype(np.float32) / 255.0

        eyes: list[tuple[float, float, float, float]] = []
        if vmeta.get("has_eyes"):
            for e in vmeta.get("eyes", []):
                ecx = (1.0 - e["cx"]) * S if flip else e["cx"] * S
                eyes.append((ecx, e["cy"] * S, max(2.0, e["rx"] * S), max(2.0, e["ry"] * S)))

        return LayeredView(angle=angle, full=full, back_hair=back_hair, hat=hat, hair_w=hair_w, eyes=eyes)

    @staticmethod
    def _sample(arr: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
        H, W, _ = arr.shape
        valid = (sx >= 0.0) & (sx <= W - 1.0) & (sy >= 0.0) & (sy <= H - 1.0)
        x0 = np.floor(sx).astype(np.int32)
        y0 = np.floor(sy).astype(np.int32)
        wx = (sx - x0)[..., None]
        wy = (sy - y0)[..., None]
        x0c = np.clip(x0, 0, W - 1)
        x1c = np.clip(x0 + 1, 0, W - 1)
        y0c = np.clip(y0, 0, H - 1)
        y1c = np.clip(y0 + 1, 0, H - 1)
        out = (
            (arr[y0c, x0c] * (1.0 - wx) + arr[y0c, x1c] * wx) * (1.0 - wy)
            + (arr[y1c, x0c] * (1.0 - wx) + arr[y1c, x1c] * wx) * wy
        )
        out[~valid] = 0.0
        return out

    @staticmethod
    def _over(dst: np.ndarray, src: np.ndarray) -> np.ndarray:
        """预乘 RGBA 合成（src over dst），零除法极速版。"""
        inv_sa = 1.0 - src[:, :, 3:4] * (1.0 / 255.0)
        return src + dst * inv_sa

    def _render_view(
        self,
        view: LayeredView,
        d_yaw_deg: float,
        pitch_deg: float,
        roll_deg: float,
        breath: float,
        hair_sway: float,
        stretch: float,
        blink: float,
        bob: float,
        phase: float,
        blush: float,
        walk_phase: float = 0.0,
        eye_x: float = 0.0,
        eye_y: float = 0.0,
        is_peek: bool = False,
        head_only: bool = False,
    ) -> np.ndarray:
        S = self.size
        sin_y = math.sin(math.radians(d_yaw_deg))
        sin_p = math.sin(math.radians(pitch_deg))
        # head_only 模式（待机跟随鼠标）仅头部轻微收缩/转向，全身转圈/散步时头身完全同步
        cos_y_raw = max(0.70, math.cos(math.radians(d_yaw_deg * 0.72)))
        cos_y = (1.0 - (1.0 - cos_y_raw) * self.head_w) if head_only else cos_y_raw

        sy_scale = 1.0 + stretch * 0.08
        sx_scale = (1.0 - stretch * 0.05) * cos_y
        dx = (self.gx - self.cx) / sx_scale
        dy = (self.gy - bob * S * 0.022 - self.foot_y) / sy_scale + self.foot_y - self.neck_y

        # 歪头（仅脖子以上平滑旋转）
        if abs(roll_deg) > 0.05:
            r = math.radians(roll_deg) * self.head_w
            cr, sr = np.cos(r), np.sin(r)
            rx = dx * cr + dy * sr
            ry = -dx * sr + dy * cr
        else:
            rx, ry = dx, dy

        # 呼吸起伏
        ry = ry - breath * S * 0.004 * (1.0 - self.head_w) * self.anchor_w

        sx_base = self.cx + rx
        sy_base = self.neck_y + ry

        # 1. 后发层（适度反向 2.5D 视差 + 滞后弹簧飘动，避免侧边露底）
        wave = math.sin(phase) * 0.004 * S
        w_bh = self.head_w if head_only else 1.0
        bh_dx = -sin_y * S * 0.018 * w_bh + (hair_sway * S * 0.016 + wave) * (0.3 + 0.7 * self._drop_base)
        bh_dy = sin_p * S * 0.016 * w_bh
        layer_bh = self._sample(view.back_hair, sx_base - bh_dx, sy_base - bh_dy)

        # 2. Live2D 球面五官 3D 转向形变
        turn_w = self.head_w if head_only else (0.55 + 0.45 * self.head_w)
        persp_x = 1.0 - 0.14 * sin_y * self._tanh_nx * turn_w
        face_shift_x = sin_y * S * (0.014 + 0.036 * self._center_bell) * turn_w
        face_shift_y = -sin_p * S * (0.014 + 0.024 * self._center_bell) * self.head_w

        sx_m = self.cx + (sx_base - self.cx) * persp_x - face_shift_x
        sy_m = sy_base - face_shift_y

        # 走路动作：脚步前后交替迈步抬脚 + 裙摆微摆（避免散步像平移）
        if abs(walk_phase) > 1e-4:
            step_s = math.sin(walk_phase)
            # 脚部区域掩膜（底部 12% 高度）
            foot_zone = np.clip((sy_base - (self.foot_y - self.char_h * 0.12)) / (self.char_h * 0.05), 0.0, 1.0)
            # 按左右半区错开两只脚的迈步方向（一只往前迈并抬起，另一只往后蹬）
            is_front_foot = np.tanh((sx_base - self.cx) / (S * 0.04))
            stride_x = step_s * is_front_foot * (S * 0.028) * foot_zone
            lift_y = np.maximum(0.0, step_s * is_front_foot) * (S * 0.022) * foot_zone
            # 裙摆与衣角随步态轻微前后摆动
            skirt_zone = np.clip((sy_base - self.neck_y) / (self.char_h * 0.45), 0.0, 1.0) * (1.0 - foot_zone)
            skirt_sway = math.sin(walk_phase) * (S * 0.012) * skirt_zone
            sx_m = sx_m - stride_x - skirt_sway
            sy_m = sy_m + lift_y

        # 局部发丝飘动
        if abs(hair_sway) > 1e-3 or abs(phase) > 1e-4:
            sxi = np.clip(sx_m, 0, S - 1).astype(np.int32)
            syi = np.clip(sy_m, 0, S - 1).astype(np.int32)
            hw = view.hair_w[syi, sxi]
            sx_m = sx_m - hw * (hair_sway * S * 0.015 + wave * 0.6) * (0.2 + 0.8 * self._drop_base)

        # 眼神追踪：正常形态保持温和防变形；仅贴墙 peek 放大移动幅度
        if (abs(eye_x) > 0.02 or abs(eye_y) > 0.02) and view.eyes and blink < 0.7:
            if is_peek:
                ex_off = eye_x * (S * 0.0115)
                ey_off = eye_y * (S * 0.0065)
                rx_m, ry_m, y_sh = 0.62, 0.50, 0.14
            else:
                ex_off = eye_x * (S * 0.0045)
                ey_off = eye_y * (S * 0.0025)
                rx_m, ry_m, y_sh = 0.52, 0.44, 0.10
            for ecx, ecy, erx, ery in view.eyes:
                icy = ecy + ery * y_sh
                d4 = ((sx_m - ecx) / (erx * rx_m)) ** 4 + ((sy_m - icy) / (ery * ry_m)) ** 4
                wi = np.exp(-d4 * 2.5) * (1.0 - blink)
                sx_m = sx_m - ex_off * wi
                sy_m = sy_m - ey_off * wi

        layer_main = self._sample(view.full, sx_m, sy_m)

        # 自然眨眼：纯肤色上眼睑平滑盖下 + 柔和弧形闭眼睫毛线
        if blink > 0.05 and view.eyes:
            alpha_n = layer_main[:, :, 3:4] * (1.0 / 255.0)
            lash_col = np.array([46.0, 34.0, 82.0], dtype=np.float32)
            for ecx, ecy, erx, ery in view.eyes:
                # y_top 放到上睫毛上方皮肤区，横向覆盖到眼尾睫毛，彻底盖掉原画上睫毛
                # 右眼略偏高（y~0.336起睫毛），y_top 设到 ecy - ery * 1.80 确保双眼上睫毛彻底盖净
                y_top = ecy - ery * 1.80
                y_close = ecy + ery * 1.05
                dx_n = np.clip((sx_m - ecx) / (erx * 1.15), -1.2, 1.2)
                arch = (1.0 - dx_n * dx_n * 0.65) * (ery * 0.22) * blink
                lid_y = y_top + (y_close - y_top) * blink + arch * 0.25

                # 保护亮紫发刘海尖端（R > 158 且在瞳孔高光上方），同时把暗紫上睫毛完整盖掉
                is_bright_hair = (
                    (layer_main[:, :, 2] > layer_main[:, :, 0] + 25.0)
                    & (layer_main[:, :, 0] > 158.0 * alpha_n[:, :, 0])
                    & (sy_m < ecy - ery * 0.45)
                )
                not_hair = ~is_bright_hair
                in_x = np.exp(-(dx_n ** 6) * 1.2)
                in_lid = np.clip((lid_y - sy_m) / 1.2, 0.0, 1.0) * np.clip((sy_m - y_top) / 1.0, 0.0, 1.0) * in_x * not_hair
                if np.any(in_lid > 0.01):
                    w_lid = (in_lid * min(1.0, blink * 1.25))[:, :, None]
                    layer_main[:, :, :3] = layer_main[:, :, :3] * (1.0 - w_lid) + (self.eye_skin_rgb[None, None, :] * alpha_n) * w_lid

                # 闭眼睫毛线宽度收在眼眶内
                dx_lash = np.clip((sx_m - ecx) / (erx * 0.85), -1.2, 1.2)
                in_lash_x = np.exp(-(dx_lash ** 4) * 2.2)
                lash_d = np.abs(sy_m - lid_y)
                lash_w = np.exp(-(lash_d / max(1.0, S * 0.007)) ** 2) * in_lash_x * min(1.0, blink * 1.35)
                if np.any(lash_w > 0.01):
                    wl = lash_w[:, :, None]
                    layer_main[:, :, :3] = layer_main[:, :, :3] * (1.0 - wl) + (lash_col[None, None, :] * alpha_n) * wl

        # 2.5D 转向立体明暗与轮廓高光（预乘 RGB 需乘 alpha）
        if abs(sin_y) > 0.03:
            side_shade = 1.0 + 0.08 * sin_y * self._tanh_nx
            alpha_n = layer_main[:, :, 3:4] * (1.0 / 255.0)
            rim_amt = self._rim_edge[:, :, None] * alpha_n * (abs(sin_y) * 0.22)
            layer_main[:, :, :3] = np.clip(
                layer_main[:, :, :3] * side_shade[:, :, None] + rim_amt * np.array([170.0, 160.0, 255.0], dtype=np.float32),
                0.0, 255.0,
            )

        if blush > 0.02 and view.eyes:
            alpha_1 = layer_main[:, :, 3] * (1.0 / 255.0)
            for ecx, ecy, erx, ery in view.eyes:
                by = ecy + ery * 1.35
                d2 = ((sx_m - ecx) / (erx * 1.4)) ** 2 + ((sy_m - by) / (ery * 0.7)) ** 2
                bw = np.exp(-d2 * 2.0) * blush * 0.35
                layer_main[:, :, 0] = layer_main[:, :, 0] * (1.0 - bw) + 255.0 * alpha_1 * bw
                layer_main[:, :, 1] = layer_main[:, :, 1] * (1.0 - bw) + 135.0 * alpha_1 * bw
                layer_main[:, :, 2] = layer_main[:, :, 2] * (1.0 - bw) + 160.0 * alpha_1 * bw

        out = self._over(layer_bh, layer_main)

        # 3. 帽子前景层（仅采样顶部 36% 区域，省去 64% 计算量）
        hy1 = self._hat_y1
        hat_dx = sin_y * S * 0.020
        hat_dy = -sin_p * S * 0.018
        layer_hat_top = self._sample(view.hat, sx_base[:hy1] - hat_dx, sy_base[:hy1] - hat_dy)
        out[:hy1] = self._over(out[:hy1], layer_hat_top)
        return out

    def _render_fg_for_pose(self, y: float, pose: str, common: dict) -> np.ndarray:
        # 专属动作/表情立绘（eat / happy / drag / sleep / dance / peek / music / note）
        if pose != "default" and pose in self.poses and abs(y) < 42.0:
            c = dict(common, is_peek=(pose in ("peek", "peek_right")))
            return self._render_view(self.poses[pose], d_yaw_deg=y, **c)

        if -90.0 <= y <= 0.0:
            v_a, ang_a = self.views["front"], 0.0
            v_b, ang_b = self.views["side_left"], -90.0
            t_raw = -y / 90.0
        elif 0.0 < y <= 90.0:
            v_a, ang_a = self.views["front"], 0.0
            v_b, ang_b = self.views["side_right"], 90.0
            t_raw = y / 90.0
        elif -180.0 <= y < -90.0:
            v_a, ang_a = self.views["side_left"], -90.0
            v_b, ang_b = self.views["back"], -180.0
            t_raw = (-y - 90.0) / 90.0
        else:
            v_a, ang_a = self.views["side_right"], 90.0
            v_b, ang_b = self.views["back"], 180.0
            t_raw = (y - 90.0) / 90.0

        w_b = _smoothstep((t_raw - 0.48) / 0.04)
        w_a = 1.0 - w_b

        if w_b < 0.01:
            return self._render_view(v_a, d_yaw_deg=y - ang_a, **common)
        elif w_a < 0.01:
            return self._render_view(v_b, d_yaw_deg=y - ang_b, **common)
        fa = self._render_view(v_a, d_yaw_deg=y - ang_a, **common)
        fb = self._render_view(v_b, d_yaw_deg=y - ang_b, **common)
        return fa * w_a + fb * w_b

    def render(
        self,
        yaw: float = 0.0,
        pitch: float = 0.0,
        roll: float = 0.0,
        breath: float = 0.0,
        hair_sway: float = 0.0,
        stretch: float = 0.0,
        blink: float = 0.0,
        bob: float = 0.0,
        phase: float = 0.0,
        blush: float = 0.0,
        shadow_alpha: float = 1.0,
        walk_phase: float = 0.0,
        eye_x: float = 0.0,
        eye_y: float = 0.0,
        pose: str = "default",
        prev_pose: str = "default",
        pose_blend: float = 1.0,
        head_only: bool = False,
    ) -> Image.Image:
        y = _norm_angle(yaw)

        common = dict(
            pitch_deg=pitch, roll_deg=roll, breath=breath,
            hair_sway=hair_sway, stretch=stretch, blink=blink,
            bob=bob, phase=phase, blush=blush, walk_phase=walk_phase,
            eye_x=eye_x, eye_y=eye_y, head_only=head_only,
        )

        if pose_blend < 0.99 and prev_pose != pose:
            w = _smoothstep(pose_blend)
            fg_prev = self._render_fg_for_pose(y, prev_pose, common)
            fg_curr = self._render_fg_for_pose(y, pose, common)
            fg = fg_prev * (1.0 - w) + fg_curr * w
        else:
            fg = self._render_fg_for_pose(y, pose, common)

        # 底部柔和地面投影（预乘合成）
        if shadow_alpha > 0.02:
            sh_a = self._shadow_base * (84.0 * shadow_alpha * max(0.4, 1.0 - bob * 0.5))
            inv_fg = 1.0 - fg[:, :, 3] * (1.0 / 255.0)
            sh_w = sh_a * inv_fg
            fg[:, :, 0] += (22.0 / 255.0) * sh_w
            fg[:, :, 1] += (16.0 / 255.0) * sh_w
            fg[:, :, 2] += (48.0 / 255.0) * sh_w
            fg[:, :, 3] += sh_w

        # 解预乘还原 RGBA 并缩放到目标显示尺寸
        a = fg[:, :, 3:4]
        out = np.zeros_like(fg)
        m = a[:, :, 0] > 1.0
        out[m, :3] = np.clip(fg[m, :3] / (a[m] * (1.0 / 255.0)), 0.0, 255.0)
        out[:, :, 3] = np.clip(fg[:, :, 3], 0.0, 255.0)
        img = Image.fromarray(out.astype(np.uint8), "RGBA")
        if self.out_size != self.size:
            img = img.resize((self.out_size, self.out_size), Image.BILINEAR)
        return img
