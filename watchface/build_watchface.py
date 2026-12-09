#!/usr/bin/env python3
"""一键编译 REDMI Watch 6 正式 Layer 1 星夜瓷白优香风 Lua 门面表盘（含纯黑淡紫白线稿 AOD）。"""

from __future__ import annotations

import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zlib

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
APP_IMG = REPO / "watch-app/src/common/img"
WF_ASSETS_V2 = ROOT / "assets_v2"
COMPILER_DIR = REPO / "watchface-probe/.compiler"
AOD_DIGITS = ROOT / "aod-digits"
DIST_BIN = ROOT / "dist/akashic-chiu-rw6.bin"
WS_BIN = Path("/home/namei/.akashic/workspace/prototypes/wrist-design/akashic-chiu-rw6.bin")
AOD_PREVIEW = Path("/home/namei/.akashic/workspace/.shots/sg3_watchface_aod_preview.png")


def read_png_rgba(path: Path) -> tuple[int, int, bytearray]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    idat = bytearray()
    w = h = ct = 0
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct = struct.unpack(">IIBB", chunk[:10])
        elif typ == b"IDAT":
            idat.extend(chunk)
    raw = zlib.decompress(bytes(idat))
    bpp = {2: 3, 6: 4}[ct]
    stride = w * bpp
    out = bytearray(w * h * 4)
    prev = bytearray(stride)
    for y in range(h):
        ft = raw[y * (stride + 1)]
        row = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        if ft == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        prev = row
        dst = y * w * 4
        if bpp == 4:
            out[dst:dst + w * 4] = row
        else:
            for x in range(w):
                out[dst + x * 4] = row[x * 3]
                out[dst + x * 4 + 1] = row[x * 3 + 1]
                out[dst + x * 4 + 2] = row[x * 3 + 2]
                out[dst + x * 4 + 3] = 255
    return w, h, out


def write_png(path: Path, w: int, h: int, rgba: bytes | bytearray, *, rgb_only: bool = False) -> None:
    raw = bytearray()
    if rgb_only:
        for y in range(h):
            raw.append(0)
            base = y * w * 4
            for x in range(w):
                o = base + x * 4
                raw.extend((rgba[o], rgba[o + 1], rgba[o + 2]))
        ct = 2
    else:
        for y in range(h):
            raw.append(0)
            base = y * w * 4
            raw.extend(rgba[base:base + w * 4])
        ct = 6

    def ck(t: bytes, b: bytes) -> bytes:
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, ct, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ck(b"IHDR", ihdr) + ck(b"IDAT", zlib.compress(bytes(raw), 6)) + ck(b"IEND", b""))


def copy_even_png(src: Path, dst: Path) -> tuple[int, int]:
    w, h, rgba = read_png_rgba(src)
    nw = w + (w % 2)
    nh = h + (h % 2)
    if nw == w and nh == h:
        shutil.copyfile(src, dst)
        return w, h
    padded = bytearray(nw * nh * 4)
    for y in range(h):
        padded[y * nw * 4:y * nw * 4 + w * 4] = rgba[y * w * 4:(y + 1) * w * 4]
    write_png(dst, nw, nh, padded, rgb_only=False)
    return nw, nh


