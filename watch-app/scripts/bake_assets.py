#!/usr/bin/env python3
"""
Bake razor-sharp 1:1 pixel-aligned 432x466 Yuuka-style frosted-glass watch assets
for REDMI Watch 6 (Xiaomi Vela 5.0).
- Full 24-bit RGBA8888 / RGB888 (zero posterization)
- Exact 1:1 display pixel dimensions (hero 238x238, mini_badge 58x58, mini_mood 64x64)
- Subtle unsharp mask on character lineart for crisp AMOLED legibility
- Tighter glass blur (radius=4) + razor-crisp 1.5px white borders + higher contrast palette
"""
import math
import os
import struct
import zlib

ROOT = "/home/namei/akashic-wrist/watch-app"
SRC_ASSETS = os.path.join(ROOT, "design-ref", "assets")
OUT_IMG = os.path.join(ROOT, "src", "common", "img")
OUT_ICON = os.path.join(ROOT, "src", "common", "icon.png")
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


def unsharp_mask_rgba(w, h, buf, amount=0.55):
    """Crisp 3x3 unsharp mask on opaque pixels to make anime lineart & eyes razor-sharp on AMOLED."""
    out = bytearray(buf)
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            i = (y * w + x) * 4
            a = buf[i + 3]
            if a < 180:
                continue
            # Only sharpen where neighbors are mostly opaque so transparent halo never rings
            n_idx = (
                ((y - 1) * w + x) * 4,
                ((y + 1) * w + x) * 4,
                (y * w + x - 1) * 4,
                (y * w + x + 1) * 4,
            )
            if any(buf[ni + 3] < 160 for ni in n_idx):
                continue
            for c in range(3):
                avg = (buf[n_idx[0] + c] + buf[n_idx[1] + c] + buf[n_idx[2] + c] + buf[n_idx[3] + c]) * 0.25
                val = buf[i + c] + (buf[i + c] - avg) * amount
                out[i + c] = int(clamp(val, 0, 255))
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


def box_blur_region(cv, x0, y0, x1, y1, radius=4):
    pad = radius * 2
    rx0, ry0 = max(0, x0 - pad), max(0, y0 - pad)
    rx1, ry1 = min(cv.w, x1 + pad), min(cv.h, y1 + pad)
    rw, rh = rx1 - rx0, ry1 - ry0
    rr, gg, bb = [0.0] * (rw * rh), [0.0] * (rw * rh), [0.0] * (rw * rh)
    for y in range(rh):
        so = (ry0 + y) * cv.w + rx0; do = y * rw
        rr[do:do + rw] = cv.r[so:so + rw]
        gg[do:do + rw] = cv.g[so:so + rw]
        bb[do:do + rw] = cv.b[so:so + rw]

    def pass_blur(arr):
        tmp = [0.0] * (rw * rh); inv = 1.0 / (2 * radius + 1)
        for y in range(rh):
            row = y * rw; acc = arr[row] * (radius + 1)
            for k in range(1, radius + 1): acc += arr[row + min(rw - 1, k)]
            for x in range(rw):
                tmp[row + x] = acc * inv
                acc += arr[row + min(rw - 1, x + radius + 1)] - arr[row + max(0, x - radius)]
        out = [0.0] * (rw * rh)
        for x in range(rw):
            acc = tmp[x] * (radius + 1)
            for k in range(1, radius + 1): acc += tmp[min(rh - 1, k) * rw + x]
            for y in range(rh):
                out[y * rw + x] = acc * inv
                acc += tmp[min(rh - 1, y + radius + 1) * rw + x] - tmp[max(0, y - radius) * rw + x]
        return out

    for _ in range(2):
        rr = pass_blur(rr); gg = pass_blur(gg); bb = pass_blur(bb)
    return rx0, ry0, rw, rh, rr, gg, bb


