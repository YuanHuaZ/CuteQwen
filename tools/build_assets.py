# -*- coding: utf-8 -*-
"""从三视图提取 正视图 / 侧视图 / 背视图，对齐身体中轴并生成伪 3D 深度图与语义掩膜。

输出到 assets/pseudo3d/：
  front.png, side.png, back.png             RGBA 440x440，已去白边、中轴与脚底对齐
  front_depth.png, side_depth.png, back_depth.png  8-bit 2.5D 深度图
  front_mask.png, side_mask.png, back_mask.png     RGB 语义掩膜 (R=头发, G=皮肤, B=服饰)
  meta.json                                 眼睛位置、头颈分界、中轴等元数据
"""

from __future__ import annotations

import json
import os
from collections import deque

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHEET = os.path.join(ROOT, "素材", "紫罗兰梦境少女三视图.png")
ACTION_SHEET = os.path.join(ROOT, "素材", "动作表情图.jpg")
EXTRA_SHEET = os.path.join(ROOT, "素材", "扩展动作图.jpg")
CODING_IMG = os.path.join(ROOT, "素材", "敲代码.jpg")
OUT_DIR = os.path.join(ROOT, "assets", "pseudo3d")

CANVAS_SIZE = 440
CHAR_HEIGHT = 376
FOOT_Y = 406


def split_views(im: Image.Image) -> list[tuple[int, int]]:
    """按列非白像素把三视图切分为 [front, side, back]。"""
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    fg = a.min(axis=2) < 238
    col = fg.sum(axis=0)
    on = col > 4
    runs, start = [], None
    for x, v in enumerate(on):
        if v and start is None:
            start = x
        elif not v and start is not None:
            if x - start > im.width * 0.05:
                runs.append((start, x))
            start = None
    if start is not None and im.width - start > im.width * 0.05:
        runs.append((start, im.width))
    return runs