def make_aod_lineart(hero_path: Path, out_path: Path) -> tuple[int, int, bytearray]:
    """从角色 PNG 提取优雅淡紫白线稿（纯黑背景低亮率，省电防烧屏）。"""
    w, h, rgba = read_png_rgba(hero_path)
    # 缩放到 220x220（严格偶数）放在 AOD 上半屏
    tw, th = 220, 220
    gray = [[0.0] * tw for _ in range(th)]
    alpha = [[0.0] * tw for _ in range(th)]
    for y in range(th):
        sy = min(h - 1, int(y * h / th))
        for x in range(tw):
            sx = min(w - 1, int(x * w / tw))
            o = (sy * w + sx) * 4
            a = rgba[o + 3] / 255.0
            alpha[y][x] = a
            gray[y][x] = (0.299 * rgba[o] + 0.587 * rgba[o + 1] + 0.114 * rgba[o + 2]) * a

    out = bytearray(tw * th * 4)
    lit = 0
    for y in range(1, th - 1):
        for x in range(1, tw - 1):
            gx_l = -gray[y - 1][x - 1] + gray[y - 1][x + 1] - 2 * gray[y][x - 1] + 2 * gray[y][x + 1] - gray[y + 1][x - 1] + gray[y + 1][x + 1]
            gy_l = -gray[y - 1][x - 1] - 2 * gray[y - 1][x] - gray[y - 1][x + 1] + gray[y + 1][x - 1] + 2 * gray[y + 1][x] + gray[y + 1][x + 1]
            gx_a = (-alpha[y - 1][x - 1] + alpha[y - 1][x + 1] - 2 * alpha[y][x - 1] + 2 * alpha[y][x + 1] - alpha[y + 1][x - 1] + alpha[y + 1][x + 1]) * 255.0
            gy_a = (-alpha[y - 1][x - 1] - 2 * alpha[y - 1][x] - alpha[y - 1][x + 1] + alpha[y + 1][x - 1] + 2 * alpha[y + 1][x] + alpha[y + 1][x + 1]) * 255.0
            mag = max(math.hypot(gx_l, gy_l) * 0.55, math.hypot(gx_a, gy_a) * 0.95)
            # 仅保留清晰线稿边缘，控制 AMOLED 像素点亮率
            if mag > 116.0:
                strength = min(1.0, (mag - 116.0) / 135.0)
                o = (y * tw + x) * 4
                # 优雅淡紫白 (#D8CCFF) 柔和亮度
                out[o] = int(214 * strength)
                out[o + 1] = int(202 * strength)
                out[o + 2] = int(252 * strength)
                out[o + 3] = int(255 * strength)
                if strength > 0.25:
                    lit += 1
    write_png(out_path, tw, th, out, rgb_only=False)
    print(f"AOD lineart built: {tw}x{th}, lit_ratio={lit / (tw * th) * 100:.1f}%")
    return tw, th, out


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