def draw_glass_card(cv, x, y, w, h, r, tint_alpha=0.52, border_w=1.8, shadow_alpha=0.14):
    # Tighter, cleaner drop shadow so card pops crisply
    sp = 11
    for py in range(max(0, y - 2), min(cv.h, y + h + sp)):
        for px in range(max(0, x - sp), min(cv.w, x + w + sp)):
            d = sdf_rrect(px + 0.5, py + 0.5 - 3.5, x, y, w, h, r, r, r, r)
            if 0 < d < 10.0:
                cv.blend_px(px, py, 64, 46, 118, shadow_alpha * math.exp(-(d * d) / 26.0))

    # Crisp light frost (radius=4 instead of misty 7) + bright clean white edge
    rx0, ry0, rw, rh, br, bg, bb = box_blur_region(cv, x, y, x + w, y + h, radius=4)
    for py in range(max(0, y - 2), min(cv.h, y + h + 2)):
        for px in range(max(0, x - 2), min(cv.w, x + w + 2)):
            d = sdf_rrect(px + 0.5, py + 0.5, x, y, w, h, r, r, r, r)
            if d < 1.0:
                cov = clamp(0.5 - d)
                bi = (py - ry0) * rw + (px - rx0)
                ta = clamp(tint_alpha + max(0.0, 1.0 - (py - y) / 14.0) * 0.12)
                cv.blend_px(px, py, br[bi] * (1 - ta) + 255 * ta, bg[bi] * (1 - ta) + 255 * ta, bb[bi] * (1 - ta) + 255 * ta, cov)
                # Subtle 0.8px outer hairline contrast behind crisp white border
                if -border_w - 1.2 < d <= -border_w:
                    cv.blend_px(px, py, 145, 128, 196, cov * 0.24)
                if d > -(border_w + 0.6):
                    cv.blend_px(px, py, 255, 255, 255, cov * clamp(d + border_w + 0.35) * 0.98)


def draw_filled_rrect(cv, x, y, w, h, rtl, rtr, rbr, rbl, color_fn, border_w=0.0, border_rgba=(255, 255, 255, 0.88), shadow_rgba=None):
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


def draw_crisp_heart(cv, cx, cy, half_w, cr, cg, cb, ca=0.98):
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
    c = (44, 30, 82)  # Higher contrast deep plum ink
    draw_crisp_heart(cv, 249.0, 314.0, 5.2, *c, 0.98)
    draw_circle_aa(cv, 329, 311.0, 2.9, *c, 0.98)
    draw_circle_aa(cv, 329, 317.0, 1.9, *c, 0.98)
    draw_circle_aa(cv, 336, 309.0, 2.9, *c, 0.98)
    draw_circle_aa(cv, 336, 315.0, 1.9, *c, 0.98)

    draw_circle_aa(cv, 249, 343, 6.4, *c, 0.98, stroke=2.0)
    draw_line_aa(cv, 249, 343, 249, 338.8, 2.0, *c, 0.98)
    draw_line_aa(cv, 249, 343, 252.5, 345, 2.0, *c, 0.98)

    cx, cy = 332.5, 345.0
    for py in range(334, 353):
        for px in range(324, 342):
            dx, dy = px + 0.5 - cx, py + 0.5 - cy
            d = (math.hypot(dx, dy) - 5.3) if dy >= 0 else (math.hypot(dx, dy + 8.2) if dy < -8.2 else abs(dx) - 5.3 * (1.0 - clamp(-dy / 8.2)))
            cov = clamp(0.6 - d)
            if cov > 0: cv.blend_px(px, py, *c, cov * 0.98)


