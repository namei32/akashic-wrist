#!/usr/bin/env python3
"""
Layer 1 极简大图派「啾啾星夜门面 v2」专用 432x514 资产烘焙脚本（不修改快应用资产）。
视觉要点：
1. 去掉右下假快捷坞，星夜画框大幅拉高至 412x298，天空更通透、双轨星环与星芒更精致；
2. 采用 Catmull-Rom 双三次高质量放大 + 锐化 + 2.4px 纯白贴纸描边，将角色立绘放大至 296x296；
3. 底部彻底精简为两张高不透明瓷白硬边卡：左下（心情 + 日期）、右下（心率 + 步数）；
4. 同步生成带示例排版文字的 432x514 预览图供视觉核验。
"""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
import struct
import zlib

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
SRC_ASSETS = REPO / "watch-app/design-ref/assets"
OUT_DIR = ROOT / "assets_v2"
PREVIEW_OUT = Path("/home/namei/.akashic/workspace/.shots/wf_minimal_v2_preview.png")

# 复用 bake_assets.py 的基础 PNG 读写与绘制原语，不改动快应用脚本
_spec = importlib.util.spec_from_file_location("bake_assets", str(REPO / "watch-app/scripts/bake_assets.py"))
_mod = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(_mod)

Canvas = _mod.Canvas
clamp = _mod.clamp
smoothstep = _mod.smoothstep
read_png_rgba = _mod.read_png_rgba
write_png_rgba = _mod.write_png_rgba
sdf_rrect = _mod.sdf_rrect
draw_crisp_card = _mod.draw_crisp_card
draw_filled_rrect = _mod.draw_filled_rrect
draw_circle_aa = _mod.draw_circle_aa
draw_four_point_star = _mod.draw_four_point_star
draw_crisp_heart = _mod.draw_crisp_heart
enhance_anime_contrast = _mod.enhance_anime_contrast
unsharp_mask_rgba = _mod.unsharp_mask_rgba
add_white_sticker_outline = _mod.add_sticker_outline
resize_area_rgba = _mod.resize_area_rgba


def _cubic_weight(t: float) -> float:
    a = -0.5
    at = abs(t)
    if at <= 1.0:
        return (a + 2.0) * at ** 3 - (a + 3.0) * at ** 2 + 1.0
    if at < 2.0:
        return a * at ** 3 - 5.0 * a * at ** 2 + 8.0 * a * at - 4.0 * a
    return 0.0


def resize_bicubic_rgba(sw: int, sh: int, src: bytearray, dw: int, dh: int) -> bytearray:
    """高质量预乘 Alpha Catmull-Rom 双三次缩放，放大小立绘不锯齿不发糊。"""
    # 先预乘 alpha
    pr = [0.0] * (sw * sh)
    pg = [0.0] * (sw * sh)
    pb = [0.0] * (sw * sh)
    pa = [0.0] * (sw * sh)
    for i in range(sw * sh):
        o = i * 4
        a = src[o + 3] / 255.0
        pa[i] = a
        pr[i] = src[o] * a
        pg[i] = src[o + 1] * a
        pb[i] = src[o + 2] * a

    # 水平缩放 sw -> dw
    tr = [0.0] * (dw * sh)
    tg = [0.0] * (dw * sh)
    tb = [0.0] * (dw * sh)
    ta = [0.0] * (dw * sh)
    sx_map = []
    for dx in range(dw):
        fx = (dx + 0.5) * sw / dw - 0.5
        ix = math.floor(fx)
        t = fx - ix
        xs = [max(0, min(sw - 1, ix + k)) for k in (-1, 0, 1, 2)]
        ws = [_cubic_weight(k - t) for k in (-1, 0, 1, 2)]
        sx_map.append((xs, ws))

    for y in range(sh):
        row_s = y * sw
        row_t = y * dw
        for dx, (xs, ws) in enumerate(sx_map):
            rr = gg = bb = aa = 0.0
            for xk, w in zip(xs, ws):
                idx = row_s + xk
                rr += pr[idx] * w
                gg += pg[idx] * w
                bb += pb[idx] * w
                aa += pa[idx] * w
            o = row_t + dx
            tr[o] = rr; tg[o] = gg; tb[o] = bb; ta[o] = aa

    # 垂直缩放 sh -> dh
    out = bytearray(dw * dh * 4)
    sy_map = []
    for dy in range(dh):
        fy = (dy + 0.5) * sh / dh - 0.5
        iy = math.floor(fy)
        t = fy - iy
        ys = [max(0, min(sh - 1, iy + k)) for k in (-1, 0, 1, 2)]
        ws = [_cubic_weight(k - t) for k in (-1, 0, 1, 2)]
        sy_map.append((ys, ws))

    for dy, (ys, ws) in enumerate(sy_map):
        row_out = dy * dw
        for dx in range(dw):
            rr = gg = bb = aa = 0.0
            for yk, w in zip(ys, ws):
                idx = yk * dw + dx
                rr += tr[idx] * w
                gg += tg[idx] * w
                bb += tb[idx] * w
                aa += ta[idx] * w
            a = clamp(aa, 0.0, 1.0)
            o = (row_out + dx) * 4
            if a > 1e-4:
                inv = 1.0 / a
                out[o] = int(clamp(rr * inv, 0.0, 255.0))
                out[o + 1] = int(clamp(gg * inv, 0.0, 255.0))
                out[o + 2] = int(clamp(bb * inv, 0.0, 255.0))
                out[o + 3] = int(clamp(a * 255.0, 0.0, 255.0))
    return out


