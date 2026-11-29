#!/usr/bin/env python3
"""Rebuild Bosconian frames from a vexdump dump plus the user's own ROMs.

For every frame in DUMPDIR/index.json this reads the frame's vram bytes, decodes
the character and sprite ROMs with MAME 0.289's namco/galaga.cpp layouts, applies
the lookup PROM, and paints the 288 x 224 screen as pen numbers.  Each rebuild is
compared with MAME's snapshot of the same frame; the pens, a three-panel diff PNG
and report.json are written under DUMPDIR/recon/.
"""
import argparse
import json
import os
import struct
import sys
import zipfile
import zlib
from collections import Counter, defaultdict

CHARS_MEMBER = "bos1_14.5d"
CHARS_CRC = "a956d3c5"
SPRITES_MEMBER = "bos1_13.5e"
SPRITES_CRC = "e869219c"
LUT_MEMBER = "bos1-5.4m"
LUT_CRC = "4e15d59c"

# MAME layout descriptions: planes are bit offsets (first listed is the high bit);
# x/y are pixel bit offsets from the tile start; inc is the bit size of one tile.
CHAR = {
    "w": 8,
    "h": 8,
    "planes": (0, 4),
    "x": tuple(range(64, 68)) + tuple(range(0, 4)),
    "y": tuple(range(0, 64, 8)),
    "inc": 128,
}
SPRITE = {
    "w": 16,
    "h": 16,
    "planes": (0, 4),
    "x": (tuple(range(64, 68)) + tuple(range(128, 132))
          + tuple(range(192, 196)) + tuple(range(0, 4))),
    "y": tuple(range(0, 64, 8)) + tuple(range(256, 320, 8)),
    "inc": 512,
}

W, H = 288, 224
PLAY_W = 224
BLACK = (0, 0, 0)
RED = (255, 0, 0)


def _bit(data, offset):
    return (data[offset >> 3] >> (7 - (offset & 7))) & 1


def decode(data, layout, code):
    """Return one tile as a list of rows of raw 2-bit pixel values."""
    rows = []
    base = code * layout["inc"]
    for yy in range(layout["h"]):
        row = []
        for xx in range(layout["w"]):
            value = 0
            for plane in layout["planes"]:
                value = (value << 1) | _bit(
                    data, base + plane + layout["x"][xx] + layout["y"][yy])
            row.append(value)
        rows.append(row)
    return rows


def tile_pen(chars, lut, code, attr, px, py):
    """Pen for one character pixel, or -1 when the tile pixel is transparent."""
    if ((attr >> 6) & 1) ^ 1:
        px = 7 - px
    if (attr >> 7) & 1:
        py = 7 - py
    value = chars[code][py][px]
    pen = (lut[(attr & 0x3F) * 4 + value] & 0x0F) | 0x10
    return -1 if pen == 0x1F else pen


def rebuild(frame, chars, sprites, lut):
    """Paint one frame's pens from its vram bytes and decoded graphics."""
    v = bytes.fromhex(frame["vram"])
    regs = frame["regs"]
    scrollx = regs.get("scrollx", 0)
    scrolly = regs.get("scrolly", 0)
    pix = [[-1] * W for _ in range(H)]

    # 1. Sprites, in dump order, later ones over earlier ones.
    for spr in frame.get("sprites", []):
        code = spr["code"]
        color = spr["color"]
        x0 = spr["x"]
        y0 = spr["y"] - 16
        flipx = spr.get("flipx", 0)
        flipy = spr.get("flipy", 0)
        for dy in range(16):
            y = y0 + dy
            if not (0 <= y < H):
                continue
            py = 15 - dy if flipy else dy
            for dx in range(16):
                x = x0 + dx
                if not (0 <= x < PLAY_W):
                    continue
                px = 15 - dx if flipx else dx
                value = sprites[code][py][px]
                pen = lut[color * 4 + value] & 0x0F
                if pen != 0x0F:
                    pix[y][x] = pen

    # 2. Playfield over the sprites, x 0-223.
    for y in range(H):
        screen_line = y + 16
        for x in range(PLAY_W):
            tx = (x + scrollx) & 255
            ty = (screen_line + scrolly) & 255
            index = (ty // 8) * 32 + tx // 8
            pen = tile_pen(chars, lut, v[0x400 + index], v[0xC00 + index],
                           tx % 8, ty % 8)
            if pen != -1:
                pix[y][x] = pen

    # 3. Radar panel, x 224-287; transparent pixels leave nothing drawn.
    for y in range(H):
        screen_line = y + 16
        for x in range(224, W):
            tx = x % 64
            ty = screen_line
            index = (tx // 8) + (ty // 8) * 32
            pen = tile_pen(chars, lut, v[index], v[0x800 + index],
                           tx % 8, ty % 8)
            pix[y][x] = pen

    # 4. Shift the radar panel 3 px left.
    for y in range(H):
        for x in range(224, W):
            pix[y][x - 3] = pix[y][x]
        for x in range(W - 3, W):
            pix[y][x] = -1

    return pix


def _chunk(kind, body):
    return (struct.pack(">I", len(body)) + kind + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))


def write_png(path, width, height, rows):
    """Write 8-bit RGB, non-interlaced PNG with filter 0 on every row."""
    raw = b"".join(b"\x00" + bytes(row) for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw, 9))
            + _chunk(b"IEND", b""))
    with open(path, "wb") as handle:
        handle.write(data)


