#!/usr/bin/env python3
"""Decode Bosconian character and sprite graphics into numbered sheets.

Reads the user's own MAME bosco1.zip, checks the two graphics members by CRC32,
decodes every tile exactly as MAME 0.289's namco/galaga.cpp layouts do, and writes
atlas.json plus two numbered PNG contact sheets.
"""
import argparse
import json
import os
import struct
import sys
import zipfile
import zlib

CHARS_MEMBER = "bos1_14.5d"
CHARS_CRC = "a956d3c5"
SPRITES_MEMBER = "bos1_13.5e"
SPRITES_CRC = "e869219c"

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

GREY = ((0, 0, 0), (85, 85, 85), (170, 170, 170), (255, 255, 255))
GAP = (128, 0, 128)
SCALE = 4
GAP_PX = 2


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


def render_sheet(tiles, tile_w, cols):
    """Compose tiles in code order on a purple-gapped grid."""
    cell = tile_w * SCALE
    rows_n = (len(tiles) + cols - 1) // cols
    width = cols * cell + (cols + 1) * GAP_PX
    height = rows_n * cell + (rows_n + 1) * GAP_PX
    rows = [bytearray(GAP * width) for _ in range(height)]
    for code, tile in enumerate(tiles):
        ox = GAP_PX + (code % cols) * (cell + GAP_PX)
        oy = GAP_PX + (code // cols) * (cell + GAP_PX)
        for yy in range(len(tile)):
            for xx in range(len(tile[yy])):
                rgb = GREY[tile[yy][xx]]
                for dy in range(SCALE):
                    start = 3 * (ox + xx * SCALE)
                    end = start + 3 * SCALE
                    rows[oy + yy * SCALE + dy][start:end] = bytes(rgb) * SCALE
    return width, height, rows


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
        description="Decode Bosconian character and sprite graphics into sheets.")
    parser.add_argument("--zip", default="roms/bosco1.zip",
                        help="MAME bosco1.zip (default: roms/bosco1.zip)")
    parser.add_argument("--out", default="prototype/out/atlas",
                        help="output directory (default: prototype/out/atlas)")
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
    if chars_data is None or sprites_data is None:
        return 2

    chars = [decode(chars_data, CHAR, code) for code in range(256)]
    sprites = [decode(sprites_data, SPRITE, code) for code in range(64)]

    os.makedirs(args.out, exist_ok=True)

    atlas = {
        "chars": [[v for row in tile for v in row] for tile in chars],
        "sprites": [[v for row in tile for v in row] for tile in sprites],
        "source": {
            "zip": args.zip,
            "chars_member": CHARS_MEMBER,
            "chars_crc": CHARS_CRC,
            "sprites_member": SPRITES_MEMBER,
            "sprites_crc": SPRITES_CRC,
        },
    }
    with open(os.path.join(args.out, "atlas.json"), "w", encoding="utf-8") as handle:
        json.dump(atlas, handle, sort_keys=True)

    for name, tiles, tile_w, cols in (
            ("chars.png", chars, CHAR["w"], 16),
            ("sprites.png", sprites, SPRITE["w"], 8)):
        width, height, rows = render_sheet(tiles, tile_w, cols)
        write_png(os.path.join(args.out, name), width, height, rows)

    print("atlas: %d chars, %d sprites -> %s" % (len(chars), len(sprites), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