def bake_bg_minimal_v2() -> Path:
    """极简大图派 432x514 背景：更通透星夜大画框 (412x298) + 左上卡 + 底部双瓷白卡。"""
    W, H = 432, 514
    cv = Canvas(W, H, (206, 192, 246, 1.0))

    # 1. 清爽斜向糖果马卡龙色块外底（高对比洁净，无浑浊雾感）
    for y in range(H):
        for x in range(W):
            s = x * 0.60 + y * 0.80
            if s < 178:
                r, g, b = 180.0, 224.0, 252.0
            elif s < 362:
                t = smoothstep(177.0, 179.0, s)
                r = 180.0 * (1 - t) + 198.0 * t
                g = 224.0 * (1 - t) + 188.0 * t
                b = 252.0 * (1 - t) + 248.0 * t
            elif s < 520:
                t = smoothstep(361.0, 363.0, s)
                r = 198.0 * (1 - t) + 248.0 * t
                g = 188.0 * (1 - t) + 214.0 * t
                b = 248.0 * (1 - t) + 206.0 * t
            else:
                t = smoothstep(519.0, 521.0, s)
                r = 248.0 * (1 - t) + 236.0 * t
                g = 214.0 * (1 - t) + 196.0 * t
                b = 206.0 * (1 - t) + 236.0 * t
            i = y * W + x
            cv.r[i], cv.g[i], cv.b[i], cv.a[i] = r, g, b, 1.0

    # 斜向细白高光线
    for off in (178.0, 362.0, 520.0):
        for y in range(H):
            x_exact = (off - y * 0.80) / 0.60
            ix = int(round(x_exact))
            for dx in range(-2, 3):
                px = ix + dx
                if 0 <= px < W:
                    d = abs(px - x_exact)
                    if d < 1.3:
                        cv.blend_px(px, y, 255, 255, 255, 0.58 * (1.0 - d / 1.3))

    # 2. 超大通透星夜画框 (x=10, y=82, w=412, h=298, r=36 -> bottom=380)
    fx, fy, fw, fh, fr = 10, 82, 412, 298, 36
    # 外投影
    for py in range(fy - 3, fy + fh + 14):
        for px in range(max(0, fx - 6), min(W, fx + fw + 6)):
            d = sdf_rrect(px + 0.5, py + 0.5 - 4.0, fx, fy, fw, fh, fr, fr, fr, fr)
            if 0 < d < 12.0:
                cv.blend_px(px, py, 36, 22, 82, 0.24 * math.exp(-(d * d) / 30.0))

    # 通透深蓝宝石 -> 清亮鸢尾紫 -> 淡月光紫夜空渐变
    for py in range(fy - 1, fy + fh + 2):
        for px in range(fx - 1, fx + fw + 2):
            d = sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr)
            if d >= 1.0:
                continue
            cov = clamp(0.5 - d)
            u = (px - fx) / fw
            v = (py - fy) / fh

            if v < 0.42:
                t = v / 0.42
                sr = 42 * (1 - t) + 74 * t
                sg = 54 * (1 - t) + 78 * t
                sb = 142 * (1 - t) + 178 * t
            elif v < 0.78:
                t = (v - 0.42) / 0.36
                sr = 74 * (1 - t) + 130 * t
                sg = 78 * (1 - t) + 114 * t
                sb = 178 * (1 - t) + 214 * t
            else:
                t = (v - 0.78) / 0.22
                sr = 130 * (1 - t) + 190 * t
                sg = 114 * (1 - t) + 148 * t
                sb = 214 * (1 - t) + 234 * t

            # 角色背后清透星云光晕（居中偏右 x~268, y~220，衬托浅紫头发和白边）
            dc = math.hypot((u - 0.60) * 1.10, (v - 0.46) * 1.10)
            if dc < 0.72:
                glow = ((1.0 - dc / 0.72) ** 2) * 0.36
                sr = sr * (1 - glow) + 214 * glow
                sg = sg * (1 - glow) + 196 * glow
                sb = sb * (1 - glow) + 255 * glow

            # 左上一点冷青极光点缀，让星夜更通透有呼吸感
            d2 = math.hypot((u - 0.20) * 1.35, (v - 0.22) * 1.55)
            if d2 < 0.55:
                g2 = ((1.0 - d2 / 0.55) ** 2) * 0.22
                sr = sr * (1 - g2) + 140 * g2
                sg = sg * (1 - g2) + 224 * g2
                sb = sb * (1 - g2) + 255 * g2

            # 柔和远山剪影（下移到画框底部，不抢主立绘）
            hy1 = 318 + math.sin(u * 4.4 + 0.7) * 12.0 + math.cos(u * 8.0) * 3.5
            if py > hy1 - 1.5:
                ha = clamp((py - (hy1 - 1.0)) * 0.65) * 0.62
                sr = sr * (1 - ha) + 88 * ha
                sg = sg * (1 - ha) + 74 * ha
                sb = sb * (1 - ha) + 162 * ha
            hy2 = 346 + math.sin(u * 3.5 + 2.5) * 9.0
            if py > hy2 - 1.5:
                ha = clamp((py - (hy2 - 1.0)) * 0.65) * 0.74
                sr = sr * (1 - ha) + 118 * ha
                sg = sg * (1 - ha) + 96 * ha
                sb = sb * (1 - ha) + 186 * ha

            cv.blend_px(px, py, sr, sg, sb, cov)

    # 双层优雅细星轨弧线
    for py in range(fy + 4, fy + fh - 4):
        for px in range(fx + 4, fx + fw - 4):
            if sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr) > -3.0:
                continue
            for cx, cy, rx, ry, deg, alpha in (
                (236.0, 224.0, 192.0, 64.0, -14.0, 0.34),
                (224.0, 212.0, 162.0, 48.0, 9.0, 0.20),
            ):
                lx, ly = px + 0.5 - cx, py + 0.5 - cy
                ang = math.radians(deg)
                ux = lx * math.cos(ang) - ly * math.sin(ang)
                uy = lx * math.sin(ang) + ly * math.cos(ang)
                norm = math.hypot(ux / rx, uy / ry)
                if norm > 0.1:
                    grad = math.hypot(ux / (rx * rx), uy / (ry * ry))
                    dist = abs(norm - 1.0) / (grad + 1e-6)
                    if dist < 1.3:
                        cv.blend_px(px, py, 236, 230, 255, alpha * clamp(1.3 - dist))

    # 精致弯月 + 四角动漫星芒 + 细星点（重点装点左上空域，和右侧大立绘形成构图平衡）
    mcx, mcy = 74.0, 146.0
    for py in range(122, 172):
        for px in range(50, 98):
            d_out = math.hypot(px + 0.5 - mcx, py + 0.5 - mcy) - 18.0
            d_cut = math.hypot(px + 0.5 - (mcx + 8.5), py + 0.5 - (mcy - 4.5)) - 15.5
            d_moon = max(d_out, -d_cut)
            cov = clamp(0.65 - d_moon)
            if cov > 0:
                cv.blend_px(px, py, 255, 248, 212, 0.92 * cov)

    for sx, sy, sr, col in (
        (114, 122, 9.5, (255, 250, 216)),
        (54, 210, 7.5, (226, 242, 255)),
        (126, 188, 6.0, (255, 234, 248)),
        (376, 126, 9.0, (255, 246, 210)),
        (386, 236, 7.0, (232, 242, 255)),
        (158, 108, 5.5, (255, 255, 255)),
        (92, 254, 6.2, (255, 248, 224)),
        (364, 314, 6.0, (240, 236, 255)),
    ):
        draw_four_point_star(cv, sx, sy, sr, sr * 0.24, *col, 0.95)

    for sx, sy, sr in (
        (44, 168, 1.8), (102, 160, 1.5), (144, 148, 1.6), (48, 252, 1.6),
        (132, 236, 1.5), (344, 106, 1.8), (394, 174, 1.6), (390, 286, 1.7),
        (292, 98, 1.5), (176, 126, 1.4), (72, 280, 1.5),
    ):
        draw_circle_aa(cv, sx, sy, sr, 255, 252, 244, 0.88)

    # 星夜画框 2.5px 纯白高亮细边
    for py in range(fy - 1, fy + fh + 2):
        for px in range(fx - 1, fx + fw + 2):
            d = sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr)
            if -2.8 < d < 0.8:
                cov = clamp(0.5 - d) * clamp(d + 2.6)
                cv.blend_px(px, py, 255, 255, 255, 0.98 * cov)

    # 3. 精简三张高对比瓷白硬边卡（无右下快捷坞！）
    # (a) 左上：电量 + 问候卡 (x=44, y=14, w=214, h=60, r=22)
    draw_crisp_card(cv, 44, 14, 214, 60, 22)

    # (b) 左下：心情 + 日期卡 (x=28, y=390, w=198, h=104, r=28)
    draw_crisp_card(cv, 28, 390, 198, 104, 28)
    for py in range(444, 446):
        for px in range(44, 210):
            cv.blend_px(px, py, 198, 184, 238, 0.88 if py == 444 else 0.40)

    # (c) 右下：极简心率 + 步数双行卡 (x=236, y=390, w=168, h=104, r=28)
    draw_crisp_card(cv, 236, 390, 168, 104, 28)
    for py in range(441, 443):
        for px in range(252, 388):
            cv.blend_px(px, py, 198, 184, 238, 0.85 if py == 441 else 0.38)

    # 底部极细呼吸装饰线 (y=503)
    draw_filled_rrect(
        cv, 180, 503, 72, 4, 2, 2, 2, 2,
        lambda u, v, px, py: (255, 255, 255, 0.94),
        shadow_rgba=(60, 44, 114, 0.14),
    )

    out_path = OUT_DIR / "wf_bg_v2.png"
    rgba = cv.to_rgba_bytes()
    write_png_rgba(str(out_path), W, H, rgba, rgb_only=True)
    return out_path, W, H, rgba