def read_png_rgb(path):
    """Read any 8-bit RGB PNG (all five filter types) as rows of RGB tuples."""
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG signature")
    pos, idat, width, height = 8, b"", None, None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            width, height = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    raw = zlib.decompress(idat)
    stride = width * 3
    prev = bytearray(stride)
    rows = []
    for y in range(height):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - 3] if i >= 3 else 0
            b = prev[i]
            c = prev[i - 3] if i >= 3 else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                q = a + b - c
                pa, pb, pc = abs(q - a), abs(q - b), abs(q - c)
                pred = a if pa <= pb and pa <= pc else b if pb <= pc else c
                line[i] = (line[i] + pred) & 255
        rows.append([tuple(line[3 * x:3 * x + 3]) for x in range(width)])
        prev = line
    return width, height, rows


def compare(pens, snap):
    """Learn each pen's colour from the snapshot and score the rebuild."""
    counts = defaultdict(Counter)
    for y in range(H):
        for x in range(W):
            counts[pens[y][x]][snap[y][x]] += 1
    rgb = {pen: colours.most_common(1)[0][0] for pen, colours in counts.items()}

    lit = ok = unexplained = 0
    for y in range(H):
        for x in range(W):
            pen, seen = pens[y][x], snap[y][x]
            if pen == -1:
                unexplained += seen != BLACK
            else:
                lit += 1
                ok += seen == rgb[pen]
    return rgb, (ok / lit if lit else 0.0), lit, unexplained


def diff_rows(snap, pens, rgb):
    """Three panels: snapshot, painted rebuild, mismatches in red on black."""
    rows = []
    for y in range(H):
        row = bytearray()
        for x in range(W):
            row.extend(snap[y][x])
        for x in range(W):
            pen = pens[y][x]
            row.extend(BLACK if pen == -1 else rgb[pen])
        for x in range(W):
            pen = pens[y][x]
            row.extend(RED if pen != -1 and snap[y][x] != rgb[pen] else BLACK)
        rows.append(row)
    return rows


def load_member(archive, name, expected):
    """Return member bytes, or None after reporting a romset error."""
    try:
        data = archive.read(name)
    except KeyError:
        print("romset error: member %s is missing; use your own MAME bosco1.zip" % name,
              file=sys.stderr)
        return None
    crc = "%08x" % (zlib.crc32(data) & 0xFFFFFFFF)
    if crc != expected:
        print("romset error: %s has CRC %s, expected %s; use your own MAME bosco1.zip"
              % (name, crc, expected), file=sys.stderr)
        return None
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Rebuild Bosconian frames from a vexdump dump and the ROMs.")
    parser.add_argument("dumpdir", help="vexdump output folder (index.json, f<frame>.json, snap/)")
    parser.add_argument("--zip", default="roms/bosco1.zip",
                        help="MAME bosco1.zip (default: roms/bosco1.zip)")
    args = parser.parse_args(argv)

    try:
        archive = zipfile.ZipFile(args.zip)
    except (OSError, zipfile.BadZipFile) as exc:
        print("romset error: cannot read %s (%s); use your own MAME bosco1.zip"
              % (args.zip, exc), file=sys.stderr)
        return 2

    with archive:
        chars_data = load_member(archive, CHARS_MEMBER, CHARS_CRC)
        sprites_data = load_member(archive, SPRITES_MEMBER, SPRITES_CRC)
        lut_data = load_member(archive, LUT_MEMBER, LUT_CRC)
    if chars_data is None or sprites_data is None or lut_data is None:
        return 2

    chars = [decode(chars_data, CHAR, code) for code in range(256)]
    sprites = [decode(sprites_data, SPRITE, code) for code in range(64)]
    lut = lut_data

    try:
        index = json.load(open(os.path.join(args.dumpdir, "index.json")))
    except (OSError, ValueError) as exc:
        print("dump error: cannot read %s/index.json (%s)" % (args.dumpdir, exc),
              file=sys.stderr)
        return 1

    outdir = os.path.join(args.dumpdir, "recon")
    os.makedirs(outdir, exist_ok=True)

    report = []
    for entry in index.get("frames", []):
        frame_number = entry["frame"]
        with open(os.path.join(args.dumpdir, entry["json"]), encoding="utf-8") as handle:
            frame = json.load(handle)
        pens = rebuild(frame, chars, sprites, lut)

        _, _, snap = read_png_rgb(os.path.join(args.dumpdir, entry["png"]))
        rgb, match, lit, unexplained = compare(pens, snap)

        with open(os.path.join(outdir, "f%d.json" % frame_number), "w",
                  encoding="utf-8") as handle:
            json.dump({"frame": frame_number, "pens": pens}, handle, separators=(",", ":"))
        write_png(os.path.join(outdir, "f%d-diff.png" % frame_number),
                  W * 3, H, diff_rows(snap, pens, rgb))
        report.append({"frame": frame_number, "match": match,
                       "lit": lit, "unexplained": unexplained})
        print("frame %d: match %.2f %%, lit %d, unexplained %d"
              % (frame_number, match * 100.0, lit, unexplained))

    with open(os.path.join(outdir, "report.json"), "w", encoding="utf-8") as handle:
        json.dump({"frames": report}, handle, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
