#!/usr/bin/env python3
"""
v0.2.0 Razor-Sharp Full-Screen 432x514 Assets for REDMI Watch 6 (Xiaomi Vela 5.0)
Fixes real-hardware feedback:
1. Full 432x514 native canvas (zero 48px black chin on real Watch 6)
2. Zero mist / zero muddy blur clouds: rich crisp starry-lavender sky frame so light-purple hero pops with high contrast
3. High-opacity porcelain-white crisp-bordered cards (#FCF9FF @ 93% + sharp #B6A4E8 border) instead of foggy translucent glass
4. 256->246 1:1 hero sprites with ink-line contrast boost, unsharp mask & crisp 2.2px white sticker outline + subtle drop shadow
"""
import math
import os
import struct
import zlib

ROOT = "/home/namei/akashic-wrist/watch-app"
SRC_ASSETS = os.path.join(ROOT, "design-ref", "assets")
OUT_IMG = os.path.join(ROOT, "src", "common", "img")
os.makedirs(OUT_IMG, exist_ok=True)


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else (hi if v > hi else v)


def smoothstep(edge0, edge1, x):
    t = clamp((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def read_png_rgba(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8; idat = bytearray(); w = h = bd = ct = 0
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        ty = data[pos + 4:pos + 8]
        ck = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if ty == b"IHDR": w, h, bd, ct = struct.unpack(">IIBB", ck[:10])
        elif ty == b"IDAT": idat.extend(ck)
        elif ty == b"IEND": break
    assert bd == 8 and ct == 6
    raw = zlib.decompress(bytes(idat))
    bpp = 4; stride = w * bpp; out = bytearray(h * stride)

    def paeth(a, b, c):
        p = a + b - c
        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
        return a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)

    idx = 0
    for y in range(h):
        ft = raw[idx]; idx += 1
        ro = y * stride; po = (y - 1) * stride
        for x in range(stride):
            v = raw[idx]; idx += 1
            a = out[ro + x - bpp] if x >= bpp else 0
            b = out[po + x] if y > 0 else 0
            c = out[po + x - bpp] if (y > 0 and x >= bpp) else 0
            out[ro + x] = (v if ft == 0 else (v + a if ft == 1 else (v + b if ft == 2 else (v + ((a + b) >> 1) if ft == 3 else v + paeth(a, b, c))))) & 0xFF
    return w, h, out


def write_png_rgba(path, w, h, buf, rgb_only=False):
    def make_chunk(ct, payload):
        crc = zlib.crc32(ct + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ct + payload + struct.pack(">I", crc)

    if rgb_only:
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
        raw = bytearray()
        for y in range(h):
            raw.append(0)
            row = y * w * 4
            for x in range(w):
                o = row + x * 4
                raw.append(buf[o]); raw.append(buf[o + 1]); raw.append(buf[o + 2])
    else:
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
        raw = bytearray()
        stride = w * 4
        for y in range(h):
            raw.append(0)
            raw.extend(buf[y * stride:(y + 1) * stride])
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + make_chunk(b"IHDR", ihdr) + make_chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + make_chunk(b"IEND", b""))


def resize_area_rgba(src_w, src_h, src, dst_w, dst_h):
    out = bytearray(dst_w * dst_h * 4)
    sx = src_w / dst_w; sy = src_h / dst_h
    for y in range(dst_h):
        sy0, sy1 = y * sy, (y + 1) * sy
        iy0, iy1 = max(0, int(math.floor(sy0))), min(src_h, int(math.ceil(sy1)))
        for x in range(dst_w):
            sx0, sx1 = x * sx, (x + 1) * sx
            ix0, ix1 = max(0, int(math.floor(sx0))), min(src_w, int(math.ceil(sx1)))
            ar = ag = ab = aa = wt = 0.0
            for py in range(iy0, iy1):
                wy = min(py + 1.0, sy1) - max(float(py), sy0)
                if wy <= 0: continue
                row = py * src_w
                for px in range(ix0, ix1):
                    wx = min(px + 1.0, sx1) - max(float(px), sx0)
                    if wx <= 0: continue
                    w = wx * wy
                    si = (row + px) * 4
                    a = src[si + 3] / 255.0
                    wa = w * a
                    ar += src[si] * wa; ag += src[si + 1] * wa; ab += src[si + 2] * wa
                    aa += wa; wt += w
            di = (y * dst_w + x) * 4
            if wt > 0 and aa > 1e-4:
                out[di] = int(clamp(ar / aa, 0, 255))
                out[di + 1] = int(clamp(ag / aa, 0, 255))
                out[di + 2] = int(clamp(ab / aa, 0, 255))
                out[di + 3] = int(clamp((aa / wt) * 255.0, 0, 255))
    return out


def enhance_anime_contrast(w, h, buf, contrast=1.18, sat=1.12, dark_pull=0.14):
    """Deepen soft purple lineart & eye pupils while keeping skin creamy & highlights sparkly."""
    out = bytearray(buf)
    for i in range(0, w * h * 4, 4):
        a = buf[i + 3]
        if a < 16:
            continue
        r, g, b = buf[i] / 255.0, buf[i + 1] / 255.0, buf[i + 2] / 255.0
        # Slight S-curve contrast centered around 0.56 so lineart deepens without crushing pastels
        r = clamp((r - 0.56) * contrast + 0.56)
        g = clamp((g - 0.56) * contrast + 0.56)
        b = clamp((b - 0.56) * contrast + 0.56)
        # Pull darker lineart strokes noticeably crisper
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        if lum < 0.52:
            pull = (1.0 - lum / 0.52) * dark_pull
            r = clamp(r * (1.0 - pull))
            g = clamp(g * (1.0 - pull))
            b = clamp(b * (1.0 - pull))
        # Slight saturation boost
        lum2 = 0.299 * r + 0.587 * g + 0.114 * b
        r = clamp(lum2 + (r - lum2) * sat)
        g = clamp(lum2 + (g - lum2) * sat)
        b = clamp(lum2 + (b - lum2) * sat)
        out[i] = int(r * 255.0)
        out[i + 1] = int(g * 255.0)
        out[i + 2] = int(b * 255.0)
    return out


def unsharp_mask_rgba(w, h, buf, amount=0.72):
    """Crisp 3x3 unsharp mask on opaque interior pixels."""
    out = bytearray(buf)
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            i = (y * w + x) * 4
            if buf[i + 3] < 180:
                continue
            n_idx = (
                ((y - 1) * w + x) * 4,
                ((y + 1) * w + x) * 4,
                (y * w + x - 1) * 4,
                (y * w + x + 1) * 4,
            )
            if any(buf[ni + 3] < 150 for ni in n_idx):
                continue
            for c in range(3):
                avg = (buf[n_idx[0] + c] + buf[n_idx[1] + c] + buf[n_idx[2] + c] + buf[n_idx[3] + c]) * 0.25
                val = buf[i + c] + (buf[i + c] - avg) * amount
                out[i + c] = int(clamp(val, 0, 255))
    return out


def add_sticker_outline(w, h, buf, stroke_r=2.3, shadow_dy=3, shadow_r=4.2):
    """Add crisp white acrylic-stand sticker border + soft deep-violet drop shadow around character alpha."""
    alpha = [buf[(y * w + x) * 4 + 3] / 255.0 for y in range(h) for x in range(w)]
    # Precompute circular kernel offsets
    sr_i = int(math.ceil(stroke_r))
    stroke_offsets = []
    for dy in range(-sr_i, sr_i + 1):
        for dx in range(-sr_i, sr_i + 1):
            d = math.hypot(dx, dy)
            if d <= stroke_r + 0.6:
                stroke_offsets.append((dx, dy, clamp(stroke_r + 0.55 - d)))

    sh_i = int(math.ceil(shadow_r))
    shadow_offsets = []
    for dy in range(-sh_i, sh_i + 1):
        for dx in range(-sh_i, sh_i + 1):
            d = math.hypot(dx, dy)
            if d <= shadow_r:
                shadow_offsets.append((dx, dy, math.exp(-(d * d) / (shadow_r * shadow_r * 0.45))))

    out = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            idx = y * w + x
            sa = alpha[idx]
            # 1. Drop shadow behind sticker
            sh_max = 0.0
            if sa < 0.99:
                sy0 = y - shadow_dy
                for dx, dy, kw in shadow_offsets:
                    nx, ny = x + dx, sy0 + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        v = alpha[ny * w + nx] * kw
                        if v > sh_max:
                            sh_max = v
                            if sh_max >= 0.99:
                                break
            # 2. Crisp white sticker outline
            st_max = 0.0
            if sa < 0.99:
                for dx, dy, kw in stroke_offsets:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        v = alpha[ny * w + nx] * kw
                        if v > st_max:
                            st_max = v
                            if st_max >= 0.99:
                                break

            # Composite: shadow -> white sticker -> character
            cr = cg = cb = ca = 0.0
            if sh_max > 0.01:
                sha = sh_max * 0.34
                cr, cg, cb, ca = 26.0, 16.0, 62.0, sha

            if st_max > 0.01:
                wa = st_max * 0.98
                out_a = wa + ca * (1.0 - wa)
                if out_a > 1e-5:
                    inv = 1.0 / out_a
                    cr = (255.0 * wa + cr * ca * (1.0 - wa)) * inv
                    cg = (255.0 * wa + cg * ca * (1.0 - wa)) * inv
                    cb = (255.0 * wa + cb * ca * (1.0 - wa)) * inv
                    ca = out_a

            if sa > 0.005:
                o = idx * 4
                sr, sg, sb = float(buf[o]), float(buf[o + 1]), float(buf[o + 2])
                out_a = sa + ca * (1.0 - sa)
                if out_a > 1e-5:
                    inv = 1.0 / out_a
                    cr = (sr * sa + cr * ca * (1.0 - sa)) * inv
                    cg = (sg * sa + cg * ca * (1.0 - sa)) * inv
                    cb = (sb * sa + cb * ca * (1.0 - sa)) * inv
                    ca = out_a

            o = idx * 4
            out[o] = int(clamp(cr, 0, 255))
            out[o + 1] = int(clamp(cg, 0, 255))
            out[o + 2] = int(clamp(cb, 0, 255))
            out[o + 3] = int(clamp(ca * 255.0, 0, 255))
    return out


class Canvas:
    def __init__(self, w, h, bg=(0, 0, 0, 0)):
        self.w = w; self.h = h
        self.r = [float(bg[0])] * (w * h)
        self.g = [float(bg[1])] * (w * h)
        self.b = [float(bg[2])] * (w * h)
        self.a = [float(bg[3])] * (w * h)

    def blend_px(self, x, y, cr, cg, cb, ca):
        if ca <= 0.001 or x < 0 or y < 0 or x >= self.w or y >= self.h: return
        i = y * self.w + x
        da = self.a[i]
        out_a = ca + da * (1.0 - ca)
        if out_a <= 1e-6: return
        inv = 1.0 / out_a
        self.r[i] = (cr * ca + self.r[i] * da * (1.0 - ca)) * inv
        self.g[i] = (cg * ca + self.g[i] * da * (1.0 - ca)) * inv
        self.b[i] = (cb * ca + self.b[i] * da * (1.0 - ca)) * inv
        self.a[i] = out_a

    def to_rgba_bytes(self):
        out = bytearray(self.w * self.h * 4)
        for i in range(self.w * self.h):
            o = i * 4
            out[o] = int(clamp(self.r[i], 0, 255))
            out[o + 1] = int(clamp(self.g[i], 0, 255))
            out[o + 2] = int(clamp(self.b[i], 0, 255))
            out[o + 3] = int(clamp(self.a[i] * 255.0, 0, 255))
        return out


def sdf_rrect(px, py, x, y, w, h, rtl, rtr, rbr, rbl):
    cx, cy = x + w * 0.5, y + h * 0.5
    lx, ly = px - cx, py - cy
    r = (rtl if ly < 0 else rbl) if lx < 0 else (rtr if ly < 0 else rbr)
    qx = abs(lx) - (w * 0.5 - r)
    qy = abs(ly) - (h * 0.5 - r)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


def draw_crisp_card(cv, x, y, w, h, r, fill_rgb=(252, 249, 255), fill_alpha=0.93, border_rgb=(176, 156, 228), border_w=1.6, shadow_alpha=0.18):
    """Razor-crisp high-contrast porcelain-white card — ZERO muddy blur haze!"""
    sp = 10
    for py in range(max(0, y - 2), min(cv.h, y + h + sp)):
        for px in range(max(0, x - sp), min(cv.w, x + w + sp)):
            d = sdf_rrect(px + 0.5, py + 0.5 - 3.0, x, y, w, h, r, r, r, r)
            if 0 < d < 9.0:
                cv.blend_px(px, py, 44, 28, 92, shadow_alpha * math.exp(-(d * d) / 22.0))

    for py in range(max(0, y - 2), min(cv.h, y + h + 2)):
        for px in range(max(0, x - 2), min(cv.w, x + w + 2)):
            d = sdf_rrect(px + 0.5, py + 0.5, x, y, w, h, r, r, r, r)
            if d < 1.0:
                cov = clamp(0.5 - d)
                # Subtle top bright sheen for glossy acrylic crispness
                t = clamp((py - y) / max(1, h))
                fr = fill_rgb[0] * (1 - 0.02 * t)
                fg = fill_rgb[1] * (1 - 0.025 * t)
                fb = fill_rgb[2]
                cv.blend_px(px, py, fr, fg, fb, fill_alpha * cov)
                # Inner 1px crisp pure white rim + outer sharp lavender hairline border
                if -(border_w + 1.5) < d <= -border_w:
                    cv.blend_px(px, py, 255, 255, 255, cov * 0.95)
                if d > -(border_w + 0.5):
                    cv.blend_px(px, py, border_rgb[0], border_rgb[1], border_rgb[2], cov * clamp(d + border_w + 0.35) * 0.92)


def draw_filled_rrect(cv, x, y, w, h, rtl, rtr, rbr, rbl, color_fn, border_w=0.0, border_rgba=(255, 255, 255, 0.92), shadow_rgba=None):
    if shadow_rgba:
        sr, sg, sb, sa_max = shadow_rgba
        for py in range(max(0, y - 2), min(cv.h, y + h + 11)):
            for px in range(max(0, x - 10), min(cv.w, x + w + 10)):
                d = sdf_rrect(px + 0.5, py + 0.5 - 3.0, x, y, w, h, rtl, rtr, rbr, rbl)
                if 0 < d < 10.0:
                    cv.blend_px(px, py, sr, sg, sb, sa_max * math.exp(-(d * d) / 24.0))
    for py in range(max(0, y - 2), min(cv.h, y + h + 2)):
        for px in range(max(0, x - 2), min(cv.w, x + w + 2)):
            d = sdf_rrect(px + 0.5, py + 0.5, x, y, w, h, rtl, rtr, rbr, rbl)
            if d < 1.0:
                cov = clamp(0.5 - d)
                cr, cg, cb, ca = color_fn((px - x) / max(1, w), (py - y) / max(1, h), px, py)
                cv.blend_px(px, py, cr, cg, cb, ca * cov)
                if border_w > 0 and d > -(border_w + 0.6):
                    cv.blend_px(px, py, border_rgba[0], border_rgba[1], border_rgba[2], border_rgba[3] * cov * clamp(d + border_w + 0.35))


def draw_line_aa(cv, x0, y0, x1, y1, thickness, cr, cg, cb, ca=1.0):
    pad = int(thickness) + 3
    dx, dy = x1 - x0, y1 - y0
    l2 = dx * dx + dy * dy + 1e-9; half = thickness * 0.5
    for py in range(max(0, int(min(y0, y1)) - pad), min(cv.h, int(max(y0, y1)) + pad + 1)):
        for px in range(max(0, int(min(x0, x1)) - pad), min(cv.w, int(max(x0, x1)) + pad + 1)):
            t = clamp(((px + 0.5 - x0) * dx + (py + 0.5 - y0) * dy) / l2)
            cov = clamp(half + 0.55 - math.hypot(px + 0.5 - (x0 + t * dx), py + 0.5 - (y0 + t * dy)))
            if cov > 0: cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_circle_aa(cv, cx, cy, rad, cr, cg, cb, ca=1.0, stroke=None):
    pad = int(rad + (stroke or 0)) + 3
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            cov = clamp(rad + 0.5 - dist) if stroke is None else clamp(stroke * 0.5 + 0.55 - abs(dist - rad))
            if cov > 0: cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_four_point_star(cv, cx, cy, r_outer, r_inner, cr, cg, cb, ca=0.95):
    """Crisp 4-point anime sparkle star (zero blur!)."""
    pad = int(r_outer) + 2
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            dx = abs(px + 0.5 - cx)
            dy = abs(py + 0.5 - cy)
            # Diamond-pinched 4-point star SDF approximation
            v = (dx / r_outer) ** 0.62 + (dy / r_outer) ** 0.62
            dist = (v - 1.0) * r_outer * 0.55
            cov = clamp(0.65 - dist)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_crisp_heart(cv, cx, cy, half_w, cr, cg, cb, ca=1.0):
    inv_sq2 = 0.70710678; s = half_w * 0.72
    for py in range(int(cy - half_w * 2), int(cy + half_w * 2 + 2)):
        for px in range(int(cx - half_w * 2), int(cx + half_w * 2 + 2)):
            dx = (px + 0.5) - cx
            dy = (py + 0.5) - (cy - half_w * 0.08)
            u = (dx + dy) * inv_sq2
            v = (-dx + dy) * inv_sq2
            d_box = math.hypot(max(abs(u) - s, 0.0), max(abs(v) - s, 0.0)) + min(max(abs(u) - s, abs(v) - s), 0.0)
            d = min(d_box, math.hypot(u, v + s) - s, math.hypot(u + s, v) - s)
            cov = clamp(0.6 - d)
            if cov > 0: cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_health_icons(cv):
    """Crisp colored accent icons inside 2x2 health card (x:222, y:330, w:180, h:70)."""
    # Heart (coral red accent)
    draw_crisp_heart(cv, 246.0, 349.5, 5.8, 232, 74, 102, 1.0)
    # Footsteps (indigo violet accent)
    c_step = (92, 74, 198)
    draw_circle_aa(cv, 329, 346.5, 3.2, *c_step, 1.0)
    draw_circle_aa(cv, 329, 353.0, 2.1, *c_step, 1.0)
    draw_circle_aa(cv, 336.5, 344.5, 3.2, *c_step, 1.0)
    draw_circle_aa(cv, 336.5, 351.0, 2.1, *c_step, 1.0)
    # Sit timer clock (deep plum)
    c_clk = (66, 52, 134)
    draw_circle_aa(cv, 246, 381.0, 6.8, *c_clk, 1.0, stroke=2.1)
    draw_line_aa(cv, 246, 381.0, 246, 376.4, 2.1, *c_clk, 1.0)
    draw_line_aa(cv, 246, 381.0, 249.8, 383.2, 2.1, *c_clk, 1.0)
    # Water drop (clear sky blue)
    c_wat = (56, 148, 232)
    cx, cy = 332.5, 383.0
    for py in range(371, 392):
        for px in range(323, 342):
            dx, dy = px + 0.5 - cx, py + 0.5 - cy
            d = (math.hypot(dx, dy) - 5.6) if dy >= 0 else (math.hypot(dx, dy + 8.6) if dy < -8.6 else abs(dx) - 5.6 * (1.0 - clamp(-dy / 8.6)))
            cov = clamp(0.6 - d)
            if cov > 0: cv.blend_px(px, py, *c_wat, cov)




def bake_health_icons():
    """Export 4 standalone crisp 18x18 RGBA icons so index.ux flex-row aligns icon & text identically on simulator and real Watch 6."""
    S = 18
    # 1. Heart
    cv = Canvas(S, S)
    draw_crisp_heart(cv, 9.0, 9.5, 5.8, 232, 74, 102, 1.0)
    write_png_rgba(os.path.join(OUT_IMG, "ic_heart.png"), S, S, cv.to_rgba_bytes(), rgb_only=False)

    # 2. Steps
    cv = Canvas(S, S)
    c_step = (92, 74, 198)
    draw_circle_aa(cv, 6.2, 7.2, 3.0, *c_step, 1.0)
    draw_circle_aa(cv, 6.2, 13.0, 2.0, *c_step, 1.0)
    draw_circle_aa(cv, 12.2, 5.4, 3.0, *c_step, 1.0)
    draw_circle_aa(cv, 12.2, 11.2, 2.0, *c_step, 1.0)
    write_png_rgba(os.path.join(OUT_IMG, "ic_step.png"), S, S, cv.to_rgba_bytes(), rgb_only=False)

    # 3. Sit clock
    cv = Canvas(S, S)
    c_clk = (66, 52, 134)
    draw_circle_aa(cv, 9.0, 9.0, 6.6, *c_clk, 1.0, stroke=2.0)
    draw_line_aa(cv, 9.0, 9.0, 9.0, 4.8, 2.0, *c_clk, 1.0)
    draw_line_aa(cv, 9.0, 9.0, 12.6, 11.0, 2.0, *c_clk, 1.0)
    write_png_rgba(os.path.join(OUT_IMG, "ic_clock.png"), S, S, cv.to_rgba_bytes(), rgb_only=False)

    # 4. Water drop
    cv = Canvas(S, S)
    c_wat = (56, 148, 232)
    cx, cy = 9.0, 11.2
    for py in range(S):
        for px in range(S):
            dx, dy = px + 0.5 - cx, py + 0.5 - cy
            d = (math.hypot(dx, dy) - 5.2) if dy >= 0 else (math.hypot(dx, dy + 8.0) if dy < -8.0 else abs(dx) - 5.2 * (1.0 - clamp(-dy / 8.0)))
            cov = clamp(0.6 - d)
            if cov > 0:
                cv.blend_px(px, py, *c_wat, cov)
    write_png_rgba(os.path.join(OUT_IMG, "ic_water.png"), S, S, cv.to_rgba_bytes(), rgb_only=False)


def draw_shortcut_tiles(cv):
    """Crisp saturated dual shortcut tiles inside card (x:222, y:408, w:180, h:86)."""
    def eat_grad(u, v, px, py):
        t = clamp(u * 0.35 + v * 0.8)
        r, g, b = 255 * (1 - t) + 220 * t, 140 * (1 - t) + 74 * t, 118 * (1 - t) + 72 * t
        spec = max(0.0, 1.0 - v * 3.5) * 0.14
        return (r * (1 - spec) + 255 * spec, g * (1 - spec) + 255 * spec, b * (1 - spec) + 255 * spec, 1.0)

    draw_filled_rrect(cv, 234, 417, 72, 68, 18, 18, 18, 18, eat_grad, border_w=1.5, border_rgba=(255, 255, 255, 0.90), shadow_rgba=(205, 76, 70, 0.30))
    cx, cy = 270.0, 441.5
    for py in range(440, 456):
        for px in range(255, 286):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            if dist <= 11.0: cv.blend_px(px, py, 255, 255, 255, 0.28 * clamp(11.0 - dist))
            ring = clamp(1.35 - abs(dist - 10.4))
            if ring > 0: cv.blend_px(px, py, 255, 255, 255, 1.0 * ring)
    draw_line_aa(cv, 259.2, 441.5, 280.8, 441.5, 2.4, 255, 255, 255, 1.0)
    for sx in (264.8, 270.0, 275.2):
        draw_line_aa(cv, sx, 436.5, sx + 0.6, 431.2, 2.2, 255, 255, 255, 1.0)

    def rem_grad(u, v, px, py):
        t = clamp(u * 0.35 + v * 0.8)
        r, g, b = 128 * (1 - t) + 76 * t, 132 * (1 - t) + 60 * t, 248 * (1 - t) + 196 * t
        spec = max(0.0, 1.0 - v * 3.5) * 0.14
        return (r * (1 - spec) + 255 * spec, g * (1 - spec) + 255 * spec, b * (1 - spec) + 255 * spec, 1.0)

    draw_filled_rrect(cv, 318, 417, 72, 68, 18, 18, 18, 18, rem_grad, border_w=1.5, border_rgba=(255, 255, 255, 0.90), shadow_rgba=(80, 62, 184, 0.30))
    bx, by = 354.0, 440.5
    draw_circle_aa(cv, bx, by - 2.0, 7.0, 255, 255, 255, 0.28)
    draw_circle_aa(cv, bx, by - 2.0, 7.0, 255, 255, 255, 1.0, stroke=2.2)
    draw_line_aa(cv, bx - 9.2, by + 6.0, bx + 9.2, by + 6.0, 2.5, 255, 255, 255, 1.0)
    draw_line_aa(cv, bx - 7.0, by - 2.0, bx - 8.6, by + 6.0, 2.3, 255, 255, 255, 1.0)
    draw_line_aa(cv, bx + 7.0, by - 2.0, bx + 8.6, by + 6.0, 2.3, 255, 255, 255, 1.0)
    draw_circle_aa(cv, bx, by + 9.2, 2.3, 255, 255, 255, 1.0)


def bake_bg_skeleton():
    """Full native 432x514 REDMI Watch 6 canvas — razor sharp, zero fog!"""
    W, H = 432, 514
    cv = Canvas(W, H, (206, 192, 246, 1.0))

    # Crisp clean diagonal pastel color-block backdrop (richer & sharper transitions, no washed-out glare)
    for y in range(H):
        for x in range(W):
            s = x * 0.62 + y * 0.80
            if s < 176:
                r, g, b = 178.0, 220.0, 250.0
            elif s < 358:
                t = smoothstep(175.0, 177.0, s)
                r, g, b = 178 * (1 - t) + 196 * t, 220 * (1 - t) + 184 * t, 250.0 * (1 - t) + 246 * t
            elif s < 516:
                t = smoothstep(357.0, 359.0, s)
                r, g, b = 196 * (1 - t) + 248 * t, 184 * (1 - t) + 210 * t, 246 * (1 - t) + 194 * t
            else:
                t = smoothstep(515.0, 517.0, s)
                r, g, b = 248 * (1 - t) + 240 * t, 210 * (1 - t) + 192 * t, 194 * (1 - t) + 224 * t
            i = y * W + x
            cv.r[i], cv.g[i], cv.b[i], cv.a[i] = r, g, b, 1.0

    # Crisp diagonal subtle white pinstripe accents on backdrop
    for off in (176.0, 358.0, 516.0):
        for y in range(H):
            x_exact = (off - y * 0.80) / 0.62
            ix = int(round(x_exact))
            for dx in range(-2, 3):
                px = ix + dx
                if 0 <= px < W:
                    d = abs(px - x_exact)
                    if d < 1.3:
                        cv.blend_px(px, y, 255, 255, 255, 0.55 * (1.0 - d / 1.3))

    # Central Hero Scene Frame (x:10, y:88, w:412, h:230, r:34)
    # Rich, CLEAR starry twilight-indigo/lavender sky — ZERO foggy blur clouds!
    fx, fy, fw, fh, fr = 10, 88, 412, 230, 34
    for py in range(fy - 3, fy + fh + 13):
        for px in range(max(0, fx - 6), min(W, fx + fw + 6)):
            d = sdf_rrect(px + 0.5, py + 0.5 - 4.0, fx, fy, fw, fh, fr, fr, fr, fr)
            if 0 < d < 11.0:
                cv.blend_px(px, py, 40, 26, 86, 0.24 * math.exp(-(d * d) / 28.0))

    for py in range(fy - 1, fy + fh + 2):
        for px in range(fx - 1, fx + fw + 2):
            d = sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr)
            if d >= 1.0: continue
            cov = clamp(0.5 - d)
            u = (px - fx) / fw; v = (py - fy) / fh

            # Deep crisp anime starry-twilight sky so pale-lavender hair pops like a jewel!
            if v < 0.45:
                t = v / 0.45
                sr = 58 * (1 - t) + 84 * t
                sg = 66 * (1 - t) + 82 * t
                sb = 152 * (1 - t) + 178 * t
            elif v < 0.80:
                t = (v - 0.45) / 0.35
                sr = 84 * (1 - t) + 132 * t
                sg = 82 * (1 - t) + 108 * t
                sb = 178 * (1 - t) + 206 * t
            else:
                t = (v - 0.80) / 0.20
                sr = 132 * (1 - t) + 188 * t
                sg = 108 * (1 - t) + 136 * t
                sb = 206 * (1 - t) + 216 * t

            # Clean crisp geometric radial aurora band behind character center (x~218, y~204)
            dc = math.hypot((u - 0.50) * 1.15, (v - 0.48) * 1.15)
            if dc < 0.65:
                glow = ((1.0 - dc / 0.65) ** 2) * 0.28
                sr = sr * (1 - glow) + 208 * glow
                sg = sg * (1 - glow) + 186 * glow
                sb = sb * (1 - glow) + 255 * glow

            # Clean crisp layered vector mountain/horizon silhouettes at bottom (sharp 1.5px AA edge, zero fog!)
            hy1 = 256 + math.sin(u * 4.5 + 0.8) * 11.0 + math.cos(u * 8.2) * 3.5
            if py > hy1 - 1.5:
                ha = clamp((py - (hy1 - 1.0)) * 0.65) * 0.72
                sr = sr * (1 - ha) + 92 * ha
                sg = sg * (1 - ha) + 74 * ha
                sb = sb * (1 - ha) + 158 * ha
            hy2 = 282 + math.sin(u * 3.6 + 2.6) * 9.0
            if py > hy2 - 1.5:
                ha = clamp((py - (hy2 - 1.0)) * 0.65) * 0.82
                sr = sr * (1 - ha) + 122 * ha
                sg = sg * (1 - ha) + 92 * ha
                sb = sb * (1 - ha) + 178 * ha

            cv.blend_px(px, py, sr, sg, sb, cov)

    # Crisp celestial orbit arc & sharp anime 4-point stars inside the sky frame
    for py in range(fy + 4, fy + fh - 4):
        for px in range(fx + 4, fx + fw - 4):
            if sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr) > -3.0:
                continue
            # Thin crisp tilted orbit ellipse
            lx, ly = px + 0.5 - 216.0, py + 0.5 - 196.0
            ang = math.radians(-14.0)
            ux = lx * math.cos(ang) - ly * math.sin(ang)
            uy = lx * math.sin(ang) + ly * math.cos(ang)
            rx, ry = 178.0, 56.0
            norm = math.hypot(ux / rx, uy / ry)
            if norm > 0.1:
                grad = math.hypot(ux / (rx * rx), uy / (ry * ry))
                dist = abs(norm - 1.0) / (grad + 1e-6)
                if dist < 1.3:
                    cv.blend_px(px, py, 232, 224, 255, 0.34 * clamp(1.3 - dist))

    # Crisp twinkling 4-point stars & pinpoint stars
    for sx, sy, sr, col in (
        (56, 124, 9.5, (255, 250, 220)),
        (110, 152, 6.0, (235, 244, 255)),
        (340, 134, 8.5, (255, 244, 206)),
        (316, 220, 6.5, (255, 230, 248)),
        (78, 200, 5.5, (224, 238, 255)),
        (146, 114, 5.0, (255, 255, 255)),
        (356, 260, 5.5, (255, 248, 224)),
    ):
        draw_four_point_star(cv, sx, sy, sr, sr * 0.25, *col, 0.94)

    for sx, sy, sr in (
        (42, 162, 1.8), (88, 112, 1.5), (132, 184, 1.6), (308, 112, 1.8),
        (352, 174, 1.5), (62, 236, 1.4), (332, 244, 1.7), (168, 136, 1.4),
    ):
        draw_circle_aa(cv, sx, sy, sr, 255, 252, 244, 0.85)

    # Crisp 2.4px pure white rim around hero frame
    for py in range(fy - 1, fy + fh + 2):
        for px in range(fx - 1, fx + fw + 2):
            d = sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr)
            if -2.8 < d < 0.8:
                cov = clamp(0.5 - d) * clamp(d + 2.6)
                cv.blend_px(px, py, 255, 255, 255, 0.98 * cov)

    # 4 Razor-crisp porcelain-white cards (full 432x514 spacious layout!)
    # 1. Top-left battery & greeting card (avoid top-left R=66 corner cleanly)
    draw_crisp_card(cv, 46, 14, 180, 64, 22)
    # 2. Bottom-left mood + date card
    draw_crisp_card(cv, 30, 330, 180, 164, 30)
    # 3. Bottom-right 2x2 health card
    draw_crisp_card(cv, 222, 330, 180, 70, 22)
    # 4. Bottom-right dual shortcuts card
    draw_crisp_card(cv, 222, 408, 180, 86, 26)

    # Crisp lavender hairline divider inside mood+date card at y=422
    for py in range(421, 423):
        for px in range(44, 196):
            cv.blend_px(px, py, 198, 184, 238, 0.90 if py == 421 else 0.45)

    # Health icons exported standalone for true flex vertical-center alignment on real Watch 6
    draw_shortcut_tiles(cv)

    # Subtle crisp bottom pill at y=503 (inside 514px screen!)
    draw_filled_rrect(
        cv, 178, 503, 76, 4, 2, 2, 2, 2,
        lambda u, v, px, py: (255, 255, 255, 0.95),
        shadow_rgba=(60, 44, 114, 0.16)
    )

    write_png_rgba(os.path.join(OUT_IMG, "bg_skeleton.png"), W, H, cv.to_rgba_bytes(), rgb_only=True)