def bake_time_frost_v2() -> Path:
    """贴合超大星夜画框左下角 (10, 300) 的洁白圆角时间浮牌 198x80。"""
    W, H = 198, 80
    cv = Canvas(W, H, (0, 0, 0, 0))
    for py in range(H):
        for px in range(W):
            d = sdf_rrect(px + 0.5, py + 0.5, 0, 0, W, H, 0, 28, 22, 34)
            if d < 1.0:
                cov = clamp(0.5 - d)
                cv.blend_px(px, py, 253, 251, 255, 0.94 * cov)
                if d > -2.0 and (py < 3 or px > W - 3 or (px > W - 30 and py < 30)):
                    cv.blend_px(px, py, 255, 255, 255, clamp(d + 1.8) * 0.98 * cov)
    out_path = OUT_DIR / "wf_time_frost_v2.png"
    write_png_rgba(str(out_path), W, H, cv.to_rgba_bytes(), rgb_only=False)
    return out_path


def bake_large_icons_v2() -> None:
    """导出 22x22 更大更精致的心率与步数图标（供表盘右下双行卡用）。"""
    S = 22
    cv = Canvas(S, S)
    draw_crisp_heart(cv, 11.0, 11.5, 7.2, 232, 74, 102, 1.0)
    write_png_rgba(str(OUT_DIR / "wf_ic_heart.png"), S, S, cv.to_rgba_bytes(), rgb_only=False)

    cv = Canvas(S, S)
    c_step = (92, 74, 198)
    draw_circle_aa(cv, 7.5, 8.8, 3.6, *c_step, 1.0)
    draw_circle_aa(cv, 7.5, 15.8, 2.4, *c_step, 1.0)
    draw_circle_aa(cv, 14.8, 6.6, 3.6, *c_step, 1.0)
    draw_circle_aa(cv, 14.8, 13.6, 2.4, *c_step, 1.0)
    write_png_rgba(str(OUT_DIR / "wf_ic_step.png"), S, S, cv.to_rgba_bytes(), rgb_only=False)