def cutout_defringe(im: Image.Image) -> Image.Image:
    """四边泛洪抠图 + 边缘去白边（去色污染）。"""
    rgb = np.asarray(im.convert("RGB")).astype(np.int16)
    h, w, _ = rgb.shape
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    # 纯白/近白低饱和背景
    is_bg = (mn > 236) & ((mx - mn) < 24)

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and is_bg[ny, nx] and not visited[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    alpha_raw = np.where(visited, 0, 255).astype(np.uint8)
    # 轻微羽化以消除锯齿
    alpha_img = Image.fromarray(alpha_raw).filter(ImageFilter.GaussianBlur(0.6))
    alpha = np.asarray(alpha_img).astype(np.float32)

    # 边缘去白边：用邻近不透明像素颜色替换混入的白色背景
    rgb_f = rgb.astype(np.float32)
    edge = (alpha > 0) & (alpha < 245)
    if np.any(edge):
        # 用轻微膨胀的前景均值填补半透明边缘色
        fg_mask = alpha >= 245
        solid_rgb = rgb_f.copy()
        solid_rgb[~fg_mask] = 0
        # 3x3 邻域前景平均
        pad_rgb = np.pad(solid_rgb, ((1, 1), (1, 1), (0, 0)), mode="edge")
        pad_m = np.pad(fg_mask.astype(np.float32), ((1, 1), (1, 1)), mode="edge")
        acc_rgb = np.zeros_like(rgb_f)
        acc_w = np.zeros((h, w), dtype=np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                acc_rgb += pad_rgb[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
                acc_w += pad_m[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
        valid = edge & (acc_w > 0)
        rgb_f[valid] = acc_rgb[valid] / acc_w[valid, None]

    # 对极低 alpha 裁掉避免脏点
    alpha[alpha < 12] = 0
    rgba = np.dstack([np.clip(rgb_f, 0, 255), np.clip(alpha, 0, 255)]).astype(np.uint8)
    out = Image.fromarray(rgba, "RGBA")
    bbox = out.getbbox()
    return out.crop(bbox) if bbox else out


def find_body_axis_x(rgba: Image.Image, view_name: str) -> float:
    """找人物的垂直旋转中轴 x（以脚底/鞋子和头部中心为准，避免侧视图长发拖尾偏心）。"""
    a = np.asarray(rgba)
    alpha = a[:, :, 3] > 80
    h, w = alpha.shape

    # 脚部区域 (91% ~ 99% 高度) 的质心
    y0, y1 = int(h * 0.91), int(h * 0.99)
    ys_f, xs_f = np.where(alpha[y0:y1, :])
    foot_cx = float(xs_f.mean()) if len(xs_f) > 10 else w / 2.0

    # 头部/帽子区域 (8% ~ 38% 高度) 的质心
    y2, y3 = int(h * 0.08), int(h * 0.38)
    ys_h, xs_h = np.where(alpha[y2:y3, :])
    head_cx = float(xs_h.mean()) if len(xs_h) > 10 else w / 2.0

    if view_name == "side":
        # 侧视图脚在偏前位置，头部质心包含后发会略偏右，取脚部中心偏向头部少量
        return foot_cx * 0.72 + head_cx * 0.28
    return foot_cx * 0.55 + head_cx * 0.45


def _measure_head_width(rgba: Image.Image) -> float:
    """测量头部宽度（y 在 18%~36% 高度区间的中位水平跨度），用于统一各动作缩放比例。"""
    a = np.asarray(rgba)[:, :, 3] > 80
    h, _ = a.shape
    widths = []
    for y in range(int(h * 0.18), int(h * 0.36)):
        xs = np.where(a[y])[0]
        if len(xs) > 10:
            widths.append(float(xs.max() - xs.min()))
    return float(np.median(widths)) if widths else float(rgba.width) * 0.6


def _drop_stray_islands(sprite: Image.Image, zone: str = "top") -> Image.Image:
    """用连通域去掉顶部或底部边缘混入的相邻行碎块。"""
    a = np.asarray(sprite)[:, :, 3] > 20
    h, w = a.shape
    comp = np.zeros((h, w), dtype=np.int32)
    cid = 0
    areas: list[int] = [0]
    min_ys: list[int] = [0]
    max_ys: list[int] = [0]
    for y0 in range(h):
        for x0 in range(w):
            if a[y0, x0] and comp[y0, x0] == 0:
                cid += 1
                q = deque([(y0, x0)])
                comp[y0, x0] = cid
                cnt = 0
                my, mxy = y0, y0
                while q:
                    cy, cx = q.popleft()
                    cnt += 1
                    if cy < my:
                        my = cy
                    if cy > mxy:
                        mxy = cy
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and a[ny, nx] and comp[ny, nx] == 0:
                            comp[ny, nx] = cid
                            q.append((ny, nx))
                areas.append(cnt)
                min_ys.append(my)
                max_ys.append(mxy)
    if cid <= 1:
        return sprite
    main_id = int(np.argmax(areas[1:])) + 1
    main_area = areas[main_id]
    keep = np.zeros((h, w), dtype=bool)
    for i in range(1, cid + 1):
        if zone == "top" and min_ys[i] < int(h * 0.24) and areas[i] < main_area * 0.08:
            continue
        if zone == "bottom" and max_ys[i] > int(h * 0.76) and areas[i] < main_area * 0.08:
            continue
        keep |= (comp == i)
    arr = np.asarray(sprite).copy()
    arr[~keep, 3] = 0
    out = Image.fromarray(arr, "RGBA")
    bbox = out.getbbox()
    return out.crop(bbox) if bbox else out


def place_on_canvas(sprite: Image.Image, view_name: str, fixed_scale: float | None = None) -> tuple[Image.Image, dict]:
    """把抠好的视图按统一缩放比放置到画布中，中轴对齐画布中心、脚底对齐 FOOT_Y。"""
    scale = fixed_scale if fixed_scale is not None else (CHAR_HEIGHT / sprite.height)
    nw = max(8, int(round(sprite.width * scale)))
    nh = max(8, int(round(sprite.height * scale)))
    resized = sprite.resize((nw, nh), Image.LANCZOS)

    axis_x = find_body_axis_x(resized, view_name)
    paste_x = int(round(CANVAS_SIZE / 2.0 - axis_x))
    paste_y = FOOT_Y - nh

    canvas = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    canvas.paste(resized, (paste_x, paste_y), resized)
    info = {
        "axis_x": CANVAS_SIZE / 2.0,
        "top_y": paste_y,
        "foot_y": FOOT_Y,
        "char_w": nw,
        "char_h": nh,
    }
    return canvas, info


def compute_masks(canvas: Image.Image) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """计算语义掩膜: hair, skin, cloth (bool arrays)."""
    arr = np.asarray(canvas)
    alpha = arr[:, :, 3] > 64
    rgb = arr[:, :, :3].astype(np.float32) / 255.0
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    V = mx
    S = np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    R, G, B = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

    # 蓝紫发：B 明显大于 R，饱和度适中，亮度较高（排除深靛外袍）
    hair = alpha & ((B - R) > 0.055) & (S > 0.12) & (V > 0.43)
    # 皮肤：暖色调（脸、手、脚踝）
    skin = alpha & ((R - B) > 0.055) & (V > 0.58) & (G > 0.42)
    cloth = alpha & ~hair & ~skin
    return hair, skin, cloth


def fast_distance_inflate(alpha_mask: np.ndarray) -> np.ndarray:
    """用多尺度盒式模糊近似计算轮廓内膨胀高度场（无需 scipy/cv2，纯 numpy/PIL）。"""
    m = alpha_mask.astype(np.float32)
    img = Image.fromarray((m * 255).astype(np.uint8), "L")
    # 叠加多个半径的高斯模糊，得到平滑的“枕头”体积感
    acc = np.zeros_like(m)
    weights = [(4, 0.25), (10, 0.35), (22, 0.40)]
    for r, w in weights:
        b = np.asarray(img.filter(ImageFilter.GaussianBlur(r))).astype(np.float32) / 255.0
        acc += b * w
    # 只保留内部并做开方增强立体弧度
    acc *= m
    mx = acc.max()
    if mx > 1e-6:
        acc /= mx
    return np.sqrt(np.clip(acc, 0.0, 1.0))


def build_depth_map(
    canvas: Image.Image,
    hair: np.ndarray,
    skin: np.ndarray,
    cloth: np.ndarray,
    view_name: str,
) -> np.ndarray:
    """生成 2.5D 深度图 [0, 1]，1.0 表示最靠近镜头。"""
    arr = np.asarray(canvas)
    alpha = arr[:, :, 3] > 32
    H, W = alpha.shape

    # 1. 基础轮廓膨胀体积
    inflate = fast_distance_inflate(alpha)

    # 2. 头部球体 + 裙摆圆锥几何先验
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx = W / 2.0
    head_cy = FOOT_Y - CHAR_HEIGHT * 0.68
    head_r = CHAR_HEIGHT * 0.24
    d_head2 = ((xx - cx) / head_r) ** 2 + ((yy - head_cy) / (head_r * 0.92)) ** 2
    sphere_head = np.sqrt(np.clip(1.0 - d_head2, 0.0, 1.0))

    # 身体/裙摆圆柱-圆锥深度
    body_r = CHAR_HEIGHT * 0.22 + np.clip((yy - head_cy) / CHAR_HEIGHT, 0.0, 1.0) * (CHAR_HEIGHT * 0.10)
    d_body2 = ((xx - cx) / np.maximum(body_r, 1.0)) ** 2
    cyl_body = np.sqrt(np.clip(1.0 - d_body2, 0.0, 1.0)) * np.clip((yy - head_cy) / (CHAR_HEIGHT * 0.2), 0.0, 1.0)

    geom = np.maximum(sphere_head * 0.95, cyl_body * 0.80)

    # 3. 语义前后层偏移（使用平滑垂直过渡，避免颈部出现硬分界线）
    neck_y = FOOT_Y - CHAR_HEIGHT * 0.47
    t_upper = np.clip((neck_y - yy) / (CHAR_HEIGHT * 0.10) + 0.5, 0.0, 1.0)
    upper_w = t_upper * t_upper * (3.0 - 2.0 * t_upper)
    lower_w = 1.0 - upper_w

    layer = np.zeros((H, W), dtype=np.float32)
    if view_name == "front":
        # 脸部、前刘海、小圆帽、前胸饰品更靠前；下半身两侧散开的后发更靠后
        layer += (skin.astype(np.float32) * upper_w) * 0.22
        layer += (cloth.astype(np.float32) * upper_w) * 0.14
        layer += (cloth.astype(np.float32) * lower_w) * 0.08
        layer -= (hair.astype(np.float32) * lower_w) * 0.18
        layer += (hair.astype(np.float32) * upper_w) * 0.05
    elif view_name == "side":
        # 侧视图：靠前（左侧）的脸/前襟靠前，靠后（右侧）的长发靠后
        front_bias = np.clip((cx - xx) / (CHAR_HEIGHT * 0.25), -0.20, 0.22)
        layer += front_bias
        layer[skin] += 0.12
    else:  # back
        # 背视图：后发卷发与背影大袖外袍最靠前
        layer[hair] += 0.14
        layer += (cloth.astype(np.float32) * lower_w) * 0.10

    # 对语义层做一次温和模糊，消除材质边界的台阶感
    layer_img = Image.fromarray(np.clip((layer + 0.5) * 255.0, 0, 255).astype(np.uint8), "L")
    layer = np.asarray(layer_img.filter(ImageFilter.GaussianBlur(4.0))).astype(np.float32) / 255.0 - 0.5

    depth = (inflate * 0.50 + geom * 0.50 + layer) * alpha.astype(np.float32)
    # 平滑深度图避免硬跳变
    depth_u8 = np.clip(depth * 220.0 + 20.0, 0, 255).astype(np.uint8)
    depth_u8[~alpha] = 0
    depth_img = Image.fromarray(depth_u8, "L").filter(ImageFilter.GaussianBlur(2.2))
    depth_out = np.asarray(depth_img).astype(np.float32)
    depth_out[~alpha] = 0.0
    return np.clip(depth_out, 0, 255).astype(np.uint8)


def detect_eyes(canvas: Image.Image, skin: np.ndarray, view_name: str) -> dict:
    """精确检测眼睛位置（先定位脸部皮肤框，再按暗色上睫毛峰值定位眼睛中心）。"""
    H, W = skin.shape
    upper_skin = skin.copy()
    upper_skin[int(FOOT_Y - CHAR_HEIGHT * 0.48):, :] = False
    ys, xs = np.where(upper_skin)
    if len(ys) < 30:
        return {"has_eyes": False}
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    fw = max(1, x1 - x0)
    fh = max(1, y1 - y0)

    rgb = np.asarray(canvas)[:, :, :3]
    dark = (rgb.max(axis=2) < 125) & (np.asarray(canvas)[:, :, 3] > 200)
    # 在脸部中下段找上睫毛暗色行峰值
    sy0 = y0 + int(fh * 0.42)
    sy1 = y0 + int(fh * 0.78)
    row_dark = dark[sy0:sy1, x0:x1].sum(axis=1)
    lash_y = sy0 + int(np.argmax(row_dark)) if len(row_dark) else (y0 + int(fh * 0.58))
    eye_h = max(10, int(CHAR_HEIGHT * 0.058))
    eye_cy = (lash_y + eye_h * 0.46) / H
    ry = (eye_h * 0.55) / H

    if view_name == "front":
        band = dark[max(0, lash_y - 4):min(H, lash_y + 8), :]
        x_mid = (x0 + x1) // 2
        lx_cols = np.where(band[:, x0 + int(fw * 0.14):x_mid - 4].sum(axis=0) >= 2)[0]
        rx_cols = np.where(band[:, x_mid + 4:x1 - int(fw * 0.14)].sum(axis=0) >= 2)[0]
        lcx = (x0 + int(fw * 0.14) + float(lx_cols.mean())) / W if len(lx_cols) > 2 else (x0 + fw * 0.34) / W
        rcx = (x_mid + 4 + float(rx_cols.mean())) / W if len(rx_cols) > 2 else (x0 + fw * 0.66) / W
        rx = fw * 0.125 / W
        face_cx = int((lcx + rcx) * 0.5 * W)
        skin_px = rgb[min(H - 1, lash_y + 12), face_cx].tolist()
        return {
            "has_eyes": True,
            "skin_rgb": skin_px,
            "eyes": [
                {"cx": lcx, "cy": eye_cy, "rx": rx, "ry": ry},
                {"cx": rcx, "cy": eye_cy, "rx": rx, "ry": ry},
            ],
        }
    elif view_name == "side":
        cx = (x0 + fw * 0.36) / W
        return {
            "has_eyes": True,
            "eyes": [
                {"cx": cx, "cy": eye_cy, "rx": fw * 0.16 / W, "ry": ry},
            ],
        }
    return {"has_eyes": False}


def main():
    sheet = Image.open(SHEET).convert("RGB")
    runs = split_views(sheet)
    if len(runs) < 3:
        raise RuntimeError(f"期望在三视图中检测到 3 个视图，实际只检测到 {len(runs)} 个")

    os.makedirs(OUT_DIR, exist_ok=True)
    names = ["front", "side", "back"]
    meta = {
        "canvas_size": CANVAS_SIZE,
        "char_height": CHAR_HEIGHT,
        "foot_y": FOOT_Y,
        "views": {},
    }

    front_head_w = None
    for name, (x0, x1) in zip(names, runs[:3]):
        crop = sheet.crop((max(0, x0 - 12), 0, min(sheet.width, x1 + 12), sheet.height))
        sprite = cutout_defringe(crop)
        canvas, info = place_on_canvas(sprite, name)
        if name == "front":
            front_head_w = _measure_head_width(canvas)
        hair, skin, cloth = compute_masks(canvas)
        depth = build_depth_map(canvas, hair, skin, cloth, name)

        canvas.save(os.path.join(OUT_DIR, f"{name}.png"))
        Image.fromarray(depth, "L").save(os.path.join(OUT_DIR, f"{name}_depth.png"))

        masks = np.dstack([
            (hair.astype(np.uint8) * 255),
            (skin.astype(np.uint8) * 255),
            (cloth.astype(np.uint8) * 255),
        ])
        Image.fromarray(masks, "RGB").save(os.path.join(OUT_DIR, f"{name}_mask.png"))

        eye_info = detect_eyes(canvas, skin, name)
        info.update(eye_info)
        meta["views"][name] = info
        print(f"[{name}] size={sprite.size} -> canvas={canvas.size}, eyes={eye_info.get('has_eyes')}")

    # ---- 提取 5 个动作表情（eat, happy, drag, sleep, dance）----
    if os.path.exists(ACTION_SHEET):
        asheet = Image.open(ACTION_SHEET).convert("RGB")
        aa = np.asarray(asheet)
        fg = aa.min(axis=2) < 235
        row_sum = fg.sum(axis=1)
        ymid = int(np.argmin(row_sum[int(asheet.height * 0.35):int(asheet.height * 0.60)])) + int(asheet.height * 0.35)

        def _row_runs(y0: int, y1: int):
            col = fg[y0:y1].sum(axis=0) > 4
            rs, st = [], None
            for x, v in enumerate(col):
                if v and st is None:
                    st = x
                elif not v and st is not None:
                    if x - st > 50:
                        rs.append((st, x))
                    st = None
            if st is not None and asheet.width - st > 50:
                rs.append((st, asheet.width))
            return rs

        top_runs = _row_runs(0, ymid)
        bot_runs = _row_runs(ymid + 14, asheet.height)
        pose_crops = []
        # 上行往下多留 20px 以完整保留鞋子，下行往上多留 8px 保留帽子
        top_y1 = min(asheet.height, ymid + 20)
        bot_y0 = max(0, ymid - 8)
        if len(top_runs) >= 2:
            pose_crops.append(("eat", "bottom", (max(0, top_runs[0][0] - 8), 0, min(asheet.width, top_runs[0][1] + 8), top_y1)))
            pose_crops.append(("happy", "bottom", (max(0, top_runs[1][0] - 8), 0, min(asheet.width, top_runs[1][1] + 8), top_y1)))
        if len(bot_runs) >= 3:
            pose_crops.append(("drag", "top", (max(0, bot_runs[0][0] - 8), bot_y0, min(asheet.width, bot_runs[0][1] + 8), asheet.height)))
            pose_crops.append(("sleep", "top", (max(0, bot_runs[1][0] - 8), bot_y0, min(asheet.width, bot_runs[1][1] + 8), asheet.height)))
            pose_crops.append(("dance", "top", (max(0, bot_runs[2][0] - 8), bot_y0, min(asheet.width, bot_runs[2][1] + 8), asheet.height)))

        # 先抠图去碎块，并以直立站姿 sleep 的高度算出整张图统一的缩放比例，保证 5 个动作大小完全一致
        extracted = {}
        for pname, zone, box in pose_crops:
            crop = asheet.crop(box)
            extracted[pname] = _drop_stray_islands(cutout_defringe(crop), zone=zone)

        # 上行 (eat/happy) 在原画中略小一档，用自身直立高度对齐 CHAR_HEIGHT；下行 (drag/sleep/dance) 用 sleep 高度对齐 CHAR_HEIGHT
        top_ref_h = max((extracted[k].height for k in ("eat", "happy") if k in extracted), default=CHAR_HEIGHT)
        bot_ref_h = extracted["sleep"].height if "sleep" in extracted else CHAR_HEIGHT
        top_scale = CHAR_HEIGHT / max(1, top_ref_h)
        bot_scale = CHAR_HEIGHT / max(1, bot_ref_h)

        meta["poses"] = {}
        for pname, sprite in extracted.items():
            sc = top_scale if pname in ("eat", "happy") else bot_scale
            canvas, info = place_on_canvas(sprite, "front", fixed_scale=sc)
            hair, skin, cloth = compute_masks(canvas)
            canvas.save(os.path.join(OUT_DIR, f"{pname}.png"))
            masks = np.dstack([
                (hair.astype(np.uint8) * 255),
                (skin.astype(np.uint8) * 255),
                (cloth.astype(np.uint8) * 255),
            ])
            Image.fromarray(masks, "RGB").save(os.path.join(OUT_DIR, f"{pname}_mask.png"))
            # 只有 drag / dance 是睁眼状态，需要保留眼神追踪/眨眼；eat/happy/sleep 原画已是闭眼/笑眼
            if pname in ("drag", "dance"):
                info.update(detect_eyes(canvas, skin, "front"))
            else:
                info["has_eyes"] = False
            meta["poses"][pname] = info
            print(f"[pose:{pname}] size={sprite.size} -> canvas={canvas.size}, eyes={info.get('has_eyes')}")

    # ---- 提取 3 个扩展动作（peek, music, note）----
    if os.path.exists(EXTRA_SHEET):
        esheet = Image.open(EXTRA_SHEET).convert("RGB")
        eruns = split_views(esheet)
        if len(eruns) >= 3:
            ext_extracted = {}
            for ename, (x0, x1) in zip(("peek", "music", "note"), eruns[:3]):
                crop = esheet.crop((max(0, x0 - 6), 0, min(esheet.width, x1 + 6), esheet.height))
                ext_extracted[ename] = cutout_defringe(crop)
            ext_ref_h = ext_extracted["note"].height
            ext_scale = CHAR_HEIGHT / max(1, ext_ref_h)

            meta.setdefault("poses", {})
            for ename, sprite in ext_extracted.items():
                if ename == "peek":
                    # peek 贴左边缘 x=0 放置，方便贴边时齐平屏幕左侧
                    nw = max(8, int(round(sprite.width * ext_scale)))
                    nh = max(8, int(round(sprite.height * ext_scale)))
                    resized = sprite.resize((nw, nh), Image.LANCZOS)
                    canvas = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
                    paste_y = FOOT_Y - nh
                    canvas.paste(resized, (0, paste_y), resized)
                    info = {"axis_x": nw / 2.0, "top_y": paste_y, "foot_y": FOOT_Y, "char_w": nw, "char_h": nh}
                else:
                    canvas, info = place_on_canvas(sprite, "front", fixed_scale=ext_scale)

                hair, skin, cloth = compute_masks(canvas)
                canvas.save(os.path.join(OUT_DIR, f"{ename}.png"))
                masks = np.dstack([
                    (hair.astype(np.uint8) * 255),
                    (skin.astype(np.uint8) * 255),
                    (cloth.astype(np.uint8) * 255),
                ])
                Image.fromarray(masks, "RGB").save(os.path.join(OUT_DIR, f"{ename}_mask.png"))
                if ename == "note":
                    info.update(detect_eyes(canvas, skin, "front"))
                elif ename == "peek":
                    # peek 是半边脸，直接在上半区暗色睫毛/瞳仁质心定位那只睁开的眼睛
                    rgb_p = np.asarray(canvas)[:, :, :3]
                    al_p = np.asarray(canvas)[:, :, 3] > 200
                    # 在脸部眼睛高度带 (y 33%~42% 画布高, x 12%~32% 画布宽) 找暗色眼瞳簇
                    py0, py1 = int(CANVAS_SIZE * 0.33), int(CANVAS_SIZE * 0.41)
                    px0, px1 = int(CANVAS_SIZE * 0.17), int(CANVAS_SIZE * 0.36)
                    eye_m = (rgb_p[py0:py1, px0:px1].mean(axis=2) < 135) & al_p[py0:py1, px0:px1]
                    eys, exs = np.where(eye_m)
                    if len(exs) > 10:
                        info["has_eyes"] = True
                        info["eyes"] = [{
                            "cx": (px0 + float(exs.mean())) / CANVAS_SIZE,
                            "cy": (py0 + float(eys.mean())) / CANVAS_SIZE,
                            "rx": 0.036,
                            "ry": 0.028,
                        }]
                    else:
                        info["has_eyes"] = False
                else:
                    info["has_eyes"] = False
                meta["poses"][ename] = info
                print(f"[pose:{ename}] size={sprite.size} -> canvas={canvas.size}, eyes={info.get('has_eyes')}")

    # ---- 提取敲代码动作（coding）----
    if os.path.exists(CODING_IMG):
        cimg = Image.open(CODING_IMG).convert("RGB")
        sprite = cutout_defringe(cimg)
        canvas, info = place_on_canvas(sprite, "front")
        hair, skin, cloth = compute_masks(canvas)
        canvas.save(os.path.join(OUT_DIR, "coding.png"))
        masks = np.dstack([
            (hair.astype(np.uint8) * 255),
            (skin.astype(np.uint8) * 255),
            (cloth.astype(np.uint8) * 255),
        ])
        Image.fromarray(masks, "RGB").save(os.path.join(OUT_DIR, "coding_mask.png"))
        info.update(detect_eyes(canvas, skin, "front"))
        meta.setdefault("poses", {})["coding"] = info
        print(f"[pose:coding] size={sprite.size} -> canvas={canvas.size}, eyes={info.get('has_eyes')}")

    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("Done ->", OUT_DIR)


if __name__ == "__main__":
    main()