def build() -> None:
    assert (COMPILER_DIR / "Compiler.exe").is_file(), "EasyFace compiler missing!"
    win_tmp = Path("/mnt/c/Users/namei/AppData/Local/Temp/akashic_wf_official")
    if win_tmp.exists():
        shutil.rmtree(win_tmp)

    proj_dir = win_tmp / "proj"
    app_dir = proj_dir / "app/_lua/chiu"
    aod_dir = proj_dir / "AOD"
    aod_img_dir = aod_dir / "images"
    out_dir = win_tmp / "out"
    comp_dir = win_tmp / "compiler"
    for d in (app_dir, proj_dir / "images", proj_dir / "output", aod_img_dir, aod_dir / "output", out_dir):
        d.mkdir(parents=True, exist_ok=True)
    shutil.copytree(COMPILER_DIR, comp_dir)

    # 1. 拷贝全部偶数尺寸主屏资源（v2 极简大图派专属底图/大立绘 + 徽章小头像）到 app/_lua/chiu/
    v2_imgs = [
        "wf_bg_v2.png", "wf_time_frost_v2.png",
        "wf_ic_heart.png", "wf_ic_step.png",
        "wf_hero_watchface.png", "wf_hero_happy.png", "wf_hero_stretch.png", "wf_hero_hungry.png",
        "wf_hero_care.png", "wf_hero_poke_shy.png", "wf_hero_poke_pout.png",
    ]
    shared_imgs = [
        "badge_ring.png",
        "mini_happy.png", "mini_stretch.png", "mini_hungry.png",
        "mini_care.png", "mini_poke_shy.png", "mini_poke_pout.png",
    ]
    for fn in v2_imgs:
        w, h = copy_even_png(WF_ASSETS_V2 / fn, app_dir / fn)
        assert w % 2 == 0 and h % 2 == 0, f"Odd dimension for {fn}: {w}x{h}"
    for fn in shared_imgs:
        w, h = copy_even_png(APP_IMG / fn, app_dir / fn)
        assert w % 2 == 0 and h % 2 == 0, f"Odd dimension for {fn}: {w}x{h}"

    shutil.copyfile(ROOT / "src/chiu_face.lua", app_dir / "chiu_face.lua")

    # 2. 合成主屏 432x514 预览图（极简星夜大图底 + 296x296 主立绘 + 洁白时间底块 + 徽章 + 心率步数大图标）
    bw, bh, prev = read_png_rgba(app_dir / "wf_bg_v2.png")
    for fn, ox, oy in (
        ("wf_hero_watchface.png", 132, 70),
        ("wf_time_frost_v2.png", 10, 300),
        ("badge_ring.png", 312, 2),
        ("mini_happy.png", 327, 17),
        ("wf_ic_heart.png", 254, 405),
        ("wf_ic_step.png", 254, 456),
    ):
        sw, sh, srgba = read_png_rgba(app_dir / fn)
        alpha_blit(prev, bw, bh, srgba, sw, sh, ox, oy)
    write_png(proj_dir / "preview.png", bw, bh, prev, rgb_only=True)
    shutil.copyfile(proj_dir / "preview.png", proj_dir / "images/preview.png")

    # 3. 构建主屏 chiu.fprj（REDMI Watch 6 DeviceType=565）
    main_proj = ET.Element("FaceProject", DeviceType="565")
    main_scr = ET.SubElement(main_proj, "Screen", Title="啾啾星夜门面", Bitmap="preview.png")
    ET.SubElement(
        main_scr, "Widget",
        Shape="34", Name="app__lua%2Fchiu%2Fchiu_face.lua",
        X="0", Y="0", Width="432", Height="514", Alpha="0", Visible_Src="0",
    )
    main_fprj = proj_dir / "chiu.fprj"
    ET.ElementTree(main_proj).write(main_fprj, encoding="utf-16", xml_declaration=True)

    # 4. 构建原生低功耗纯黑淡紫白线稿 AOD（AOD/chiu.fprj，无 Lua，超省电防烧屏）
    for p in AOD_DIGITS.glob("*.png"):
        if p.name in ("ap.png", "num%.png"):
            continue
        copy_even_png(p, aod_img_dir / p.name)
    aw, ah, aod_hero_rgba = make_aod_lineart(APP_IMG / "hero_watchface.png", aod_img_dir / "aod_hero.png")

    aod_proj = ET.Element("FaceProject", DeviceType="565")
    aod_scr = ET.SubElement(aod_proj, "Screen", Title="啾啾 AOD", Bitmap="preview.png")

    # 4a. 顶部淡紫白角色线稿 (居中 x=106, y=38)
    ET.SubElement(
        aod_scr, "Widget",
        Shape="30", Name="aodHero", X="106", Y="38",
        Width=str(aw), Height=str(ah), Alpha="255", Visible_Src="0",
        Bitmap="aod_hero.png",
    )

    # 4b. 中下部极简白线时间 HH:MM (y=282)
    digits = "|".join([*(f"{i}.png" for i in range(10)), "0.png"])
    small = "|".join([*(f"num{i}.png" for i in range(10)), "num0.png"])

    def add_aod_widget(name: str, x: int, y: int, img_name: str, src_id: int | None = None):
        iw, ih, _ = read_png_rgba(aod_img_dir / img_name)
        attrs = dict(
            Shape="30" if src_id is None else "32",
            Name=name, X=str(x), Y=str(y),
            Width=str(iw), Height=str(ih),
            Alpha="255", Visible_Src="0",
        )
        if src_id is None:
            attrs["Bitmap"] = img_name
        else:
            attrs.update(
                Digits="1", Alignment="1", Spacing="0", Blanking="0",
                Value_Src=str(src_id),
                BitmapList=digits if name.startswith("time") else small,
            )
        ET.SubElement(aod_scr, "Widget", **attrs)

    add_aod_widget("timeHourHigh", 34, 282, "0.png", 1000911)
    add_aod_widget("timeHourLow", 102, 282, "0.png", 911)
    add_aod_widget("timeColon", 192, 304, "num_mao.png", None)
    add_aod_widget("timeMinHigh", 240, 282, "0.png", 1211)
    add_aod_widget("timeMinLow", 308, 282, "0.png", 1111)

    # 4c. 底部简洁日期 MM-DD + 星期 (y=406)
    add_aod_widget("dateMonHigh", 78, 406, "num0.png", 1212)
    add_aod_widget("dateMonLow", 110, 406, "num0.png", 1112)
    add_aod_widget("dateDash", 142, 406, "num_gang.png", None)
    add_aod_widget("dateDayHigh", 174, 406, "num0.png", 1001912)
    add_aod_widget("dateDayLow", 206, 406, "num0.png", 1912)
    ww, wh, _ = read_png_rgba(aod_img_dir / "tue.png")
    ET.SubElement(
        aod_scr, "Widget",
        Shape="31", Name="dateWeek", X="248", Y="406",
        Width=str(ww), Height=str(wh), Alpha="255", Visible_Src="0",
        Index_Src="2012", DefaultIndex="2",
        BitmapList="|".join(f"({i}):{d}.png" for i, d in enumerate(["sun", "mon", "tue", "wed", "thu", "fri", "sat"])),
    )

    aod_fprj = aod_dir / "chiu.fprj"
    ET.ElementTree(aod_proj).write(aod_fprj, encoding="utf-16", xml_declaration=True)

    # 合成 AOD 预览图 (纯黑底)
    aod_prev = bytearray(432 * 514 * 4)
    for i in range(0, len(aod_prev), 4):
        aod_prev[i + 3] = 255
    alpha_blit(aod_prev, 432, 514, aod_hero_rgba, aw, ah, 106, 38)
    for fn, ox, oy in (
        ("1.png", 34, 282), ("6.png", 102, 282), ("num_mao.png", 192, 304), ("1.png", 240, 282), ("8.png", 308, 282),
        ("num1.png", 78, 406), ("num2.png", 110, 406), ("num_gang.png", 142, 406), ("num0.png", 174, 406), ("num8.png", 206, 406),
        ("tue.png", 248, 406),
    ):
        sw, sh, srgba = read_png_rgba(aod_img_dir / fn)
        alpha_blit(aod_prev, 432, 514, srgba, sw, sh, ox, oy)
    write_png(aod_dir / "preview.png", 432, 514, aod_prev, rgb_only=True)
    shutil.copyfile(aod_dir / "preview.png", aod_img_dir / "preview.png")
    AOD_PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    write_png(AOD_PREVIEW, 432, 514, aod_prev, rgb_only=True)

    # 5. 调用 EasyFace 4.23 编译带 AOD 的正式 .bin
    res = subprocess.run(
        [
            str(comp_dir / "Compiler.exe"), "-b",
            r"C:\Users\namei\AppData\Local\Temp\akashic_wf_official\proj\chiu.fprj",
            r"C:\Users\namei\AppData\Local\Temp\akashic_wf_official\out",
            "akashic-chiu-rw6.bin", "252680002",
        ],
        capture_output=True, text=True,
    )
    print("COMPILER_RC:", res.returncode)
    print(res.stdout)
    if res.stderr:
        print("STDERR:", res.stderr)

    built = out_dir / "akashic-chiu-rw6.bin"
    assert built.is_file(), "Compiled official watchface .bin not found!"

    data = bytearray(built.read_bytes())
    assert len(data) >= 168 and data[:4] == b"\x5a\xa5\x34\x12"
    face_id = "979825268002"
    data[40:58] = face_id.encode("ascii").ljust(18, b"\0")
    struct.pack_into("<I", data, 4, 1)

    DIST_BIN.parent.mkdir(parents=True, exist_ok=True)
    DIST_BIN.write_bytes(data)
    WS_BIN.parent.mkdir(parents=True, exist_ok=True)
    WS_BIN.write_bytes(data)
    print(f"OFFICIAL_WF_OK: {DIST_BIN} size={len(data)} ({len(data)/1024:.1f} KB) face_id={face_id}")
    shutil.rmtree(win_tmp)


if __name__ == "__main__":
    build()