def draw_shortcut_tiles(cv):
    def eat_grad(u, v, px, py):
        t = clamp(u * 0.45 + v * 0.75)
        r, g, b = 255 * (1 - t) + 224 * t, 168 * (1 - t) + 96 * t, 146 * (1 - t) + 88 * t
        spec = max(0.0, 1.0 - v * 3.0) * 0.20
        return (r * (1 - spec) + 255 * spec, g * (1 - spec) + 255 * spec, b * (1 - spec) + 255 * spec, 1.0)

    draw_filled_rrect(cv, 236, 377, 70, 62, 17, 17, 17, 17, eat_grad, border_w=1.5, border_rgba=(255, 255, 255, 0.85), shadow_rgba=(215, 92, 82, 0.28))
    cx, cy = 271.0, 399.0
    for py in range(398, 413):
        for px in range(256, 287):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            if dist <= 10.6: cv.blend_px(px, py, 255, 255, 255, 0.28 * clamp(10.6 - dist))
            ring = clamp(1.3 - abs(dist - 10.0))
            if ring > 0: cv.blend_px(px, py, 255, 255, 255, 0.99 * ring)
    draw_line_aa(cv, 260.5, 399, 281.5, 399, 2.2, 255, 255, 255, 0.99)
    for sx in (266.0, 271.0, 276.0):
        draw_line_aa(cv, sx, 394.5, sx + 0.6, 389.5, 2.0, 255, 255, 255, 0.98)

    def rem_grad(u, v, px, py):
        t = clamp(u * 0.45 + v * 0.75)
        r, g, b = 152 * (1 - t) + 86 * t, 156 * (1 - t) + 66 * t, 252 * (1 - t) + 196 * t
        spec = max(0.0, 1.0 - v * 3.0) * 0.20
        return (r * (1 - spec) + 255 * spec, g * (1 - spec) + 255 * spec, b * (1 - spec) + 255 * spec, 1.0)

    draw_filled_rrect(cv, 319, 377, 70, 62, 17, 17, 17, 17, rem_grad, border_w=1.5, border_rgba=(255, 255, 255, 0.85), shadow_rgba=(92, 72, 192, 0.28))
    bx, by = 354.0, 398.0
    draw_circle_aa(cv, bx, by - 2.0, 6.6, 255, 255, 255, 0.28)
    draw_circle_aa(cv, bx, by - 2.0, 6.6, 255, 255, 255, 0.99, stroke=2.0)
    draw_line_aa(cv, bx - 8.8, by + 5.8, bx + 8.8, by + 5.8, 2.3, 255, 255, 255, 0.99)
    draw_line_aa(cv, bx - 6.6, by - 2.0, bx - 8.2, by + 5.8, 2.1, 255, 255, 255, 0.99)
    draw_line_aa(cv, bx + 6.6, by - 2.0, bx + 8.2, by + 5.8, 2.1, 255, 255, 255, 0.99)
    draw_circle_aa(cv, bx, by + 8.8, 2.1, 255, 255, 255, 0.99)


