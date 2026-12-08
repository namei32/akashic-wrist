#!/usr/bin/env python3
"""
Bake 432x514 Yuuka-style frosted-glass watch assets for REDMI Watch 6 (Xiaomi Vela).
Pure Python standard library (struct + zlib + math), zero external dependencies.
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
    pos = 8
    idat = bytearray()
    w = h = bd = ct = 0
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        ty = data[pos + 4:pos + 8]
        ck = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if ty == b"IHDR":
            w, h, bd, ct = struct.unpack(">IIBB", ck[:10])
        elif ty == b"IDAT":
            idat.extend(ck)
        elif ty == b"IEND":
            break
    assert bd == 8 and ct == 6, (path, bd, ct)
    raw = zlib.decompress(bytes(idat))
    bpp = 4
    stride = w * bpp
    out = bytearray(h * stride)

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
            if ft == 0: r = v
            elif ft == 1: r = (v + a) & 0xFF
            elif ft == 2: r = (v + b) & 0xFF
            elif ft == 3: r = (v + ((a + b) >> 1)) & 0xFF
            else: r = (v + paeth(a, b, c)) & 0xFF
            out[ro + x] = r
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
    """Area-averaged premultiplied resize: ultra-clean edges without jagged white halos."""
    out = bytearray(dst_w * dst_h * 4)
    sx = src_w / dst_w
    sy = src_h / dst_h
    for y in range(dst_h):
        sy0 = y * sy
        sy1 = (y + 1) * sy
        iy0 = max(0, int(math.floor(sy0)))
        iy1 = min(src_h, int(math.ceil(sy1)))
        for x in range(dst_w):
            sx0 = x * sx
            sx1 = (x + 1) * sx
            ix0 = max(0, int(math.floor(sx0)))
            ix1 = min(src_w, int(math.ceil(sx1)))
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
                    ar += src[si] * wa
                    ag += src[si + 1] * wa
                    ab += src[si + 2] * wa
                    aa += wa
                    wt += w
            di = (y * dst_w + x) * 4
            if wt > 0 and aa > 1e-4:
                out[di] = int(clamp(ar / aa, 0, 255))
                out[di + 1] = int(clamp(ag / aa, 0, 255))
                out[di + 2] = int(clamp(ab / aa, 0, 255))
                out[di + 3] = int(clamp((aa / wt) * 255.0, 0, 255))
    return out


class Canvas:
    def __init__(self, w, h, bg=(0, 0, 0, 0)):
        self.w = w
        self.h = h
        self.r = [float(bg[0])] * (w * h)
        self.g = [float(bg[1])] * (w * h)
        self.b = [float(bg[2])] * (w * h)
        self.a = [float(bg[3])] * (w * h)

    def blend_px(self, x, y, cr, cg, cb, ca):
        if ca <= 0.001 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = y * self.w + x
        da = self.a[i]
        out_a = ca + da * (1.0 - ca)
        if out_a <= 1e-6:
            return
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

    def blit_rgba(self, sx, sy, sw, sh, src, clip_fn=None):
        for py in range(sh):
            dy = sy + py
            if dy < 0 or dy >= self.h:
                continue
            for px in range(sw):
                dx = sx + px
                if dx < 0 or dx >= self.w:
                    continue
                si = (py * sw + px) * 4
                ca = src[si + 3] / 255.0
                if ca <= 0.002:
                    continue
                if clip_fn is not None:
                    cm = clip_fn(dx + 0.5, dy + 0.5)
                    if cm <= 0.002:
                        continue
                    ca *= cm
                self.blend_px(dx, dy, src[si], src[si + 1], src[si + 2], ca)


def sdf_rrect(px, py, x, y, w, h, rtl, rtr, rbr, rbl):
    cx = x + w * 0.5
    cy = y + h * 0.5
    lx = px - cx
    ly = py - cy
    r = (rtl if ly < 0 else rbl) if lx < 0 else (rtr if ly < 0 else rbr)
    qx = abs(lx) - (w * 0.5 - r)
    qy = abs(ly) - (h * 0.5 - r)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


def box_blur_region(cv, x0, y0, x1, y1, radius=7):
    pad = radius * 2
    rx0, ry0 = max(0, x0 - pad), max(0, y0 - pad)
    rx1, ry1 = min(cv.w, x1 + pad), min(cv.h, y1 + pad)
    rw, rh = rx1 - rx0, ry1 - ry0
    rr, gg, bb = [0.0] * (rw * rh), [0.0] * (rw * rh), [0.0] * (rw * rh)
    for y in range(rh):
        so = (ry0 + y) * cv.w + rx0
        do = y * rw
        rr[do:do + rw] = cv.r[so:so + rw]
        gg[do:do + rw] = cv.g[so:so + rw]
        bb[do:do + rw] = cv.b[so:so + rw]

    def pass_blur(arr):
        tmp = [0.0] * (rw * rh)
        inv = 1.0 / (2 * radius + 1)
        for y in range(rh):
            row = y * rw
            acc = arr[row] * (radius + 1)
            for k in range(1, radius + 1):
                acc += arr[row + min(rw - 1, k)]
            for x in range(rw):
                tmp[row + x] = acc * inv
                acc += arr[row + min(rw - 1, x + radius + 1)] - arr[row + max(0, x - radius)]
        out = [0.0] * (rw * rh)
        for x in range(rw):
            acc = tmp[x] * (radius + 1)
            for k in range(1, radius + 1):
                acc += tmp[min(rh - 1, k) * rw + x]
            for y in range(rh):
                out[y * rw + x] = acc * inv
                acc += tmp[min(rh - 1, y + radius + 1) * rw + x] - tmp[max(0, y - radius) * rw + x]
        return out

    for _ in range(2):
        rr = pass_blur(rr); gg = pass_blur(gg); bb = pass_blur(bb)
    return rx0, ry0, rw, rh, rr, gg, bb


def draw_glass_card(cv, x, y, w, h, r, tint_alpha=0.40, border_w=2.0, border_alpha=0.92, shadow_alpha=0.13):
    sp = 15
    for py in range(max(0, y - 4), min(cv.h, y + h + sp)):
        for px in range(max(0, x - sp), min(cv.w, x + w + sp)):
            d = sdf_rrect(px + 0.5, py + 0.5 - 5.0, x, y, w, h, r, r, r, r)
            if 0 < d < 14.0:
                cv.blend_px(px, py, 74, 56, 128, shadow_alpha * math.exp(-(d * d) / 46.0))

    rx0, ry0, rw, rh, br, bg, bb = box_blur_region(cv, x, y, x + w, y + h, radius=7)
    for py in range(max(0, y - 2), min(cv.h, y + h + 2)):
        for px in range(max(0, x - 2), min(cv.w, x + w + 2)):
            d = sdf_rrect(px + 0.5, py + 0.5, x, y, w, h, r, r, r, r)
            if d < 1.2:
                cov = clamp(0.5 - d)
                bi = (py - ry0) * rw + (px - rx0)
                top_spec = max(0.0, 1.0 - (py - y) / 18.0) * 0.14
                ta = clamp(tint_alpha + top_spec)
                cv.blend_px(px, py, br[bi] * (1 - ta) + 255 * ta, bg[bi] * (1 - ta) + 255 * ta, bb[bi] * (1 - ta) + 255 * ta, cov)
                if d > -(border_w + 0.9):
                    b_in = clamp(d + border_w + 0.5)
                    cv.blend_px(px, py, 255, 255, 255, cov * b_in * border_alpha)


def draw_filled_rrect(cv, x, y, w, h, rtl, rtr, rbr, rbl, color_fn, border_w=0.0, border_rgba=(255, 255, 255, 0.8), shadow_rgba=None):
    if shadow_rgba:
        sr, sg, sb, sa_max = shadow_rgba
        for py in range(max(0, y - 4), min(cv.h, y + h + 14)):
            for px in range(max(0, x - 12), min(cv.w, x + w + 12)):
                d = sdf_rrect(px + 0.5, py + 0.5 - 4.0, x, y, w, h, rtl, rtr, rbr, rbl)
                if 0 < d < 12.0:
                    cv.blend_px(px, py, sr, sg, sb, sa_max * math.exp(-(d * d) / 36.0))
    for py in range(max(0, y - 2), min(cv.h, y + h + 2)):
        for px in range(max(0, x - 2), min(cv.w, x + w + 2)):
            d = sdf_rrect(px + 0.5, py + 0.5, x, y, w, h, rtl, rtr, rbr, rbl)
            if d < 1.2:
                cov = clamp(0.5 - d)
                cr, cg, cb, ca = color_fn((px - x) / max(1, w), (py - y) / max(1, h), px, py)
                cv.blend_px(px, py, cr, cg, cb, ca * cov)
                if border_w > 0 and d > -(border_w + 0.8):
                    b_in = clamp(d + border_w + 0.5)
                    cv.blend_px(px, py, border_rgba[0], border_rgba[1], border_rgba[2], border_rgba[3] * cov * b_in)


def draw_line_aa(cv, x0, y0, x1, y1, thickness, cr, cg, cb, ca=1.0):
    pad = int(thickness) + 3
    minx, maxx = max(0, int(min(x0, x1)) - pad), min(cv.w - 1, int(max(x0, x1)) + pad)
    miny, maxy = max(0, int(min(y0, y1)) - pad), min(cv.h - 1, int(max(y0, y1)) + pad)
    dx, dy = x1 - x0, y1 - y0
    l2 = dx * dx + dy * dy + 1e-9
    half = thickness * 0.5
    for py in range(miny, maxy + 1):
        for px in range(minx, maxx + 1):
            t = clamp(((px + 0.5 - x0) * dx + (py + 0.5 - y0) * dy) / l2)
            dist = math.hypot(px + 0.5 - (x0 + t * dx), py + 0.5 - (y0 + t * dy))
            cov = clamp(half + 0.6 - dist)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_circle_aa(cv, cx, cy, rad, cr, cg, cb, ca=1.0, stroke=None):
    pad = int(rad + (stroke or 0)) + 3
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            cov = clamp(rad + 0.5 - dist) if stroke is None else clamp(stroke * 0.5 + 0.6 - abs(dist - rad))
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_crisp_heart(cv, cx, cy, half_w, cr, cg, cb, ca=0.95):
    """Classic 45-deg rotated square + 2 circles union: 100% clean crisp heart, zero artifacts."""
    inv_sq2 = 0.70710678
    s = half_w * 0.72
    for py in range(int(cy - half_w * 2), int(cy + half_w * 2 + 2)):
        for px in range(int(cx - half_w * 2), int(cx + half_w * 2 + 2)):
            dx = (px + 0.5) - cx
            dy = (py + 0.5) - (cy - half_w * 0.08)
            # Rotate +45 deg so bottom tip is square corner (+s, +s)
            u = (dx + dy) * inv_sq2
            v = (-dx + dy) * inv_sq2
            # Box [-s, s] x [-s, s]
            d_box = math.hypot(max(abs(u) - s, 0.0), max(abs(v) - s, 0.0)) + min(max(abs(u) - s, abs(v) - s), 0.0)
            # Two circles centered on top-left and top-right edges of rotated box
            d_c1 = math.hypot(u - 0.0, v + s) - s
            d_c2 = math.hypot(u + s, v - 0.0) - s
            d = min(d_box, d_c1, d_c2)
            cov = clamp(0.65 - d)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_health_icons(cv):
    """4 crisp, evenly padded deep-plum icons inside 2x2 health card (x:224, y:336, w:178, h:66)."""
    c = (58, 42, 100)
    # Left col center x=244->249, Right col center x=332; Top row y=354, Bottom row y=384
    draw_crisp_heart(cv, 249.0, 355.0, 5.2, *c, 0.95)

    # Footprints / steps at (332, 354)
    draw_circle_aa(cv, 329, 351.5, 2.9, *c, 0.95)
    draw_circle_aa(cv, 329, 357.5, 1.9, *c, 0.95)
    draw_circle_aa(cv, 336, 349.5, 2.9, *c, 0.95)
    draw_circle_aa(cv, 336, 355.5, 1.9, *c, 0.95)

    # Clock (sit time) at (249, 384)
    draw_circle_aa(cv, 249, 384, 6.4, *c, 0.95, stroke=1.9)
    draw_line_aa(cv, 249, 384, 249, 379.8, 1.9, *c, 0.95)
    draw_line_aa(cv, 249, 384, 252.5, 386, 1.9, *c, 0.95)

    # Water drop (vitality) at (332, 384)
    cx, cy = 332.5, 386.0
    for py in range(375, 394):
        for px in range(324, 342):
            dx = (px + 0.5 - cx)
            dy = (py + 0.5 - cy)
            if dy >= 0:
                d = math.hypot(dx, dy) - 5.3
            else:
                t = clamp(-dy / 8.2)
                d = abs(dx) - 5.3 * (1.0 - t)
                if dy < -8.2:
                    d = math.hypot(dx, dy + 8.2)
            cov = clamp(0.65 - d)
            if cov > 0:
                cv.blend_px(px, py, c[0], c[1], c[2], cov * 0.95)


def draw_shortcut_tiles(cv):
    """Two glossy centered iOS-like shortcut tiles inside dock (x:224, y:410, w:178, h:80)."""
    # Vertically centered: y=419..481 (h=62, 9px margin top & bottom)
    # Left tile: 饿了 (x:236, y:419, w:70, h:62, r:17)
    def eat_grad(u, v, px, py):
        t = clamp(u * 0.45 + v * 0.75)
        r = 255 * (1 - t) + 225 * t
        g = 181 * (1 - t) + 107 * t
        b = 158 * (1 - t) + 98 * t
        spec = max(0.0, 1.0 - v * 3.0) * 0.22
        return (r * (1 - spec) + 255 * spec, g * (1 - spec) + 255 * spec, b * (1 - spec) + 255 * spec, 1.0)

    draw_filled_rrect(
        cv, 236, 419, 70, 62, 17, 17, 17, 17, eat_grad,
        border_w=1.5, border_rgba=(255, 255, 255, 0.74),
        shadow_rgba=(220, 105, 95, 0.24)
    )
    # Bowl icon positioned upper-middle (y=440) leaving room below for "饿了" text
    cx, cy = 271.0, 441.0
    for py in range(440, 455):
        for px in range(256, 287):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            if dist <= 10.6:
                cv.blend_px(px, py, 255, 255, 255, 0.26 * clamp(10.6 - dist))
            ring = clamp(1.25 - abs(dist - 10.0))
            if ring > 0:
                cv.blend_px(px, py, 255, 255, 255, 0.96 * ring)
    draw_line_aa(cv, 260.5, 441, 281.5, 441, 2.1, 255, 255, 255, 0.96)
    for sx in (266.0, 271.0, 276.0):
        draw_line_aa(cv, sx, 436.5, sx + 0.6, 431.5, 1.9, 255, 255, 255, 0.94)

    # Right tile: 提醒 (x:319, y:419, w:70, h:62, r:17)
    def rem_grad(u, v, px, py):
        t = clamp(u * 0.45 + v * 0.75)
        r = 160 * (1 - t) + 96 * t
        g = 166 * (1 - t) + 76 * t
        b = 250 * (1 - t) + 198 * t
        spec = max(0.0, 1.0 - v * 3.0) * 0.22
        return (r * (1 - spec) + 255 * spec, g * (1 - spec) + 255 * spec, b * (1 - spec) + 255 * spec, 1.0)

    draw_filled_rrect(
        cv, 319, 419, 70, 62, 17, 17, 17, 17, rem_grad,
        border_w=1.5, border_rgba=(255, 255, 255, 0.74),
        shadow_rgba=(102, 82, 198, 0.24)
    )
    # Bell icon positioned upper-middle (y=440) leaving room below for "提醒" text
    bx, by = 354.0, 440.0
    draw_circle_aa(cv, bx, by - 2.0, 6.6, 255, 255, 255, 0.25)
    draw_circle_aa(cv, bx, by - 2.0, 6.6, 255, 255, 255, 0.95, stroke=1.9)
    draw_line_aa(cv, bx - 8.8, by + 5.8, bx + 8.8, by + 5.8, 2.2, 255, 255, 255, 0.96)
    draw_line_aa(cv, bx - 6.6, by - 2.0, bx - 8.2, by + 5.8, 2.0, 255, 255, 255, 0.96)
    draw_line_aa(cv, bx + 6.6, by - 2.0, bx + 8.2, by + 5.8, 2.0, 255, 255, 255, 0.96)
    draw_circle_aa(cv, bx, by + 8.8, 2.0, 255, 255, 255, 0.96)


def bake_bg_skeleton():
    W, H = 432, 514
    cv = Canvas(W, H, (221, 210, 250, 1.0))

    for y in range(H):
        for x in range(W):
            s = x * 0.62 + y * 0.78
            if s < 175:
                r, g, b = 210.0, 236.0, 250.0
            elif s < 355:
                t = smoothstep(173, 177, s)
                r, g, b = 210 * (1 - t) + 221 * t, 236 * (1 - t) + 210 * t, 250.0
            elif s < 505:
                t = smoothstep(353, 357, s)
                r, g, b = 221 * (1 - t) + 252 * t, 210 * (1 - t) + 233 * t, 250 * (1 - t) + 215 * t
            else:
                t = smoothstep(503, 507, s)
                r, g, b = 252 * (1 - t) + 249 * t, 233 * (1 - t) + 220 * t, 215 * (1 - t) + 232 * t

            d1 = math.hypot((x - 95) / 260.0, (y - 72) / 280.0)
            g1 = max(0.0, 1.0 - d1) ** 2 * 0.42
            d2 = math.hypot((x - 360) / 240.0, (y - 455) / 240.0)
            g2 = max(0.0, 1.0 - d2) ** 2 * 0.35
            r = r * (1 - g1) + 255 * g1; g = g * (1 - g1) + 255 * g1; b = b * (1 - g1) + 255 * g1
            r = r * (1 - g2) + 255 * g2; g = g * (1 - g2) + 246 * g2; b = b * (1 - g2) + 236 * g2
            i = y * W + x
            cv.r[i], cv.g[i], cv.b[i], cv.a[i] = r, g, b, 1.0

    # Central Hero Scene Frame (x:8, y:80, w:416, h:241, r:34)
    fx, fy, fw, fh, fr = 8, 80, 416, 241, 34
    for py in range(fy - 4, fy + fh + 18):
        for px in range(max(0, fx - 8), min(W, fx + fw + 8)):
            d = sdf_rrect(px + 0.5, py + 0.5 - 6.0, fx, fy, fw, fh, fr, fr, fr, fr)
            if 0 < d < 16.0:
                cv.blend_px(px, py, 68, 50, 120, 0.14 * math.exp(-(d * d) / 56.0))

    for py in range(fy - 1, fy + fh + 2):
        for px in range(fx - 1, fx + fw + 2):
            d = sdf_rrect(px + 0.5, py + 0.5, fx, fy, fw, fh, fr, fr, fr, fr)
            if d >= 1.2:
                continue
            cov = clamp(0.5 - d)
            u = (px - fx) / fw
            v = (py - fy) / fh
            if v < 0.50:
                t = v / 0.50
                sr, sg, sb = 168 * (1 - t) + 210 * t, 200 * (1 - t) + 199 * t, 245 * (1 - t) + 246 * t
            elif v < 0.84:
                t = (v - 0.50) / 0.34
                sr, sg, sb = 210 * (1 - t) + 246 * t, 199 * (1 - t) + 223 * t, 246 * (1 - t) + 234 * t
            else:
                t = (v - 0.84) / 0.16
                sr, sg, sb = 246 * (1 - t) + 252 * t, 223 * (1 - t) + 235 * t, 234 * (1 - t) + 218 * t

            ds = math.hypot((u - 0.22) * 1.4, (v - 0.22) * 1.2)
            sh = max(0.0, 1.0 - ds) ** 2 * 0.62
            sr = sr * (1 - sh) + 255 * sh; sg = sg * (1 - sh) + 252 * sh; sb = sb * (1 - sh) + 244 * sh

            for cx, cy, rx, ry, op in (
                (82, 138, 72, 28, 0.72), (130, 148, 52, 22, 0.58),
                (338, 132, 74, 26, 0.70), (292, 144, 50, 20, 0.52),
            ):
                dc = math.hypot((px - cx) / rx, (py - cy) / ry)
                if dc < 1.3:
                    ca = op * (smoothstep(1.3, 0.15, dc) ** 1.4)
                    sr = sr * (1 - ca) + 255 * ca; sg = sg * (1 - ca) + 251 * ca; sb = sb * (1 - ca) + 255 * ca

            hy1 = 248 + math.sin(u * 4.4 + 0.6) * 14.0
            if py > hy1 - 12:
                ha = smoothstep(hy1 - 12, hy1 + 14, py) * 0.62
                sr = sr * (1 - ha) + 194 * ha; sg = sg * (1 - ha) + 180 * ha; sb = sb * (1 - ha) + 236 * ha
            hy2 = 274 + math.sin(u * 3.8 + 2.4) * 12.0
            if py > hy2 - 12:
                ha = smoothstep(hy2 - 12, hy2 + 14, py) * 0.68
                sr = sr * (1 - ha) + 240 * ha; sg = sg * (1 - ha) + 206 * ha; sb = sb * (1 - ha) + 220 * ha

            for bx, by, br, bc, bo in (
                (58, 118, 28, (255, 255, 255), 0.36), (160, 206, 22, (255, 246, 222), 0.34),
                (366, 214, 30, (255, 255, 255), 0.30), (300, 274, 24, (255, 232, 238), 0.36),
            ):
                db = math.hypot(px - bx, py - by) / br
                if db < 1.35:
                    ba = bo * smoothstep(1.35, 0.35, db)
                    sr = sr * (1 - ba) + bc[0] * ba; sg = sg * (1 - ba) + bc[1] * ba; sb = sb * (1 - ba) + bc[2] * ba

            cv.blend_px(px, py, sr, sg, sb, cov)
            if d > -3.2:
                cv.blend_px(px, py, 255, 255, 255, cov * clamp(d + 2.6) * 0.95)

    # 4 Frosted glass cards
    draw_glass_card(cv, 48, 10, 164, 64, 22, tint_alpha=0.40, border_w=2.0)
    draw_glass_card(cv, 34, 336, 174, 154, 32, tint_alpha=0.40, border_w=2.0)
    draw_glass_card(cv, 224, 336, 178, 66, 21, tint_alpha=0.42, border_w=2.0)
    draw_glass_card(cv, 224, 410, 178, 80, 24, tint_alpha=0.42, border_w=2.0)

    # Divider line inside mood+date card (y=425)
    for py in range(424, 427):
        for px in range(36, 206):
            cv.blend_px(px, py, 255, 255, 255, 0.92 if py == 425 else 0.45)

    draw_health_icons(cv)
    draw_shortcut_tiles(cv)

    # Bottom indicator bar
    draw_filled_rrect(
        cv, 178, 499, 76, 5, 2.5, 2.5, 2.5, 2.5,
        lambda u, v, px, py: (255, 255, 255, 0.88),
        shadow_rgba=(68, 52, 118, 0.16)
    )

    out_path = os.path.join(OUT_IMG, "bg_skeleton.png")
    write_png_rgba(out_path, W, H, cv.to_rgba_bytes(), rgb_only=True)
    return cv, out_path


def bake_time_frost():
    """206x80 frosted pad at (10, 239) flush inside hero frame left/bottom wall (zero double-white border)."""
    W, H = 206, 80
    cv = Canvas(W, H, (0, 0, 0, 0))
    for py in range(H):
        for px in range(W):
            d = sdf_rrect(px + 0.5, py + 0.5, 0, 0, W, H, 0, 28, 24, 32)
            if d < 1.0:
                cov = clamp(0.5 - d)
                spec = max(0.0, 1.0 - py / 22.0) * 0.12
                # Higher opacity frosted milky lavender-white for crisp time legibility
                cv.blend_px(px, py, 246, 242, 255, (0.58 + spec) * cov)
                # Subtle bright highlight ONLY on top & right inner seam (never left/bottom where frame stroke sits)
                if d > -2.0 and (py < 3 or px > W - 3 or (px > W - 28 and py < 28)):
                    cv.blend_px(px, py, 255, 255, 255, clamp(d + 1.6) * 0.85 * cov)
    out_path = os.path.join(OUT_IMG, "time_frost.png")
    write_png_rgba(out_path, W, H, cv.to_rgba_bytes(), rgb_only=False)
    return cv, out_path


def bake_badge_ring():
    """108x88 overlay at (295, 0): raised 3px so circle sits cleanly above hero frame with breathing room."""
    W, H = 108, 88
    cv = Canvas(W, H, (0, 0, 0, 0))
    # Center screen (349, 41) -> local (54, 41), radius 35 (bottom y=76, clean 4px gap above hero y=80)
    cx, cy = 54.0, 41.0
    for py in range(H):
        for px in range(W):
            dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            if dist < 36.5:
                cov = clamp(35.0 - dist)
                t = clamp(dist / 35.0)
                cv.blend_px(px, py, 255 * (1 - t) + 220 * t, 255 * (1 - t) + 206 * t, 255 * (1 - t) + 250 * t, 0.90 * cov)
            ring = clamp(1.5 - abs(dist - 34.4))
            if ring > 0:
                cv.blend_px(px, py, 255, 255, 255, 0.96 * ring)

    # Tilted (-16 deg) glowing lavender halo ellipse
    hcx, hcy = 54.0, 18.0
    ang = math.radians(16.0)
    ca, sa = math.cos(ang), math.sin(ang)
    rx, ry = 45.0, 13.5
    for py in range(H):
        for px in range(W):
            lx, ly = px + 0.5 - hcx, py + 0.5 - hcy
            ux, uy = lx * ca - ly * sa, lx * sa + ly * ca
            norm = math.hypot(ux / rx, uy / ry)
            if norm > 0.05:
                grad = math.hypot(ux / (rx * rx), uy / (ry * ry))
                dist = abs(norm - 1.0) / (grad + 1e-6)
                if dist < 7.0:
                    cv.blend_px(px, py, 180, 156, 252, 0.42 * math.exp(-(dist * dist) / 14.0))
                    core = clamp(1.7 - dist)
                    if core > 0:
                        cv.blend_px(px, py, 162, 138, 240, 0.92 * core)
    out_path = os.path.join(OUT_IMG, "badge_ring.png")
    write_png_rgba(out_path, W, H, cv.to_rgba_bytes(), rgb_only=False)
    return cv, out_path


def bake_sprites_and_icon():
    # Hero sprites: 266x266 placed at screen (106, 54) -> bottom sits flush at y=320 (inner bottom of hero frame),
    # while top breaks cleanly above y=80!
    hero_names = ["watchface", "stretch", "hungry", "care", "poke_shy", "poke_pout", "happy"]
    mini_names = ["happy", "stretch", "hungry", "care", "poke_shy", "poke_pout"]

    def posterize_gentle(buf):
        # Gentle 5-bit quantization (32 levels/ch) keeps standard RGBA8888 for 100% LVGL compatibility while halving PNG size
        for i in range(0, len(buf), 4):
            a = buf[i + 3]
            if a < 8:
                buf[i] = buf[i + 1] = buf[i + 2] = buf[i + 3] = 0
            else:
                buf[i] = (buf[i] + 4) // 8 * 8 if buf[i] < 248 else 255
                buf[i + 1] = (buf[i + 1] + 4) // 8 * 8 if buf[i + 1] < 248 else 255
                buf[i + 2] = (buf[i + 2] + 4) // 8 * 8 if buf[i + 2] < 248 else 255
                buf[i + 3] = 255 if a > 246 else ((a + 8) // 16 * 16)
        return buf

    for name in hero_names:
        sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, f"{name}.png"))
        bot_y = sh - 1
        while bot_y > 0:
            if any(sbuf[(bot_y * sw + x) * 4 + 3] > 20 for x in range(sw)):
                break
            bot_y -= 1
        sz = 224
        scaled = resize_area_rgba(sw, sh, sbuf, sz, sz)
        scaled_bot = int(round((bot_y + 1) * float(sz) / sh))
        shift_y = max(0, sz - scaled_bot)
        aligned = bytearray(sz * sz * 4)
        for y in range(sz):
            sy = y - shift_y
            if 0 <= sy < sz:
                aligned[y * sz * 4:(y + 1) * sz * 4] = scaled[sy * sz * 4:(sy + 1) * sz * 4]
        posterize_gentle(aligned)
        write_png_rgba(os.path.join(OUT_IMG, f"hero_{name}.png"), sz, sz, aligned)

    for name in mini_names:
        sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, f"{name}.png"))
        mbuf = resize_area_rgba(sw, sh, sbuf, 70, 70)
        # Circular soft clip for clean badge & mood fit
        write_png_rgba(os.path.join(OUT_IMG, f"mini_{name}.png"), 70, 70, mbuf)

    # Launcher icon 96x96
    icv = Canvas(96, 96, (0, 0, 0, 0))
    draw_filled_rrect(
        icv, 2, 2, 92, 92, 24, 24, 24, 24,
        lambda u, v, px, py: (218 + 30 * v, 206 + 24 * v, 252 - 12 * v, 1.0),
        border_w=2.5, border_rgba=(255, 255, 255, 0.95)
    )
    sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, "watchface.png"))
    abuf = resize_area_rgba(sw, sh, sbuf, 86, 86)
    icv.blit_rgba(5, 8, 86, 86, abuf, clip_fn=lambda px, py: clamp(0.5 - sdf_rrect(px, py, 2, 2, 92, 92, 24, 24, 24, 24)))
    write_png_rgba(OUT_ICON, 96, 96, icv.to_rgba_bytes())


def bake_composite_preview(bg_cv, frost_cv, badge_cv):
    cv = Canvas(bg_cv.w, bg_cv.h)
    cv.r = bg_cv.r[:]; cv.g = bg_cv.g[:]; cv.b = bg_cv.b[:]; cv.a = bg_cv.a[:]
    # Hero flush on bottom of hero frame (y=53..319)
    hw, hh, hbuf = read_png_rgba(os.path.join(OUT_IMG, "hero_watchface.png"))
    cv.blit_rgba(112, 53, 266, 266, resize_area_rgba(hw, hh, hbuf, 266, 266))
    # Time frosted pad flush at (10, 239)
    cv.blit_rgba(10, 239, frost_cv.w, frost_cv.h, frost_cv.to_rgba_bytes())
    # Badge ring & mini avatar at (295, 0) / (314, 7)
    cv.blit_rgba(295, 0, badge_cv.w, badge_cv.h, badge_cv.to_rgba_bytes())
    mw, mh, mbuf = read_png_rgba(os.path.join(OUT_IMG, "mini_happy.png"))
    cv.blit_rgba(314, 7, mw, mh, mbuf, clip_fn=lambda px, py: clamp(33.0 - math.hypot(px - 349.0, py - 41.0)))
    # Mood mini avatar flush on divider line y=424
    cv.blit_rgba(136, 354, mw, mh, mbuf, clip_fn=lambda px, py: 1.0 if py <= 424 else 0.0)
    write_png_rgba("/tmp/sg3_preview.png", cv.w, cv.h, cv.to_rgba_bytes(), rgb_only=True)


if __name__ == "__main__":
    bg_cv, _ = bake_bg_skeleton()
    frost_cv, _ = bake_time_frost()
    badge_cv, _ = bake_badge_ring()
    bake_sprites_and_icon()
    bake_composite_preview(bg_cv, frost_cv, badge_cv)
    total = sum(os.path.getsize(os.path.join(OUT_IMG, fn)) for fn in os.listdir(OUT_IMG))
    print(f"Re-baked cleanly! Total img assets: {total/1024:.1f} KB")