def bake_time_frost():
    """Crisp high-opacity porcelain-white time plaque docked cleanly at bottom-left of hero frame."""
    W, H = 198, 76
    cv = Canvas(W, H, (0, 0, 0, 0))
    for py in range(H):
        for px in range(W):
            d = sdf_rrect(px + 0.5, py + 0.5, 0, 0, W, H, 0, 26, 22, 32)
            if d < 1.0:
                cov = clamp(0.5 - d)
                cv.blend_px(px, py, 253, 251, 255, 0.94 * cov)
                if d > -2.0 and (py < 3 or px > W - 3 or (px > W - 28 and py < 28)):
                    cv.blend_px(px, py, 255, 255, 255, clamp(d + 1.8) * 0.98 * cov)
    write_png_rgba(os.path.join(OUT_IMG, "time_frost.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)


def bake_badge_ring():
    """102x80 crisp circular porcelain badge + sharp indigo halo at (294, 8)."""
    W, H = 102, 80
    cv = Canvas(W, H, (0, 0, 0, 0))
    cx, cy = 51.0, 40.0
    for py in range(H):
        for px in range(W):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            if dist < 32.0:
                cov = clamp(31.0 - dist)
                cv.blend_px(px, py, 253, 250, 255, 0.96 * cov)
            ring = clamp(1.5 - abs(dist - 30.6))
            if ring > 0:
                cv.blend_px(px, py, 162, 140, 224, 0.95 * ring)

    hcx, hcy = 51.0, 19.5
    ang = math.radians(15.0)
    ca, sa = math.cos(ang), math.sin(ang)
    rx, ry = 37.5, 10.0
    for py in range(H):
        for px in range(W):
            lx, ly = px + 0.5 - hcx, py + 0.5 - hcy
            ux, uy = lx * ca - ly * sa, lx * sa + ly * ca
            norm = math.hypot(ux / rx, uy / ry)
            if norm > 0.05:
                grad = math.hypot(ux / (rx * rx), uy / (ry * ry))
                dist = abs(norm - 1.0) / (grad + 1e-6)
                if dist < 3.4:
                    cv.blend_px(px, py, 255, 255, 255, 0.55 * clamp(3.0 - dist) / 2.2)
                    core = clamp(1.65 - dist)
                    if core > 0: cv.blend_px(px, py, 114, 86, 218, 0.98 * core)
    write_png_rgba(os.path.join(OUT_IMG, "badge_ring.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)


def bake_sprites():
    # Exact 1:1 native 246x246 hero sprites: contrast-boosted + unsharp mask + 2.2px white sticker outline!
    for name in ("watchface", "stretch", "hungry", "care", "poke_shy", "poke_pout", "happy"):
        sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, f"{name}.png"))
        bot_y = sh - 1
        while bot_y > 0:
            if any(sbuf[(bot_y * sw + x) * 4 + 3] > 20 for x in range(sw)): break
            bot_y -= 1
        sz = 246
        scaled = resize_area_rgba(sw, sh, sbuf, sz, sz)
        scaled = enhance_anime_contrast(sz, sz, scaled, contrast=1.18, sat=1.12, dark_pull=0.14)
        scaled = unsharp_mask_rgba(sz, sz, scaled, amount=0.72)
        shift_y = max(0, sz - int(round((bot_y + 1) * float(sz) / sh)) - 4)
        aligned = bytearray(sz * sz * 4)
        for y in range(sz):
            sy = y - shift_y
            if 0 <= sy < sz:
                aligned[y * sz * 4:(y + 1) * sz * 4] = scaled[sy * sz * 4:(sy + 1) * sz * 4]
        outlined = add_sticker_outline(sz, sz, aligned, stroke_r=2.3, shadow_dy=3, shadow_r=4.2)
        write_png_rgba(os.path.join(OUT_IMG, f"hero_{name}.png"), sz, sz, outlined)

    # Crisp 64x64 mini sprites with contrast boost + subtle 1.3px sticker edge
    for name in ("happy", "stretch", "hungry", "care", "poke_shy", "poke_pout"):
        sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, f"{name}.png"))
        mbuf = resize_area_rgba(sw, sh, sbuf, 64, 64)
        mbuf = enhance_anime_contrast(64, 64, mbuf, contrast=1.15, sat=1.10, dark_pull=0.12)
        mbuf = unsharp_mask_rgba(64, 64, mbuf, amount=0.55)
        mbuf = add_sticker_outline(64, 64, mbuf, stroke_r=1.3, shadow_dy=1, shadow_r=2.0)
        write_png_rgba(os.path.join(OUT_IMG, f"mini_{name}.png"), 64, 64, mbuf)


if __name__ == "__main__":
    bake_bg_skeleton()
    bake_time_frost()
    bake_badge_ring()
    bake_sprites()
    bake_health_icons()
    tot = sum(os.path.getsize(os.path.join(OUT_IMG, fn)) for fn in os.listdir(OUT_IMG))
    print(f"Baked v0.2.0 432x514 ultra-crisp assets! Total: {tot/1024:.1f} KB")