def bake_bg_skeleton():
    W, H = 432, 466
    cv = Canvas(W, H, (214, 200, 248, 1.0))

    # Crisper, slightly richer pastel diagonal bands (less washed out on AMOLED)
    for y in range(H):
        for x in range(W):
            s = x * 0.62 + y * 0.84
            if s < 168: r, g, b = 196.0, 231.0, 250.0
            elif s < 340:
                t = smoothstep(167, 169, s)
                r, g, b = 196 * (1 - t) + 214 * t, 231 * (1 - t) + 200 * t, 250.0
            elif s < 485:
                t = smoothstep(339, 341, s)
                r, g, b = 214 * (1 - t) + 252 * t, 200 * (1 - t) + 225 * t, 250 * (1 - t) + 202 * t
            else:
                t = smoothstep(484, 486, s)
                r, g, b = 252 * (1 - t) + 248 * t, 225 * (1 - t) + 208 * t, 202 * (1 - t) + 226 * t
            d1 = math.hypot((x - 95) / 260.0, (y - 65) / 260.0)
            g1 = max(0.0, 1.0 - d1) ** 2 * 0.28
            d2 = math.hypot((x - 360) / 240.0, (y - 420) / 230.0)
            g2 = max(0.0, 1.0 - d2) ** 2 * 0.24
            r = r * (1 - g1) + 255 * g1; g = g * (1 - g1) + 255 * g1; b = b * (1 - g1) + 255 * g1
            r = r * (1 - g2) + 255 * g2; g = g * (1 - g2) + 246 * g2; b = b * (1 - g2) + 236 * g2
            i = y * W + x
            cv.r[i], cv.g[i], cv.b[i], cv.a[i] = r, g, b, 1.0

    # Central Hero Scene Frame (x:8, y:72, w:416, h:214, r:32) - clearer sky, sharper clouds & crisp white border
    fx, fy, fw, fh, fr = 8, 72, 416, 214, 32
    for py in range(fy - 3, fy + fh + 13):
        for px in range(max(0, fx - 6), min(W, fx + fw + 6)):
            d = sdf_rrect(px + 0.5, py + 0.5 - 4.0, fx, fy, fw, fh, fr, fr, fr, fr)
            if 0 < d < 12.0:
                cv.blend_px(px, py, 58, 42, 112, 0.16 * math.exp(-(d * d) / 34.0))

    for py in range(fy - 1, fy + fh + 2):
        for px in range(fx - 1, fx + fw + 2):
            d = sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr)
            if d >= 1.0: continue
            cov = clamp(0.5 - d)
            u = (px - fx) / fw; v = (py - fy) / fh
            # Richer clear anime sky gradient
            if v < 0.50:
                t = v / 0.50
                sr, sg, sb = 148 * (1 - t) + 196 * t, 188 * (1 - t) + 186 * t, 246 * (1 - t) + 246 * t
            elif v < 0.84:
                t = (v - 0.50) / 0.34
                sr, sg, sb = 196 * (1 - t) + 244 * t, 186 * (1 - t) + 214 * t, 246 * (1 - t) + 232 * t
            else:
                t = (v - 0.84) / 0.16
                sr, sg, sb = 244 * (1 - t) + 252 * t, 214 * (1 - t) + 230 * t, 232 * (1 - t) + 210 * t

            sh = max(0.0, 1.0 - math.hypot((u - 0.22) * 1.4, (v - 0.22) * 1.2)) ** 2 * 0.45
            sr = sr * (1 - sh) + 255 * sh; sg = sg * (1 - sh) + 252 * sh; sb = sb * (1 - sh) + 244 * sh

            # Crisper cloud edges (less misty)
            for cx, cy, rx, ry, op in (
                (82, 122, 66, 20, 0.78), (126, 130, 46, 17, 0.68),
                (338, 118, 68, 20, 0.76), (294, 127, 44, 15, 0.62),
            ):
                dc = math.hypot((px - cx) / rx, (py - cy) / ry)
                if dc < 1.15:
                    ca = op * smoothstep(1.15, 0.45, dc)
                    sr = sr * (1 - ca) + 255 * ca; sg = sg * (1 - ca) + 252 * ca; sb = sb * (1 - ca) + 255 * ca

            # Cleaner layered pastel hills
            hy1 = 222 + math.sin(u * 4.4 + 0.6) * 12.0
            if py > hy1 - 5:
                ha = smoothstep(hy1 - 5, hy1 + 5, py) * 0.68
                sr = sr * (1 - ha) + 184 * ha; sg = sg * (1 - ha) + 168 * ha; sb = sb * (1 - ha) + 232 * ha
            hy2 = 246 + math.sin(u * 3.8 + 2.4) * 10.0
            if py > hy2 - 5:
                ha = smoothstep(hy2 - 5, hy2 + 5, py) * 0.74
                sr = sr * (1 - ha) + 238 * ha; sg = sg * (1 - ha) + 196 * ha; sb = sb * (1 - ha) + 214 * ha

            # Crisp subtle sparkle bokeh
            for bx, by, br, bc, bo in (
                (58, 106, 20, (255, 255, 255), 0.34), (160, 182, 16, (255, 246, 222), 0.32),
                (366, 190, 22, (255, 255, 255), 0.28), (300, 244, 18, (255, 232, 238), 0.34),
            ):
                db = math.hypot(px - bx, py - by) / br
                if db < 1.15:
                    ba = bo * smoothstep(1.15, 0.65, db)
                    sr = sr * (1 - ba) + bc[0] * ba; sg = sg * (1 - ba) + bc[1] * ba; sb = sb * (1 - ba) + bc[2] * ba

            cv.blend_px(px, py, sr, sg, sb, cov)
            if d > -2.6:
                cv.blend_px(px, py, 255, 255, 255, cov * clamp(d + 2.2) * 0.98)

    # 4 Crisp frosted glass cards
    draw_glass_card(cv, 46, 8, 166, 58, 20, tint_alpha=0.54, border_w=1.8)
    draw_glass_card(cv, 34, 296, 174, 152, 30, tint_alpha=0.54, border_w=1.8)
    draw_glass_card(cv, 224, 296, 178, 64, 20, tint_alpha=0.56, border_w=1.8)
    draw_glass_card(cv, 224, 368, 178, 80, 24, tint_alpha=0.56, border_w=1.8)

    # Crisp divider inside mood+date card at y=381
    for py in range(380, 383):
        for px in range(36, 206):
            cv.blend_px(px, py, 255, 255, 255, 0.98 if py == 381 else 0.35)

    draw_health_icons(cv)
    draw_shortcut_tiles(cv)

    draw_filled_rrect(
        cv, 178, 456, 76, 4, 2, 2, 2, 2,
        lambda u, v, px, py: (255, 255, 255, 0.90),
        shadow_rgba=(68, 52, 118, 0.14)
    )

    write_png_rgba(os.path.join(OUT_IMG, "bg_skeleton.png"), W, H, cv.to_rgba_bytes(), rgb_only=True)