def bake_large_heroes_v2() -> None:
    """将全部 7 张立绘以 Catmull-Rom 高清放大至 296x296 + 锐化 + 2.4px 纯白贴纸描边。"""
    SZ = 296
    for name in ("watchface", "happy", "stretch", "hungry", "care", "poke_shy", "poke_pout"):
        sw, sh, sbuf = read_png_rgba(str(SRC_ASSETS / f"{name}.png"))
        scaled = resize_bicubic_rgba(sw, sh, sbuf, SZ, SZ)
        scaled = enhance_anime_contrast(SZ, SZ, scaled, contrast=1.16, sat=1.12, dark_pull=0.14)
        scaled = unsharp_mask_rgba(SZ, SZ, scaled, amount=0.78)
        outlined = add_white_sticker_outline(SZ, SZ, scaled, stroke_r=2.4)
        write_png_rgba(str(OUT_DIR / f"wf_hero_{name}.png"), SZ, SZ, outlined, rgb_only=False)
        print(f"baked wf_hero_{name}.png ({SZ}x{SZ})")


def alpha_blit(dst: bytearray, dw: int, dh: int, src: bytearray, sw: int, sh: int, ox: int, oy: int) -> None:
    for y in range(sh):
        dy = oy + y
        if dy < 0 or dy >= dh:
            continue
        for x in range(sw):
            dx = ox + x
            if dx < 0 or dx >= dw:
                continue
            so = (y * sw + x) * 4
            a = src[so + 3] / 255.0
            if a <= 0:
                continue
            do = (dy * dw + dx) * 4
            dst[do] = int(src[so] * a + dst[do] * (1 - a))
            dst[do + 1] = int(src[so + 1] * a + dst[do + 1] * (1 - a))
            dst[do + 2] = int(src[so + 2] * a + dst[do + 2] * (1 - a))
            dst[do + 3] = 255


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bg_path, bw, bh, prev = bake_bg_minimal_v2()
    tf_path = bake_time_frost_v2()
    bake_large_icons_v2()
    bake_large_heroes_v2()

    # 合成高清 432x514 视觉预览图
    app_img = REPO / "watch-app/src/common/img"
    for path, ox, oy in (
        (OUT_DIR / "wf_hero_watchface.png", 132, 70),
        (tf_path, 10, 300),
        (app_img / "badge_ring.png", 312, 2),
        (app_img / "mini_happy.png", 327, 17),
        (OUT_DIR / "wf_ic_heart.png", 254, 405),
        (OUT_DIR / "wf_ic_step.png", 254, 456),
    ):
        sw, sh, sbuf = read_png_rgba(str(path))
        alpha_blit(prev, bw, bh, sbuf, sw, sh, ox, oy)

    PREVIEW_OUT.parent.mkdir(parents=True, exist_ok=True)
    write_png_rgba(str(PREVIEW_OUT), bw, bh, prev, rgb_only=True)
    print("WF_V2_PREVIEW_OK:", PREVIEW_OUT)


if __name__ == "__main__":
    main()
