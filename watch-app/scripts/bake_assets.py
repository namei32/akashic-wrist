#!/usr/bin/env python3
"""
v0.8.0 Full-Screen Starlight Motion & Persistent Mood Assets for REDMI Watch 6 (432x514, R=66)
- Bakes 5 full-screen 432x514 AMOLED starlight mood backdrops (zero card boxes, seamless R=66 melt):
  * bg_star_idle.png   (deep blue-violet starlight — calm)
  * bg_star_warm.png   (warm lavender-gold aurora — happy / care / salute)
  * bg_star_blush.png  (sakura-pink & berry-violet nebula — shy / pout / hungry)
  * bg_star_night.png  (serene midnight-indigo moonlight — sleepy / late-night)
  * bg_star_prop.png   (focused upper-center halo — proposal)
- Bakes 3 full-screen 432x514 RGBA animated FX overlays:
  * fx_ambient_stars.png (full-screen twinkling stars & corner glints for breathing sky)
  * fx_tap_wave.png      (full-screen R=66 bezel aura + expanding starlight ring + corner starbursts)
  * fx_tap_warm.png      (full-screen blush bezel glow + floating hearts & golden starbursts)
- Bakes smooth RGBA lower scrims + gradient confirm pill:
  * scrim_bottom.png (432x220 gentle lower fade behind spoken voice)
  * scrim_slots.png  (432x150 lighter bottom fade behind dynamic slots)
  * btn_approve_grad.png (202x54 R=27 violet gradient pill)
- Bakes ALL 8 luminous hero sprites (256x256 RGBA, soft lavender rim glow):
  * hero_watchface, hero_happy, hero_care, hero_sleepy, hero_stretch, hero_hungry, hero_poke_shy, hero_poke_pout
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


def lerp(a, b, t):
    return a + (b - a) * t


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
    assert bd == 8 and ct == 6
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
        ft = raw[idx]
        idx += 1
        ro = y * stride
        po = (y - 1) * stride
        for x in range(stride):
            v = raw[idx]
            idx += 1
            a = out[ro + x - bpp] if x >= bpp else 0
            b = out[po + x] if y > 0 else 0
            c = out[po + x - bpp] if (y > 0 and x >= bpp) else 0
            out[ro + x] = (
                v if ft == 0 else (
                    v + a if ft == 1 else (
                        v + b if ft == 2 else (
                            v + ((a + b) >> 1) if ft == 3 else v + paeth(a, b, c)
                        )
                    )
                )
            ) & 0xFF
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
                raw.append(buf[o])
                raw.append(buf[o + 1])
                raw.append(buf[o + 2])
    else:
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
        raw = bytearray()
        stride = w * 4
        for y in range(h):
            raw.append(0)
            raw.extend(buf[y * stride:(y + 1) * stride])
    with open(path, "wb") as f:
        f.write(
            b"\x89PNG\r\n\x1a\n"
            + make_chunk(b"IHDR", ihdr)
            + make_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + make_chunk(b"IEND", b"")
        )


def resize_area_rgba(src_w, src_h, src, dst_w, dst_h):
    out = bytearray(dst_w * dst_h * 4)
    sx = src_w / dst_w
    sy = src_h / dst_h
    for y in range(dst_h):
        sy0, sy1 = y * sy, (y + 1) * sy
        iy0, iy1 = max(0, int(math.floor(sy0))), min(src_h, int(math.ceil(sy1)))
        for x in range(dst_w):
            sx0, sx1 = x * sx, (x + 1) * sx
            ix0, ix1 = max(0, int(math.floor(sx0))), min(src_w, int(math.ceil(sx1)))
            ar = ag = ab = aa = wt = 0.0
            for py in range(iy0, iy1):
                wy = min(py + 1.0, sy1) - max(float(py), sy0)
                if wy <= 0:
                    continue
                row = py * src_w
                for px in range(ix0, ix1):
                    wx = min(px + 1.0, sx1) - max(float(px), sx0)
                    if wx <= 0:
                        continue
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


def enhance_anime_contrast(w, h, buf, contrast=1.12, sat=1.10, lift_dark=0.04):
    out = bytearray(buf)
    for i in range(0, w * h * 4, 4):
        if buf[i + 3] < 16:
            continue
        r, g, b = buf[i] / 255.0, buf[i + 1] / 255.0, buf[i + 2] / 255.0
        r = clamp((r - 0.50) * contrast + 0.50 + lift_dark * (1.0 - r))
        g = clamp((g - 0.50) * contrast + 0.50 + lift_dark * (1.0 - g))
        b = clamp((b - 0.50) * contrast + 0.50 + lift_dark * 1.3 * (1.0 - b))
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        r = clamp(lum + (r - lum) * sat)
        g = clamp(lum + (g - lum) * sat)
        b = clamp(lum + (b - lum) * sat)
        out[i] = int(r * 255.0)
        out[i + 1] = int(g * 255.0)
        out[i + 2] = int(b * 255.0)
    return out


def unsharp_mask_rgba(w, h, buf, amount=0.58):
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


def add_starlight_rim_glow(w, h, buf, glow_r=6.0, glow_alpha=0.38, rim_r=1.55):
    alpha = [buf[(y * w + x) * 4 + 3] / 255.0 for y in range(h) for x in range(w)]
    gi = int(math.ceil(glow_r))
    glow_offsets = []
    for dy in range(-gi, gi + 1):
        for dx in range(-gi, gi + 1):
            d = math.hypot(dx, dy)
            if d <= glow_r:
                glow_offsets.append((dx, dy, math.exp(-(d * d) / (glow_r * glow_r * 0.40))))

    ri = int(math.ceil(rim_r))
    rim_offsets = []
    for dy in range(-ri, ri + 1):
        for dx in range(-ri, ri + 1):
            d = math.hypot(dx, dy)
            if d <= rim_r + 0.55:
                rim_offsets.append((dx, dy, clamp(rim_r + 0.50 - d)))

    out = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            idx = y * w + x
            sa = alpha[idx]
            cr = cg = cb = ca = 0.0
            if sa < 0.99:
                gmax = 0.0
                for dx, dy, kw in glow_offsets:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        v = alpha[ny * w + nx] * kw
                        if v > gmax:
                            gmax = v
                            if gmax >= 0.99:
                                break
                if gmax > 0.01:
                    cr, cg, cb, ca = 196.0, 164.0, 255.0, gmax * glow_alpha

                rmax = 0.0
                for dx, dy, kw in rim_offsets:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        v = alpha[ny * w + nx] * kw
                        if v > rmax:
                            rmax = v
                            if rmax >= 0.99:
                                break
                if rmax > 0.01:
                    wa = rmax * 0.62
                    out_a = wa + ca * (1.0 - wa)
                    if out_a > 1e-5:
                        inv = 1.0 / out_a
                        cr = (250.0 * wa + cr * ca * (1.0 - wa)) * inv
                        cg = (244.0 * wa + cg * ca * (1.0 - wa)) * inv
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
    def __init__(self, w, h, bg=(0, 0, 0, 1.0)):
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


def sdf_rrect(px, py, x, y, w, h, r):
    cx, cy = x + w * 0.5, y + h * 0.5
    lx, ly = px - cx, py - cy
    qx = abs(lx) - (w * 0.5 - r)
    qy = abs(ly) - (h * 0.5 - r)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


def draw_four_point_star(cv, cx, cy, r_outer, cr, cg, cb, ca=0.92):
    pad = int(r_outer * 1.5) + 3
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            dx = abs(px + 0.5 - cx)
            dy = abs(py + 0.5 - cy)
            v = (dx / r_outer) ** 0.58 + (dy / r_outer) ** 0.58
            cov = clamp(0.65 - (v - 1.0) * r_outer * 0.55)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)
            dist = math.hypot(dx, dy)
            if dist < r_outer * 1.5:
                halo = math.exp(-(dist * dist) / (r_outer * r_outer * 0.45)) * 0.28
                cv.blend_px(px, py, cr, cg, cb, ca * halo)


def draw_star_dot(cv, cx, cy, rad, cr, cg, cb, ca=0.65):
    pad = int(rad) + 2
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            d = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            cov = clamp(rad + 0.5 - d)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)


def draw_soft_heart(cv, cx, cy, size, cr, cg, cb, ca=0.92):
    pad = int(size * 1.8) + 3
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            # Clean symmetrical anime heart SDF (normalized so width~2*size, height~2*size)
            x = abs((px + 0.5 - cx) / size)
            y = -(py + 0.5 - cy) / size + 0.52
            if x + y > 1.0:
                d = math.hypot(x - 0.25, y - 0.75) - (math.sqrt(2.0) / 4.0)
            else:
                d1 = math.hypot(x, y - 1.0)
                k = 0.5 * max(x + y, 0.0)
                d2 = math.hypot(x - k, y - k)
                d = min(d1, d2) * (1.0 if (x - y) > 0.0 else -1.0)
            cov = clamp(0.06 - d * size * 0.45)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)
            if d < 0.65:
                halo = math.exp(-(max(d, 0.0) ** 2) / 0.14) * 0.24
                cv.blend_px(px, py, cr, cg, cb, ca * halo)


def make_starlight_canvas(theme="calm", aura_y=302.0, aura_r=206.0):
    W, H = 432, 514
    palettes = {
        "calm": {
            "core": (132.0, 98.0, 236.0),
            "mid": (74.0, 58.0, 162.0),
            "edge": (34.0, 28.0, 88.0),
            "aurora1": (214.0, 168.0, 255.0, 0.44),
            "aurora2": (122.0, 206.0, 255.0, 0.36),
            "halo": (228.0, 200.0, 255.0, 0.46),
            "star_scale": 1.05,
        },
        "warm": {
            "core": (156.0, 92.0, 218.0),
            "mid": (88.0, 54.0, 152.0),
            "edge": (40.0, 26.0, 84.0),
            "aurora1": (255.0, 204.0, 142.0, 0.46),
            "aurora2": (252.0, 154.0, 232.0, 0.38),
            "halo": (255.0, 214.0, 246.0, 0.48),
            "star_scale": 1.08,
        },
        "blush": {
            "core": (168.0, 86.0, 202.0),
            "mid": (94.0, 50.0, 148.0),
            "edge": (42.0, 26.0, 84.0),
            "aurora1": (255.0, 156.0, 218.0, 0.48),
            "aurora2": (176.0, 164.0, 255.0, 0.40),
            "halo": (255.0, 196.0, 238.0, 0.50),
            "star_scale": 1.06,
        },
        "night": {
            "core": (94.0, 118.0, 218.0),
            "mid": (52.0, 68.0, 148.0),
            "edge": (24.0, 32.0, 80.0),
            "aurora1": (164.0, 222.0, 255.0, 0.42),
            "aurora2": (184.0, 162.0, 255.0, 0.34),
            "halo": (200.0, 226.0, 255.0, 0.45),
            "star_scale": 0.94,
        },
        "sub": {
            "core": (102.0, 78.0, 194.0),
            "mid": (64.0, 50.0, 144.0),
            "edge": (34.0, 28.0, 86.0),
            "aurora1": (218.0, 158.0, 255.0, 0.40),
            "aurora2": (122.0, 200.0, 255.0, 0.34),
            "halo": (190.0, 160.0, 255.0, 0.34),
            "star_scale": 0.90,
        },
    }
    p = palettes[theme]
    cv = Canvas(W, H, (28, 22, 74, 1.0))

    cx, cy = W * 0.50, aura_y
    rx, ry = W * 0.94, H * 0.80
    ax1, ay1 = W * 0.22, H * 0.16
    ax2, ay2 = W * 0.80, H * 0.80
    hx, hy = W * 0.50, aura_y

    c0, c1, c2 = p["core"], p["mid"], p["edge"]
    a1r, a1g, a1b, a1w = p["aurora1"]
    a2r, a2g, a2b, a2w = p["aurora2"]
    hr, hg, hb, hw = p["halo"]

    for y in range(H):
        ny = (y - cy) / ry
        ay1_d = (y - ay1) / (H * 0.44)
        ay2_d = (y - ay2) / (H * 0.46)
        hy_d = (y - hy) / aura_r
        for x in range(W):
            nx = (x - cx) / rx
            d = math.hypot(nx, ny)
            if d < 0.56:
                t = d / 0.56
                r = lerp(c0[0], c1[0], t)
                g = lerp(c0[1], c1[1], t)
                b = lerp(c0[2], c1[2], t)
            else:
                t = clamp((d - 0.56) / 0.62)
                r = lerp(c1[0], c2[0], t)
                g = lerp(c1[1], c2[1], t)
                b = lerp(c1[2], c2[2], t)

            ad1 = math.hypot((x - ax1) / (W * 0.60), ay1_d)
            if ad1 < 1.0:
                w1 = ((1.0 - ad1) ** 1.85) * a1w
                r, g, b = lerp(r, a1r, w1), lerp(g, a1g, w1), lerp(b, a1b, w1)

            ad2 = math.hypot((x - ax2) / (W * 0.58), ay2_d)
            if ad2 < 1.0:
                w2 = ((1.0 - ad2) ** 1.85) * a2w
                r, g, b = lerp(r, a2r, w2), lerp(g, a2g, w2), lerp(b, a2b, w2)

            hd = math.hypot((x - hx) / aura_r, hy_d)
            if hd < 1.0:
                wh = ((1.0 - hd) ** 1.75) * hw
                r, g, b = lerp(r, hr, wh), lerp(g, hg, wh), lerp(b, hb, wh)

            ed = sdf_rrect(x + 0.5, y + 0.5, 2, 2, W - 4, H - 4, 64)
            if ed > -6.0:
                vig = smoothstep(-6.0, 3.0, ed) * 0.16
                r *= (1.0 - vig)
                g *= (1.0 - vig)
                b *= (1.0 - vig)

            i = y * W + x
            cv.r[i], cv.g[i], cv.b[i], cv.a[i] = r, g, b, 1.0

    # Subtle base flank stars (animated twinkle layer adds dynamic full-screen stars on top)
    sc = p["star_scale"]
    if theme == "sub":
        stars = (
            (38, 62, 5.0, (246, 236, 255), 0.56),
            (394, 58, 5.4, (224, 240, 255), 0.58),
            (32, 434, 4.6, (255, 226, 246), 0.50),
            (400, 430, 4.8, (226, 236, 255), 0.52),
        )
    else:
        stars = (
            (52, 118, 6.6, (248, 238, 255), 0.82),
            (380, 112, 7.2, (232, 242, 255), 0.84),
            (42, 290, 5.4, (255, 228, 248), 0.76),
            (390, 280, 5.8, (234, 224, 255), 0.78),
        )
    for sx, sy, sr, col, ca in stars:
        draw_four_point_star(cv, sx, sy, sr, col[0], col[1], col[2], ca * sc)

    return cv


def bake_backgrounds():
    for fname, theme, ay, ar in (
        ("bg_star_idle.png", "calm", 282.0, 210.0),
        ("bg_star_warm.png", "warm", 278.0, 214.0),
        ("bg_star_blush.png", "blush", 278.0, 214.0),
        ("bg_star_night.png", "night", 284.0, 206.0),
        ("bg_star_prop.png", "calm", 176.0, 204.0),
        ("bg_sub_nebula.png", "sub", 224.0, 220.0),
    ):
        cv = make_starlight_canvas(theme=theme, aura_y=ay, aura_r=ar)
        write_png_rgba(os.path.join(OUT_IMG, fname), 432, 514, cv.to_rgba_bytes(), rgb_only=True)


def bake_fullscreen_fx():
    W, H = 432, 514

    # 1. Full-screen breathing ambient starfield (spans all 4 corners & edges)
    cv_amb = Canvas(W, H, (0, 0, 0, 0.0))
    amb_stars = (
        (38, 72, 7.2, (246, 238, 255), 0.90),
        (392, 68, 7.6, (255, 240, 210), 0.92),
        (74, 174, 5.2, (216, 232, 255), 0.80),
        (364, 182, 5.6, (255, 218, 244), 0.84),
        (32, 344, 6.4, (232, 222, 255), 0.86),
        (400, 348, 6.8, (255, 232, 214), 0.88),
        (68, 454, 5.8, (220, 234, 255), 0.82),
        (366, 456, 6.0, (255, 214, 242), 0.84),
    )
    for sx, sy, sr, col, ca in amb_stars:
        draw_four_point_star(cv_amb, sx, sy, sr, col[0], col[1], col[2], ca)
    amb_dots = (
        (108, 66, 1.8, (236, 224, 255), 0.72),
        (326, 62, 1.8, (255, 238, 206), 0.72),
        (26, 218, 1.9, (220, 232, 255), 0.68),
        (406, 224, 1.9, (255, 218, 242), 0.68),
        (50, 412, 1.7, (236, 220, 255), 0.65),
        (382, 410, 1.7, (218, 236, 255), 0.65),
        (132, 478, 1.6, (255, 232, 246), 0.62),
        (300, 478, 1.6, (226, 218, 255), 0.62),
    )
    for dx, dy, dr, col, ca in amb_dots:
        draw_star_dot(cv_amb, dx, dy, dr, col[0], col[1], col[2], ca)
    write_png_rgba(os.path.join(OUT_IMG, "fx_ambient_stars.png"), W, H, cv_amb.to_rgba_bytes(), rgb_only=False)

    # 2. Delicate translucent R=66 bezel aurora rim (216x257 -> 432x514 pure opacity, NO muddy grey inner ring!)
    FW, FH = 216, 257
    for fname, mode in (("fx_tap_wave.png", "star"), ("fx_tap_warm.png", "warm")):
        cv = Canvas(FW, FH, (0, 0, 0, 0.0))
        for y in range(FH):
            for x in range(FW):
                # Refined edge-to-edge R=66 jewel-toned translucent aurora rim against all 4 borders
                ed = sdf_rrect(x + 0.5, y + 0.5, 0, 0, FW, FH, 33.0)
                if ed <= 0.5 and ed > -26.0:
                    rim = math.exp(-((ed + 2.2) ** 2) / 14.0) * 0.46
                    soft = math.exp(-((ed + 9.0) ** 2) / 96.0) * 0.16
                    a = clamp(rim + soft, 0.0, 0.50)
                    if a > 0.01:
                        if mode == "star":
                            cv.blend_px(x, y, 168.0, 128.0, 255.0, a)
                        else:
                            cv.blend_px(x, y, 255.0, 118.0, 192.0, a)

        write_png_rgba(os.path.join(OUT_IMG, fname), FW, FH, cv.to_rgba_bytes(), rgb_only=False)

    # 3. Full-screen rising starbursts / hearts layer (432x514 sparse RGBA — razor-sharp & tiny ~6 KB, animates translateY!)
    for fname, mode in (("fx_rise_star.png", "star"), ("fx_rise_warm.png", "warm")):
        cv = Canvas(W, H, (0, 0, 0, 0.0))
        if mode == "star":
            stars = (
                (46, 86, 13.0, (255, 248, 255), 0.96),
                (386, 90, 13.5, (218, 240, 255), 0.96),
                (28, 222, 10.5, (224, 206, 255), 0.94),
                (404, 232, 11.0, (255, 234, 194), 0.94),
                (48, 378, 12.0, (210, 236, 255), 0.95),
                (384, 384, 12.5, (255, 214, 246), 0.95),
                (118, 456, 9.5, (238, 226, 255), 0.90),
                (314, 454, 9.8, (255, 238, 208), 0.90),
                (138, 62, 8.2, (226, 238, 255), 0.88),
                (294, 64, 8.4, (248, 222, 255), 0.88),
            )
            for sx, sy, sr, col, ca in stars:
                draw_four_point_star(cv, sx, sy, sr, col[0], col[1], col[2], ca)
            dots = (
                (82, 140, 3.0, (238, 228, 255), 0.84),
                (352, 146, 3.2, (255, 236, 204), 0.84),
                (64, 304, 2.8, (212, 238, 255), 0.82),
                (368, 308, 3.0, (255, 216, 242), 0.82),
                (170, 474, 2.6, (230, 224, 255), 0.78),
                (264, 472, 2.6, (255, 234, 204), 0.78),
            )
            for dx, dy, dr, col, ca in dots:
                draw_star_dot(cv, dx, dy, dr, col[0], col[1], col[2], ca)
        else:
            hearts = (
                (52, 108, 15.0, (255, 134, 194), 0.96),
                (380, 112, 15.5, (255, 156, 208), 0.96),
                (44, 360, 14.0, (255, 128, 188), 0.94),
                (388, 356, 14.5, (255, 168, 212), 0.94),
                (128, 454, 12.0, (255, 150, 200), 0.90),
                (306, 452, 12.0, (255, 142, 194), 0.90),
            )
            for hx, hy, hs, col, ca in hearts:
                draw_soft_heart(cv, hx, hy, hs, col[0], col[1], col[2], ca)
            stars = (
                (30, 236, 11.0, (255, 236, 194), 0.95),
                (402, 234, 11.5, (255, 222, 244), 0.95),
                (136, 64, 9.5, (255, 238, 202), 0.92),
                (296, 64, 9.8, (255, 214, 238), 0.92),
                (76, 430, 8.8, (255, 234, 204), 0.90),
                (356, 430, 9.0, (255, 220, 246), 0.90),
            )
            for sx, sy, sr, col, ca in stars:
                draw_four_point_star(cv, sx, sy, sr, col[0], col[1], col[2], ca)
        write_png_rgba(os.path.join(OUT_IMG, fname), W, H, cv.to_rgba_bytes(), rgb_only=False)


def bake_scrims():
    """Soft translucent twilight-indigo lower veil (NO black curtain!) so aurora glows while white text pops."""
    W = 432
    H = 220
    buf = bytearray(W * H * 4)
    for y in range(H):
        t = y / float(H - 1)
        if t < 0.40:
            a = (smoothstep(0.0, 0.40, t) ** 1.65) * 0.12
        elif t < 0.78:
            a = lerp(0.12, 0.42, smoothstep(0.40, 0.78, t))
        else:
            a = lerp(0.42, 0.52, smoothstep(0.78, 1.0, t))
        ab = int(clamp(a * 255.0, 0, 255))
        row = y * W * 4
        for x in range(W):
            o = row + x * 4
            buf[o], buf[o + 1], buf[o + 2], buf[o + 3] = 32, 22, 82, ab
    write_png_rgba(os.path.join(OUT_IMG, "scrim_bottom.png"), W, H, buf, rgb_only=False)

    H2 = 150
    buf2 = bytearray(W * H2 * 4)
    for y in range(H2):
        t = y / float(H2 - 1)
        a = (smoothstep(0.0, 1.0, t) ** 1.55) * 0.44
        ab = int(clamp(a * 255.0, 0, 255))
        row = y * W * 4
        for x in range(W):
            o = row + x * 4
            buf2[o], buf2[o + 1], buf2[o + 2], buf2[o + 3] = 32, 22, 82, ab
    write_png_rgba(os.path.join(OUT_IMG, "scrim_slots.png"), W, H2, buf2, rgb_only=False)


def bake_ui_accents():
    W, H, R = 202, 54, 27
    cv = Canvas(W, H, (0, 0, 0, 0))
    for py in range(H):
        for px in range(W):
            d = sdf_rrect(px + 0.5, py + 0.5, 1, 1, W - 2, H - 2, R - 1)
            if d >= 1.0:
                continue
            cov = clamp(0.5 - d)
            t = clamp((px / W) * 0.65 + (py / H) * 0.35)
            r = lerp(172.0, 122.0, t)
            g = lerp(132.0, 92.0, t)
            b = lerp(255.0, 246.0, t)
            if py < 18:
                sh = ((1.0 - py / 18.0) ** 1.8) * 0.20
                r, g, b = lerp(r, 255.0, sh), lerp(g, 255.0, sh), lerp(b, 255.0, sh)
            cv.blend_px(px, py, r, g, b, cov)
            if -1.5 < d < 0.4:
                bcov = cov * clamp(d + 1.5)
                cv.blend_px(px, py, 246.0, 236.0, 255.0, 0.62 * bcov)
    write_png_rgba(os.path.join(OUT_IMG, "btn_approve_grad.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)


def draw_music_note(cv, cx, cy, scale, cr, cg, cb, ca=0.92, beamed=False):
    """Draw crisp anti-aliased glowing ♪ or ♫ musical note using analytical SDF."""
    def draw_head(hx, hy, rx, ry):
        pad = int(max(rx, ry) * 2.2) + 3
        ang = -0.35
        ca_a, sa_a = math.cos(ang), math.sin(ang)
        for py in range(max(0, int(hy) - pad), min(cv.h, int(hy) + pad + 1)):
            for px in range(max(0, int(hx) - pad), min(cv.w, int(hx) + pad + 1)):
                dx = px + 0.5 - hx
                dy = py + 0.5 - hy
                ux = dx * ca_a - dy * sa_a
                uy = dx * sa_a + dy * ca_a
                d = math.hypot(ux / rx, uy / ry)
                cov = clamp((1.0 - d) * min(rx, ry) + 0.5)
                if cov > 0:
                    cv.blend_px(px, py, cr, cg, cb, ca * cov)
                elif d < 2.0:
                    halo = math.exp(-((d - 1.0) ** 2) * 2.8) * 0.24
                    cv.blend_px(px, py, cr, cg, cb, ca * halo)

    def draw_seg(x0, y0, x1, y1, half_w):
        xlo = max(0, int(min(x0, x1) - half_w - 4))
        xhi = min(cv.w, int(max(x0, x1) + half_w + 5))
        ylo = max(0, int(min(y0, y1) - half_w - 4))
        yhi = min(cv.h, int(max(y0, y1) + half_w + 5))
        vx, vy = x1 - x0, y1 - y0
        l2 = max(1e-5, vx * vx + vy * vy)
        for py in range(ylo, yhi):
            for px in range(xlo, xhi):
                t = clamp(((px + 0.5 - x0) * vx + (py + 0.5 - y0) * vy) / l2)
                dist = math.hypot(px + 0.5 - (x0 + t * vx), py + 0.5 - (y0 + t * vy))
                cov = clamp(half_w + 0.5 - dist)
                if cov > 0:
                    cv.blend_px(px, py, cr, cg, cb, ca * cov)
                elif dist < half_w + 4.0:
                    halo = math.exp(-((dist - half_w) ** 2) * 0.35) * 0.22
                    cv.blend_px(px, py, cr, cg, cb, ca * halo)

    rx, ry = 5.2 * scale, 3.8 * scale
    stem_h = 20.0 * scale
    hw = 1.45 * scale
    if not beamed:
        draw_head(cx, cy, rx, ry)
        sx = cx + rx * 0.78
        draw_seg(sx, cy, sx, cy - stem_h, hw)
        # Elegant curved flag (2 segments)
        draw_seg(sx, cy - stem_h, sx + 7.5 * scale, cy - stem_h + 4.2 * scale, hw * 1.15)
        draw_seg(sx + 7.5 * scale, cy - stem_h + 4.2 * scale, sx + 5.8 * scale, cy - stem_h + 11.5 * scale, hw * 0.9)
    else:
        dx_pair = 13.5 * scale
        draw_head(cx - dx_pair * 0.5, cy + 2.0 * scale, rx * 0.92, ry * 0.92)
        draw_head(cx + dx_pair * 0.5, cy - 1.5 * scale, rx * 0.92, ry * 0.92)
        sx1 = cx - dx_pair * 0.5 + rx * 0.72
        sx2 = cx + dx_pair * 0.5 + rx * 0.72
        top1 = cy + 2.0 * scale - stem_h
        top2 = cy - 1.5 * scale - stem_h
        draw_seg(sx1, cy + 2.0 * scale, sx1, top1, hw)
        draw_seg(sx2, cy - 1.5 * scale, sx2, top2, hw)
        draw_seg(sx1, top1, sx2, top2, hw * 1.55)


def draw_snowflake(cv, cx, cy, r, cr, cg, cb, ca=0.88):
    """Soft crystalline 6-arm glowing snowflake."""
    pad = int(r * 1.6) + 3
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            dx = px + 0.5 - cx
            dy = py + 0.5 - cy
            dist = math.hypot(dx, dy)
            if dist > r * 1.55:
                continue
            ang = math.atan2(dy, dx)
            # Fold into 6-fold symmetry (pi/3)
            sector = abs(((ang + math.pi) % (math.pi / 3.0)) - (math.pi / 6.0))
            perp = dist * math.sin(sector)
            arm_cov = clamp((0.85 + 0.05 * r) - perp) * clamp((r - dist) * 0.8 + 0.5)
            core = math.exp(-(dist * dist) / max(1.5, (r * 0.38) ** 2)) * 0.85
            halo = math.exp(-(dist * dist) / max(3.0, (r * 0.85) ** 2)) * 0.25
            val = clamp(max(arm_cov * 0.82, core) + halo)
            if val > 0.01:
                cv.blend_px(px, py, cr, cg, cb, ca * val)


def bake_symbiote_fx():
    """Bake Phase 1 Cyber Symbiote procedural FX overlays + 6 luminous 56x56 stardust orbs."""
    W, H = 432, 514

    # 1. fx_music_notes.png (glowing neon notes framing Chuu-chuu, center face clear)
    cv = Canvas(W, H, (0, 0, 0, 0))
    notes = (
        (56, 152, 1.15, (196, 181, 253), 0.94, True),
        (370, 148, 1.05, (253, 224, 71), 0.92, False),
        (44, 286, 0.95, (244, 114, 182), 0.90, False),
        (382, 272, 1.12, (167, 139, 250), 0.94, True),
        (82, 372, 0.85, (147, 197, 253), 0.86, False),
        (348, 366, 0.90, (251, 191, 36), 0.88, False),
        (132, 96, 0.78, (233, 213, 255), 0.82, False),
        (304, 102, 0.82, (249, 168, 212), 0.84, True),
    )
    for nx, ny, sc, col, alpha, bm in notes:
        draw_music_note(cv, nx, ny, sc, col[0], col[1], col[2], alpha, beamed=bm)
    for sx, sy, sr, col, ca in (
        (34, 212, 6.5, (254, 240, 138), 0.85),
        (398, 216, 7.0, (216, 180, 254), 0.85),
        (74, 114, 5.5, (191, 219, 254), 0.78),
        (356, 326, 6.0, (251, 207, 232), 0.80),
    ):
        draw_four_point_star(cv, sx, sy, sr, col[0], col[1], col[2], ca)
    write_png_rgba(os.path.join(OUT_IMG, "fx_music_notes.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)

    # 2. fx_weather_snow.png (gentle glowing snowfall, subtle center clearance)
    cv = Canvas(W, H, (0, 0, 0, 0))
    flakes = (
        (48, 72, 8.5, 0.92), (124, 118, 5.5, 0.78), (318, 86, 7.8, 0.90), (386, 132, 6.2, 0.86),
        (36, 196, 7.2, 0.88), (94, 238, 4.8, 0.72), (344, 212, 6.8, 0.84), (398, 256, 8.2, 0.90),
        (54, 324, 6.6, 0.86), (112, 374, 5.0, 0.76), (322, 344, 5.4, 0.78), (376, 386, 7.6, 0.88),
        (78, 442, 6.0, 0.80), (192, 54, 4.5, 0.66), (254, 70, 5.2, 0.70), (350, 444, 6.4, 0.82),
        (166, 152, 3.8, 0.42), (280, 146, 4.0, 0.44), (218, 434, 4.8, 0.56),
    )
    for fx, fy, fr, fa in flakes:
        draw_snowflake(cv, fx, fy, fr, 224, 240, 255, fa)
    for dx, dy, dr, da in (
        (26, 128, 2.5, 0.74), (72, 166, 2.2, 0.68), (146, 84, 2.0, 0.62), (288, 52, 2.4, 0.70),
        (366, 178, 2.6, 0.78), (406, 324, 2.4, 0.74), (30, 388, 2.5, 0.74), (154, 458, 2.2, 0.66),
        (292, 452, 2.3, 0.68), (392, 74, 2.1, 0.64), (86, 294, 2.0, 0.60), (346, 286, 2.2, 0.64),
    ):
        draw_star_dot(cv, dx, dy, dr, 232, 244, 255, da)
    write_png_rgba(os.path.join(OUT_IMG, "fx_weather_snow.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)

    # 3. fx_weather_rain.png (fine slanted translucent starlight rain streaks)
    cv = Canvas(W, H, (0, 0, 0, 0))
    streaks = (
        (42, 60, 46, 0.55), (96, 118, 52, 0.48), (168, 42, 40, 0.36), (274, 58, 44, 0.38),
        (344, 96, 54, 0.52), (394, 68, 48, 0.56), (32, 210, 56, 0.56), (82, 276, 48, 0.46),
        (356, 220, 52, 0.50), (402, 284, 56, 0.56), (56, 356, 50, 0.52), (124, 412, 44, 0.42),
        (316, 370, 48, 0.46), (378, 408, 52, 0.52), (218, 426, 36, 0.32),
    )
    for sx, sy, slen, sa in streaks:
        for step in range(slen):
            t = step / float(max(1, slen - 1))
            px = int(round(sx - t * slen * 0.24))
            py = int(round(sy + t * slen))
            a = sa * (t ** 1.2) * (1.0 - max(0.0, t - 0.85) * 5.0)
            cv.blend_px(px, py, 166, 216, 255, a)
            cv.blend_px(px + 1, py, 198, 232, 255, a * 0.55)
    write_png_rgba(os.path.join(OUT_IMG, "fx_weather_rain.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)

    # 4. fx_weather_sun.png (half-res 216x257 soft warm sunbeams — 4x less RAM & file size)
    HW, HH = W // 2, H // 2
    cv = Canvas(HW, HH, (0, 0, 0, 0))
    for py in range(HH):
        for px in range(HW):
            dx = px * 2.0 - 380.0
            dy = py * 2.0 - 24.0
            dist = math.hypot(dx, dy)
            if dist > 430.0:
                continue
            ang = math.atan2(dy, dx)
            ray = (0.5 + 0.5 * math.cos((ang - 2.32) * 7.0)) ** 3.2
            falloff = math.exp(-(dist * dist) / (260.0 * 260.0))
            glow = math.exp(-(dist * dist) / (125.0 * 125.0)) * 0.24
            a = clamp(ray * falloff * 0.22 + glow, 0.0, 0.34)
            if a > 0.005:
                cv.blend_px(px, py, 255, 224, 152, a)
    write_png_rgba(os.path.join(OUT_IMG, "fx_weather_sun.png"), HW, HH, cv.to_rgba_bytes(), rgb_only=False)

    # 5. fx_fog_light.png & fx_fog_heavy.png (half-res 216x257 frosted misty glass around R=66 bezel)
    for fname, max_a, reach in (("fx_fog_light.png", 0.44, 72.0), ("fx_fog_heavy.png", 0.72, 128.0)):
        cv = Canvas(HW, HH, (0, 0, 0, 0))
        for py in range(HH):
            for px in range(HW):
                fxp = px * 2.0 + 1.0
                fyp = py * 2.0 + 1.0
                d_edge = -sdf_rrect(fxp, fyp, 2, 2, W - 4, H - 4, 66)
                if d_edge < 0.0 or d_edge > reach:
                    continue
                t = 1.0 - (d_edge / reach)
                wisp = 0.82 + 0.18 * math.sin(fxp * 0.032 + fyp * 0.021) * math.cos(fyp * 0.028 - fxp * 0.017)
                a = (t ** 1.75) * max_a * wisp
                if a > 0.004:
                    cv.blend_px(px, py, 214, 224, 248, a)
        if "heavy" in fname:
            for bx, by, br, ba in (
                (22, 59, 4.5, 0.22), (194, 67, 5.2, 0.24), (18, 143, 5.5, 0.24),
                (197, 147, 4.8, 0.22), (38, 204, 5.0, 0.20), (178, 206, 4.5, 0.20),
            ):
                draw_star_dot(cv, bx, by, br, 232, 240, 255, ba)
        write_png_rgba(os.path.join(OUT_IMG, fname), HW, HH, cv.to_rgba_bytes(), rgb_only=False)

    # 6. fx_firework.png (multi-color celebratory starburst fireworks for wake/orb burst)
    cv = Canvas(W, H, (0, 0, 0, 0))
    bursts = (
        (68, 122, 18.0, (253, 224, 71), 0.96),
        (364, 126, 19.0, (244, 114, 182), 0.96),
        (46, 268, 15.0, (103, 232, 249), 0.94),
        (386, 264, 16.0, (196, 181, 253), 0.94),
        (98, 404, 16.0, (110, 231, 183), 0.92),
        (334, 402, 17.0, (251, 191, 36), 0.92),
        (164, 72, 12.0, (216, 180, 254), 0.90),
        (268, 74, 12.5, (254, 240, 138), 0.90),
    )
    for bx, by, br, col, ba in bursts:
        draw_four_point_star(cv, bx, by, br, col[0], col[1], col[2], ba)
        # Radiating mini sparks around each firework burst
        for k in range(6):
            ang = k * (math.pi / 3.0) + 0.28
            sx = bx + math.cos(ang) * (br * 1.45)
            sy = by + math.sin(ang) * (br * 1.45)
            draw_star_dot(cv, sx, sy, 2.4, col[0], col[1], col[2], ba * 0.85)
    write_png_rgba(os.path.join(OUT_IMG, "fx_firework.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)

    # 7. Six 56x56 luminous stardust orbs
    orb_specs = (
        ("orb_craft.png", (192, 132, 252), (243, 232, 255)),
        ("orb_rest.png", (56, 189, 248), (224, 242, 254)),
        ("orb_vital.png", (52, 211, 153), (209, 250, 229)),
        ("orb_spark.png", (251, 191, 36), (254, 249, 195)),
        ("orb_parcel.png", (251, 146, 60), (255, 237, 213)),
        ("orb_lore.png", (244, 114, 182), (252, 231, 243)),
    )
    OSZ = 56
    for fname, base_col, core_col in orb_specs:
        cv = Canvas(OSZ, OSZ, (0, 0, 0, 0))
        cx, cy = OSZ * 0.5, OSZ * 0.5
        for py in range(OSZ):
            for px in range(OSZ):
                dist = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
                if dist > 27.5:
                    continue
                # Outer soft aura
                if dist >= 19.5:
                    halo = math.exp(-((dist - 19.5) ** 2) / 18.0) * 0.42
                    cv.blend_px(px, py, base_col[0], base_col[1], base_col[2], halo)
                else:
                    # Translucent crystal orb body + specular rim
                    t = dist / 19.5
                    body_a = lerp(0.55, 0.24, t)
                    cv.blend_px(px, py, base_col[0], base_col[1], base_col[2], body_a)
                    # Crisp luminous glass rim
                    rim = math.exp(-((dist - 18.2) ** 2) / 1.8) * 0.88
                    cv.blend_px(px, py, core_col[0], core_col[1], core_col[2], rim)
                    # Upper-left glass highlight crescent
                    hd = math.hypot(px + 0.5 - (cx - 6.0), py + 0.5 - (cy - 6.5))
                    if hd < 8.5:
                        hi = math.exp(-(hd * hd) / 16.0) * 0.48
                        cv.blend_px(px, py, 255, 255, 255, hi)
        # Radiant 4-point star inside orb
        draw_four_point_star(cv, cx, cy, 10.5, core_col[0], core_col[1], core_col[2], 0.96)
        write_png_rgba(os.path.join(OUT_IMG, fname), OSZ, OSZ, cv.to_rgba_bytes(), rgb_only=False)


def bake_sprites():
    for name in ("watchface", "happy", "sleepy", "care", "stretch", "hungry", "poke_shy", "poke_pout", "music", "study", "cold"):
        src_p = os.path.join(SRC_ASSETS, f"{name}.png")
        if not os.path.exists(src_p):
            continue
        sw, sh, sbuf = read_png_rgba(src_p)
        bot_y = sh - 1
        while bot_y > 0:
            if any(sbuf[(bot_y * sw + x) * 4 + 3] > 20 for x in range(sw)):
                break
            bot_y -= 1
        sz = 256
        scaled = resize_area_rgba(sw, sh, sbuf, sz, sz)
        scaled = enhance_anime_contrast(sz, sz, scaled, contrast=1.12, sat=1.12, lift_dark=0.055)
        scaled = unsharp_mask_rgba(sz, sz, scaled, amount=0.58)
        shift_y = max(0, sz - int(round((bot_y + 1) * float(sz) / sh)) - 2)
        aligned = bytearray(sz * sz * 4)
        for y in range(sz):
            sy = y - shift_y
            if 0 <= sy < sz:
                aligned[y * sz * 4:(y + 1) * sz * 4] = scaled[sy * sz * 4:(sy + 1) * sz * 4]
        lit = add_starlight_rim_glow(sz, sz, aligned, glow_r=6.0, glow_alpha=0.38, rim_r=1.55)
        write_png_rgba(os.path.join(OUT_IMG, f"hero_{name}.png"), sz, sz, lit)

    # Bake 1:1 area-antialiased mini avatars (64x64 & 128x128) for Screen 2 Q&A to avoid Vela nearest-neighbor jaggedness
    qa_minis = (
        ("qa_care.png", "care", 64),
        ("qa_sleepy.png", "sleepy", 64),
        ("qa_hungry.png", "hungry", 64),
        ("qa_study.png", "study", 64),
        ("qa_music.png", "music", 64),
        ("qa_shy.png", "poke_shy", 64),
        ("qa_rest_happy.png", "happy", 128),
    )
    for out_fn, src_key, msz in qa_minis:
        src_p = os.path.join(SRC_ASSETS, f"{src_key}.png")
        if not os.path.exists(src_p):
            continue
        sw, sh, sbuf = read_png_rgba(src_p)
        mscaled = resize_area_rgba(sw, sh, sbuf, msz, msz)
        mscaled = enhance_anime_contrast(msz, msz, mscaled, contrast=1.10, sat=1.10, lift_dark=0.05)
        mscaled = unsharp_mask_rgba(msz, msz, mscaled, amount=0.45)
        mlit = add_starlight_rim_glow(msz, msz, mscaled, glow_r=2.8, glow_alpha=0.34, rim_r=1.15)
        write_png_rgba(os.path.join(OUT_IMG, out_fn), msz, msz, mlit)


def prune_obsolete_images():
    obsolete = (
        "bg_v6.png",
        "bg_pad_idle.png",
        "bg_pad_prop.png",
        "time_frost.png",
        "badge_ring.png",
        "bar_grad.png",
        "peek_care.png",
        "ic_clock.png",
        "ic_heart.png",
        "ic_step.png",
        "ic_water.png",
        "mini_happy.png",
        "mini_care.png",
        "mini_poke_shy.png",
        "mini_poke_pout.png",
        "mini_hungry.png",
        "mini_stretch.png",
    )
    for fn in obsolete:
        p = os.path.join(OUT_IMG, fn)
        if os.path.exists(p):
            os.remove(p)


if __name__ == "__main__":
    prune_obsolete_images()
    bake_backgrounds()
    bake_fullscreen_fx()
    bake_symbiote_fx()
    bake_scrims()
    bake_ui_accents()
    bake_sprites()
    tot = sum(os.path.getsize(os.path.join(OUT_IMG, fn)) for fn in os.listdir(OUT_IMG))
    print(f"Baked v0.16.0 Project Symbiote 3-Screen assets! Total: {tot / 1024:.1f} KB")