def bake_time_frost():
    W, H = 196, 72
    cv = Canvas(W, H, (0, 0, 0, 0))
    for py in range(H):
        for px in range(W):
            d = sdf_rrect(px + 0.5, py + 0.5, 0, 0, W, H, 0, 26, 22, 30)
            if d < 1.0:
                cov = clamp(0.5 - d)
                spec = max(0.0, 1.0 - py / 18.0) * 0.10
                cv.blend_px(px, py, 249, 246, 255, (0.68 + spec) * cov)
                if d > -1.8 and (py < 3 or px > W - 3 or (px > W - 26 and py < 26)):
                    cv.blend_px(px, py, 255, 255, 255, clamp(d + 1.5) * 0.95 * cov)
    write_png_rgba(os.path.join(OUT_IMG, "time_frost.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)


def bake_badge_ring():
    """102x80 overlay at (298, 2): shifted down 3px so tilted halo never clips top screen edge!"""
    W, H = 102, 80
    cv = Canvas(W, H, (0, 0, 0, 0))
    cx, cy = 51.0, 38.0
    for py in range(H):
        for px in range(W):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            if dist < 31.5:
                cov = clamp(30.2 - dist)
                t = clamp(dist / 30.2)
                cv.blend_px(px, py, 255 * (1 - t) + 220 * t, 255 * (1 - t) + 206 * t, 255 * (1 - t) + 250 * t, 0.94 * cov)
            ring = clamp(1.35 - abs(dist - 29.8))
            if ring > 0:
                cv.blend_px(px, py, 255, 255, 255, 0.98 * ring)

    hcx, hcy = 51.0, 19.0
    ang = math.radians(15.0)
    ca, sa = math.cos(ang), math.sin(ang)
    rx, ry = 39.0, 10.5
    for py in range(H):
        for px in range(W):
            lx, ly = px + 0.5 - hcx, py + 0.5 - hcy
            ux, uy = lx * ca - ly * sa, lx * sa + ly * ca
            norm = math.hypot(ux / rx, uy / ry)
            if norm > 0.05:
                grad = math.hypot(ux / (rx * rx), uy / (ry * ry))
                dist = abs(norm - 1.0) / (grad + 1e-6)
                if dist < 5.0:
                    cv.blend_px(px, py, 166, 140, 248, 0.36 * math.exp(-(dist * dist) / 9.0))
                    core = clamp(1.55 - dist)
                    if core > 0: cv.blend_px(px, py, 146, 120, 232, 0.96 * core)
    write_png_rgba(os.path.join(OUT_IMG, "badge_ring.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)


def bake_sprites():
    # Exact 1:1 native pixel match (238x238 hero, 64x64 mini) + full 24-bit color + crisp unsharp mask
    for name in ("watchface", "stretch", "hungry", "care", "poke_shy", "poke_pout", "happy"):
        sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, f"{name}.png"))
        bot_y = sh - 1
        while bot_y > 0:
            if any(sbuf[(bot_y * sw + x) * 4 + 3] > 20 for x in range(sw)): break
            bot_y -= 1
        sz = 238
        scaled = resize_area_rgba(sw, sh, sbuf, sz, sz)
        scaled = unsharp_mask_rgba(sz, sz, scaled, amount=0.58)
        shift_y = max(0, sz - int(round((bot_y + 1) * float(sz) / sh)))
        aligned = bytearray(sz * sz * 4)
        for y in range(sz):
            sy = y - shift_y
            if 0 <= sy < sz:
                aligned[y * sz * 4:(y + 1) * sz * 4] = scaled[sy * sz * 4:(sy + 1) * sz * 4]
        write_png_rgba(os.path.join(OUT_IMG, f"hero_{name}.png"), sz, sz, aligned)

    for name in ("happy", "stretch", "hungry", "care", "poke_shy", "poke_pout"):
        sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, f"{name}.png"))
        mbuf = resize_area_rgba(sw, sh, sbuf, 64, 64)
        mbuf = unsharp_mask_rgba(64, 64, mbuf, amount=0.45)
        write_png_rgba(os.path.join(OUT_IMG, f"mini_{name}.png"), 64, 64, mbuf)


if __name__ == "__main__":
    bake_bg_skeleton()
    bake_time_frost()
    bake_badge_ring()
    bake_sprites()
    tot = sum(os.path.getsize(os.path.join(OUT_IMG, fn)) for fn in os.listdir(OUT_IMG))
    print(f"Baked razor-sharp 1:1 24-bit assets! Total: {tot/1024:.1f} KB")
