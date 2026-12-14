#!/usr/bin/env python3
"""
v0.7.0 Giant-Character Zero-Dialog-Box Starlight AMOLED Assets for REDMI Watch 6 (432x514, R=66)
- Bakes 24-bit true-color borderless AMOLED starlight backdrops with centered hero aura (ZERO card boxes!):
  * bg_star_idle.png  (rich blue-violet starlight + centered lavender aura + crisp 4-point stars)
  * bg_star_night.png (calmer midnight indigo starlight for late-night sky warmth)
  * bg_star_prop.png  (upper-center luminous hero halo for giant 284x284 proposal/expression mode)
- Bakes smooth RGBA alpha scrims so floating borderless spoken text stays razor-sharp over hero hem:
  * scrim_bottom.png  (432x320 transparent -> deep starlight black vertical fade)
  * scrim_slots.png   (432x150 lighter bottom fade behind dynamic whisper slots)
- Bakes slim, warm gradient reply pill:
  * btn_approve_grad.png (202x54 R=27 diagonal soft violet gradient pill)
- Bakes 6 luminous hero sprites (256x256 RGBA, soft lavender rim glow):
  * hero_watchface.png, hero_happy.png, hero_sleepy.png, hero_care.png, hero_poke_shy.png, hero_poke_pout.png
- Prunes legacy card/box/progress-bar/mini assets so release .rpk stays light (~1 MB).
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
    """Crisp anime readability on dark AMOLED without crushing dark outfit details."""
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


def add_starlight_rim_glow(w, h, buf, glow_r=5.0, glow_alpha=0.28, rim_r=1.2):
    """Subtle luminous lavender rim + soft purple glow so character pops naturally on AMOLED starlight."""
    alpha = [buf[(y * w + x) * 4 + 3] / 255.0 for y in range(h) for x in range(w)]
    gi = int(math.ceil(glow_r))
    glow_offsets = []
    for dy in range(-gi, gi + 1):
        for dx in range(-gi, gi + 1):
            d = math.hypot(dx, dy)
            if d <= glow_r:
                glow_offsets.append((dx, dy, math.exp(-(d * d) / (glow_r * glow_r * 0.36))))

    ri = int(math.ceil(rim_r))
    rim_offsets = []
    for dy in range(-ri, ri + 1):
        for dx in range(-ri, ri + 1):
            d = math.hypot(dx, dy)
            if d <= rim_r + 0.5:
                rim_offsets.append((dx, dy, clamp(rim_r + 0.45 - d)))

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
                    cr, cg, cb, ca = 152.0, 124.0, 255.0, gmax * glow_alpha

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
                    wa = rmax * 0.42
                    out_a = wa + ca * (1.0 - wa)
                    if out_a > 1e-5:
                        inv = 1.0 / out_a
                        cr = (224.0 * wa + cr * ca * (1.0 - wa)) * inv
                        cg = (212.0 * wa + cg * ca * (1.0 - wa)) * inv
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
    pad = int(r_outer) + 3
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            dx = abs(px + 0.5 - cx)
            dy = abs(py + 0.5 - cy)
            v = (dx / r_outer) ** 0.58 + (dy / r_outer) ** 0.58
            cov = clamp(0.65 - (v - 1.0) * r_outer * 0.55)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)
            dist = math.hypot(dx, dy)
            if dist < r_outer * 1.4:
                halo = math.exp(-(dist * dist) / (r_outer * r_outer * 0.45)) * 0.22
                cv.blend_px(px, py, cr, cg, cb, ca * halo)


def draw_star_dot(cv, cx, cy, rad, cr, cg, cb, ca=0.65):
    pad = int(rad) + 2
    for py in range(max(0, int(cy) - pad), min(cv.h, int(cy) + pad + 1)):
        for px in range(max(0, int(cx) - pad), min(cv.w, int(cx) + pad + 1)):
            d = math.hypot(px + 0.5 - cx, py + 0.5 - cy)
            cov = clamp(rad + 0.5 - d)
            if cov > 0:
                cv.blend_px(px, py, cr, cg, cb, ca * cov)


def make_starlight_canvas(night=False, aura_y=304.0, aura_r=182.0):
    W, H = 432, 514
    cv = Canvas(W, H, (4, 4, 9, 1.0))

    cx = W * 0.50
    cy = aura_y
    rx = W * 0.88
    ry = H * 0.72

    ax = W * 0.22
    ay = H * 0.20

    hx, hy = W * 0.50, aura_y

    for y in range(H):
        ny = (y - cy) / ry
        ay_d = (y - ay) / (H * 0.34)
        hy_d = (y - hy) / aura_r
        for x in range(W):
            nx = (x - cx) / rx
            d = math.hypot(nx, ny)
            if night:
                if d < 0.48:
                    t = d / 0.48
                    r = lerp(36.0, 14.0, t)
                    g = lerp(28.0, 13.0, t)
                    b = lerp(84.0, 36.0, t)
                else:
                    t = clamp((d - 0.48) / 0.62)
                    r = lerp(14.0, 3.0, t)
                    g = lerp(13.0, 3.0, t)
                    b = lerp(36.0, 7.0, t)
            else:
                if d < 0.48:
                    t = d / 0.48
                    r = lerp(64.0, 23.0, t)
                    g = lerp(46.0, 19.0, t)
                    b = lerp(138.0, 56.0, t)
                else:
                    t = clamp((d - 0.48) / 0.62)
                    r = lerp(23.0, 4.0, t)
                    g = lerp(19.0, 4.0, t)
                    b = lerp(56.0, 10.0, t)

            # Soft aurora wash upper-left
            ad = math.hypot((x - ax) / (W * 0.48), ay_d)
            if ad < 1.0:
                aglow = ((1.0 - ad) ** 2.2) * (0.14 if night else 0.22)
                r = lerp(r, 178.0 if not night else 118.0, aglow)
                g = lerp(g, 128.0 if not night else 98.0, aglow)
                b = lerp(b, 252.0, aglow)

            # Centered luminous aura behind giant Jiujiu
            hd = math.hypot((x - hx) / aura_r, hy_d)
            if hd < 1.0:
                hg = ((1.0 - hd) ** 1.9) * (0.22 if night else 0.34)
                r = lerp(r, 158.0, hg)
                g = lerp(g, 122.0, hg)
                b = lerp(b, 255.0, hg)

            # Smooth AMOLED corner fade for R=66 bezel
            ed = sdf_rrect(x + 0.5, y + 0.5, 6, 6, W - 12, H - 12, 62)
            if ed > -18.0:
                vig = smoothstep(-18.0, 6.0, ed) * 0.58
                r *= (1.0 - vig)
                g *= (1.0 - vig)
                b *= (1.0 - vig)

            i = y * W + x
            cv.r[i], cv.g[i], cv.b[i], cv.a[i] = r, g, b, 1.0

    # Framing sparkle stars positioned in the open flanks so they never collide with centered text
    stars = (
        (54, 118, 6.8, (236, 224, 255), 0.88),
        (378, 114, 7.6, (218, 232, 255), 0.90),
        (46, 286, 5.4, (255, 220, 244), 0.78),
        (388, 276, 5.8, (220, 210, 255), 0.80),
    )
    for sx, sy, sr, col, ca in stars:
        draw_four_point_star(cv, sx, sy, sr, col[0], col[1], col[2], ca * (0.72 if night else 1.0))

    dust = (
        (96, 86, 1.4, (212, 206, 255), 0.42),
        (338, 84, 1.4, (196, 224, 255), 0.42),
        (64, 204, 1.3, (226, 210, 255), 0.38),
        (368, 198, 1.3, (255, 234, 248), 0.40),
        (52, 378, 1.2, (198, 188, 246), 0.34),
        (380, 370, 1.2, (198, 188, 246), 0.34),
    )
    for dx, dy, dr, col, ca in dust:
        draw_star_dot(cv, dx, dy, dr, col[0], col[1], col[2], ca)

    return cv


def bake_backgrounds():
    cv_day = make_starlight_canvas(night=False, aura_y=306.0, aura_r=184.0)
    write_png_rgba(os.path.join(OUT_IMG, "bg_star_idle.png"), 432, 514, cv_day.to_rgba_bytes(), rgb_only=True)

    cv_night = make_starlight_canvas(night=True, aura_y=306.0, aura_r=184.0)
    write_png_rgba(os.path.join(OUT_IMG, "bg_star_night.png"), 432, 514, cv_night.to_rgba_bytes(), rgb_only=True)

    # Zero-box upper-center aura backdrop for proposal / speaking state
    cv_prop = make_starlight_canvas(night=False, aura_y=180.0, aura_r=176.0)
    write_png_rgba(os.path.join(OUT_IMG, "bg_star_prop.png"), 432, 514, cv_prop.to_rgba_bytes(), rgb_only=True)


def bake_scrims():
    """Smooth 1:1 native-size transparent->dark overlays (zero object-fit crop seam on Vela 5.0)."""
    W = 432
    # Main bottom scrim (exact 432x260 rendered 1:1 at top=254) -> starts at pure alpha=0 below face
    H = 260
    buf = bytearray(W * H * 4)
    for y in range(H):
        t = y / float(H - 1)
        if t < 0.34:
            a = (smoothstep(0.0, 0.34, t) ** 1.35) * 0.62
        elif t < 0.68:
            a = lerp(0.62, 0.93, smoothstep(0.34, 0.68, t))
        else:
            a = lerp(0.93, 0.98, smoothstep(0.68, 1.0, t))
        ab = int(clamp(a * 255.0, 0, 255))
        row = y * W * 4
        for x in range(W):
            o = row + x * 4
            buf[o] = 5
            buf[o + 1] = 5
            buf[o + 2] = 13
            buf[o + 3] = ab
    write_png_rgba(os.path.join(OUT_IMG, "scrim_bottom.png"), W, H, buf, rgb_only=False)

    # Lighter bottom scrim behind idle dynamic slots (exact 432x150 rendered 1:1 at top=364)
    H2 = 150
    buf2 = bytearray(W * H2 * 4)
    for y in range(H2):
        t = y / float(H2 - 1)
        a = (smoothstep(0.0, 1.0, t) ** 1.3) * 0.88
        ab = int(clamp(a * 255.0, 0, 255))
        row = y * W * 4
        for x in range(W):
            o = row + x * 4
            buf2[o] = 5
            buf2[o + 1] = 5
            buf2[o + 2] = 13
            buf2[o + 3] = ab
    write_png_rgba(os.path.join(OUT_IMG, "scrim_slots.png"), W, H2, buf2, rgb_only=False)


def bake_ui_accents():
    # Sleek warm violet gradient reply pill (202x54, R=27)
    W, H, R = 202, 54, 27
    cv = Canvas(W, H, (0, 0, 0, 0))
    for py in range(H):
        for px in range(W):
            d = sdf_rrect(px + 0.5, py + 0.5, 1, 1, W - 2, H - 2, R - 1)
            if d >= 1.0:
                continue
            cov = clamp(0.5 - d)
            t = clamp((px / W) * 0.65 + (py / H) * 0.35)
            r = lerp(142.0, 98.0, t)
            g = lerp(110.0, 72.0, t)
            b = lerp(255.0, 232.0, t)
            if py < 16:
                sh = ((1.0 - py / 16.0) ** 2) * 0.14
                r = lerp(r, 255.0, sh)
                g = lerp(g, 255.0, sh)
                b = lerp(b, 255.0, sh)
            cv.blend_px(px, py, r, g, b, cov)
            if -1.4 < d < 0.4:
                bcov = cov * clamp(d + 1.4)
                cv.blend_px(px, py, 230.0, 218.0, 255.0, 0.45 * bcov)
    write_png_rgba(os.path.join(OUT_IMG, "btn_approve_grad.png"), W, H, cv.to_rgba_bytes(), rgb_only=False)


def bake_sprites():
    for name in ("watchface", "happy", "sleepy", "care", "poke_shy", "poke_pout"):
        sw, sh, sbuf = read_png_rgba(os.path.join(SRC_ASSETS, f"{name}.png"))
        bot_y = sh - 1
        while bot_y > 0:
            if any(sbuf[(bot_y * sw + x) * 4 + 3] > 20 for x in range(sw)):
                break
            bot_y -= 1
        sz = 256
        scaled = resize_area_rgba(sw, sh, sbuf, sz, sz)
        scaled = enhance_anime_contrast(sz, sz, scaled, contrast=1.12, sat=1.10, lift_dark=0.04)
        scaled = unsharp_mask_rgba(sz, sz, scaled, amount=0.58)
        shift_y = max(0, sz - int(round((bot_y + 1) * float(sz) / sh)) - 2)
        aligned = bytearray(sz * sz * 4)
        for y in range(sz):
            sy = y - shift_y
            if 0 <= sy < sz:
                aligned[y * sz * 4:(y + 1) * sz * 4] = scaled[sy * sz * 4:(sy + 1) * sz * 4]
        lit = add_starlight_rim_glow(sz, sz, aligned, glow_r=5.0, glow_alpha=0.28, rim_r=1.2)
        write_png_rgba(os.path.join(OUT_IMG, f"hero_{name}.png"), sz, sz, lit)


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
        "hero_hungry.png",
        "hero_stretch.png",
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
    bake_scrims()
    bake_ui_accents()
    bake_sprites()
    tot = sum(os.path.getsize(os.path.join(OUT_IMG, fn)) for fn in os.listdir(OUT_IMG))
    print(f"Baked v0.7.0 Giant-Character Zero-Box Starlight assets! Total: {tot / 1024:.1f} KB")
