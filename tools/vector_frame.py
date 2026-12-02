#!/usr/bin/env python3
"""vector_frame.py -- P0-6: turn vexdump frames into the Vexonian vector scene and count strokes.

    python3 tools/vector_frame.py DUMPDIR [--sheet N] [--every K]

For every dumped frame it builds the vector picture from the arcade's video state using the designs in
prototype/art/designs.json and the tile/sprite codes in docs/catalogue.md, then writes
    DUMPDIR/vector/strokes.csv        frame, playfield strokes, HUD strokes (estimate), objects
    DUMPDIR/vector/summary.json       max / p99 / p95 / mean, and the worst frames
    DUMPDIR/vector/compare.html       N frames: MAME snapshot (your ROM, local only) | the vector render
Coordinates are arcade screen pixels (288 x 224, playfield x 0-223); the Vectrex layout is applied later.
"""
import argparse, base64, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import art_sheet as A  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPRITE_FAMILY = {}
for name, codes in (("Player fighter", range(0, 6)), ("E-type", range(8, 15)), ("I-type", range(16, 23)),
                    ("P-type", range(24, 31)), ("Spy ship", range(32, 39)), ("Small explosion", range(40, 43))):
    for c in codes:
        SPRITE_FAMILY[c] = name
# Art-less until 2026-11-26 (census, Task 20): the big explosion's three stages (drawn from the top-left sprite of
# its 2 x 2 block: 52 / 56 / 60; the other twelve codes draw nothing), the score pop-ups and GAME OVER's four sprites.
for name, code in (("Big explosion 1", 52), ("Big explosion 2", 56), ("Big explosion 3", 60),
                   ("Score 200", 44), ("Score 400", 45), ("Score 800", 46), ("Score 500", 47), ("Score 1000", 48),
                   ("Score 1500", 49), ("Game over GA", 6), ("Game over ME", 7), ("Game over OV", 15),
                   ("Game over ER", 23)):
    SPRITE_FAMILY[code] = name
MINE = 176
# Tile-layer explosions, by the top-left code of their block: (design, stage scale, half the block's size in px).
# A pod or asteroid: 2 x 2 tiles, codes 112-115 / 116-119 / 120-123. A cosmo-mine: 4 x 4 tiles, 128-143 / 144-159 /
# 160-175 (console capture 2026-11-26), centred on the mine.
TILE_BURSTS = {112: ("Tile explosion", 0.95, 8), 116: ("Tile explosion", 1.05, 8), 120: ("Tile explosion", 1.1, 8),
               128: ("Mine blast 1", 1.0, 16), 144: ("Mine blast 2", 1.0, 16), 160: ("Mine blast 3", 1.0, 16)}
# A base blowing up: an 8 x 8 tile block, one 4 x 4 quarter mirrored four ways (flip bits), in three stages whose
# quarter codes start at 64, 80, 96 (about 24 frames in all; the base "explodes twice"). The quarter's first code is
# each corner tile, with base + 1 next to it along the row and base + 4 along the column.
STATION_BURSTS = {64: "Station explosion 1", 80: "Station explosion 2", 96: "Station explosion 3"}
ASTEROIDS = (180, 184, 188)
FRAGMENTS = set(range(228, 239))
DOOR_TILES = {251: 0, 248: 1, 249: 2, 250: 3, 252: 2, 254: 3}   # 252/254 (+1 below): the launch phases
BLANK = 36
# Where each station tile code appears in the 8 x 9 vertical-facing block: code -> [(row, col), ...]. Measured
# (2026-11-26) over sessions 1 and 2 from every station whose core was visible: codes seen at least 20 times, offsets
# seen at least 5 times. The game writes only tile rows on or near the screen, so a station half off an edge often
# has no core tile in the tilemap; its other tiles vote for where its block is (find_stations).
STATION_TILE_OFFSETS = {
    192: [(0, 2), (0, 3), (0, 5), (0, 6), (3, 0), (3, 8), (4, 0), (6, 2), (6, 5), (7, 2), (7, 5)],
    196: [(3, 8), (4, 8), (6, 3), (6, 6), (7, 3), (7, 6)],
    208: [(1, 2), (5, 2), (5, 6), (6, 2), (6, 6)],
    209: [(1, 5), (3, 1), (3, 7), (4, 7), (5, 3), (5, 5), (6, 3), (6, 5)],
    210: [(1, 3), (3, 1), (4, 1)],
    211: [(1, 6)],
    212: [(2, 1), (2, 7)],
    213: [(2, 2), (2, 6), (4, 2), (4, 6), (5, 2), (5, 6)],
    214: [(2, 3), (2, 5)],
    215: [(3, 2), (3, 6), (4, 2), (4, 6)],
    216: [(3, 3), (4, 3)],
    217: [(3, 5), (4, 5)],
    218: [(4, 1), (4, 7), (5, 1), (5, 7)],
    219: [(4, 3), (4, 5), (5, 3), (5, 5)],
    228: [(0, 3), (0, 5), (6, 5), (7, 5)],
    229: [(1, 2), (1, 6), (5, 2), (5, 6), (6, 2), (6, 6)],
    230: [(1, 3)],
    231: [(1, 5)],
    232: [(2, 1), (4, 7), (5, 7)],
    233: [(2, 2), (4, 6), (5, 6)],
    234: [(3, 1), (4, 7)],
    235: [(3, 7), (4, 1)],
    236: [(2, 7), (4, 1), (5, 1)],
    237: [(5, 3), (5, 5), (6, 3), (6, 5)],
    238: [(6, 3), (7, 3)],
    248: [(3, 4), (4, 4)],
    249: [(3, 4), (4, 4)],
    250: [(3, 4), (4, 4)],
    251: [(3, 4), (4, 4)],
    252: [(3, 4)],
    253: [(4, 4)],
    254: [(3, 4)],
    255: [(4, 4)],
}
# vertical facing, 8 rows x 9 cols; core at rows 3-4, col 4. Pod top-left tiles, in the art's pod order
# (art pod k at angle 60k in horizontal facing; rotated -90 degrees for vertical).
VERT_PODS = [(3, 0), (0, 2), (0, 5), (3, 7), (6, 5), (6, 2)]
# Horizontal facing (the art's own orientation), 9 rows x 8 cols; core at row 4, cols 3-4. Measured (2026-11-26)
# from MAME's attract demo (prototype/out/attract1, 476 sightings over 1,293 frames, every one this layout; the
# console capture of 2026-11-26 the same with core 242): the intact block, row by row, 0 = blank.
H_INTACT_ROWS = [
    (0, 0, 0, 192, 192, 0, 0, 0),
    (0, 0, 198, 193, 194, 198, 0, 0),
    (192, 195, 199, 200, 200, 199, 195, 192),
    (192, 194, 201, 202, 202, 201, 193, 196),
    (0, 0, 0, 243, 243, 0, 0, 0),
    (192, 193, 203, 204, 204, 203, 193, 192),
    (192, 197, 205, 206, 206, 205, 195, 196),
    (0, 0, 207, 193, 193, 207, 0, 0),
    (0, 0, 0, 192, 196, 0, 0, 0),
]
H_INTACT = {(a, b): c for a, row in enumerate(H_INTACT_ROWS) for b, c in enumerate(row) if c}
# Horizontal door stages: the horizontal core's tiles are the vertical set 248-255 moved down by 8 (240-247: the same
# shrinking door bars, drawn turned for the other facing; 243 the rest tile as 251 is), never seen opening in a capture
# (the attract demo's horizontal stations never launch) but read from the character ROM; a console capture of
# 2026-11-26 caught a core at 242, the open stage. Both halves of the core carry the same code at rest.
H_DOOR_TILES = {code - 8: stage for code, stage in DOOR_TILES.items()}   # 243: 0, 240: 1, 241: 2, 242: 3, 244: 2, 246: 3
H_CORE_TILES = tuple(sorted(H_DOOR_TILES))
# Where each code appears in the block, for votes and for station_wrap: the intact block, the core's other code,
# and the shot bottom pod (attract demo frame 3707: rows 7-8 cols 3-4 become 222 221 / 0 1).
H_TILE_OFFSETS = {}
for (a, b), c in sorted(H_INTACT.items()):
    H_TILE_OFFSETS.setdefault(c, []).append((a, b))
for _c in H_CORE_TILES:
    if _c != 243:
        H_TILE_OFFSETS[_c] = [(4, 3), (4, 4)]
H_TILE_OFFSETS[222] = [(7, 3)]
H_TILE_OFFSETS[221] = [(7, 4)]
# Votes come only from codes a vertical station never uses (192 and 196 are both facings' outer walls; the core
# codes find stations on their own), so a vertical station can't raise a horizontal one.
H_VOTE_CODES = sorted(c for c in H_TILE_OFFSETS if c not in (192, 196, 242, 243))
# Pod top-left tiles in the art's pod order: VERT_PODS (r, c) turned back by +90 degrees is (c, 6 - r).
H_PODS = [(c, 6 - r) for r, c in VERT_PODS]
# Block size (rows, cols) and core top-left cell per facing.
BLOCK = {"vertical": (8, 9), "horizontal": (9, 8)}
CORE_CELL = {"vertical": (3, 4), "horizontal": (4, 3)}


def visible_tile(v, i):
    return v[0x400 + i] != BLANK and (v[0xC00 + i] & 0x3F) != 0


def tile_screen(r, c, regs):
    """top-left of tilemap cell (r, c) in screen pixels (snapshot rows), wrapped near the visible area"""
    x = (c * 8 - regs["scrollx"]) % 256
    y = (r * 8 - regs["scrolly"] - 16) % 256
    if x > 240:
        x -= 256
    if y > 240:
        y -= 256
    return x, y


def station_wrap(v, r0, c0, cx, cy, facing="vertical"):
    """(cx, cy, n): (cx, cy) moved by 0 or +-256 per axis so the most visible block tiles of the station at (r0, c0)
    are on the field, and n = how many are. Only a tile whose code belongs at its place in the block counts
    (STATION_TILE_OFFSETS, or H_TILE_OFFSETS for a horizontal station): an asteroid or mine inside the block's box
    at one edge must not outvote the station's own tiles just written at the other (console 2026-11-26: a station
    blinked at the opposite edge). (cx, cy) is the core's centre: vertical, the core's top-left is (cx - 4, cy - 8)
    at row 3, col 4; horizontal, (cx - 8, cy - 4) at row 4, col 3."""
    rows, cols = BLOCK[facing]
    ca, cb = CORE_CELL[facing]
    ox, oy = (4, 8) if facing == "vertical" else (8, 4)
    table = STATION_TILE_OFFSETS if facing == "vertical" else H_TILE_OFFSETS

    def count(dx, dy):
        n = 0
        for a in range(rows):
            for b in range(cols):
                k = ((r0 + a) % 32) * 32 + (c0 + b) % 32
                if visible_tile(v, k) and (a, b) in table.get(v[0x400 + k], ()):
                    x = cx + dx - ox + (b - cb) * 8
                    y = cy + dy - oy + (a - ca) * 8
                    n += -8 < x < 224 and -8 < y < 224   # partly on the field counts (see render.c)
        return n
    best = (count(0, 0), 0, 0)
    for dx in (-256, 0, 256):
        for dy in (-256, 0, 256):
            n = count(dx, dy)
            if n > best[0]:
                best = (n, dx, dy)
    return cx + best[1], cy + best[2], best[0]


def written(v, r, c):
    """a tilemap cell the game has drawn something in. A core tile seen alone is the half that is written: while a
    station comes in over an edge the game has drawn only the near rows, and both halves of the core carry the same
    code at rest. Taking it for the first half put the anchor one tile out for a few frames (console video
    2026-12-01: the station hopped 8 px at the edge and back). The cells diagonal to the core say which half it
    is: the block has visible tiles there on the rows just outside the core (the hub, which stays when a pod is shot)
    and an unwritten row has none: blanks, or stale codes 0-3 in a colour that does not show."""
    return visible_tile(v, (r % 32) * 32 + c % 32)


def on_field(x, y, margin=40):
    return -margin <= x <= 224 + margin and -margin <= y <= 224 + margin


def find_stations(v):
    """-> [(r0, c0, door_stage, from_core, facing)]: the vertical core stations (tilemap index order, deduplicated
    by anchor), then vertical stations found by the votes of any of their tiles (votes >= 4, accepted in vote order
    unless they overlap a core or an earlier voted station; door stage 0), then the same two steps for horizontal
    stations (core tiles H_CORE_TILES at row 4, cols 3-4, the left one used; votes from H_VOTE_CODES), each
    accepted only if its 9 x 8 block overlaps no station before it. Horizontal cores carry their door stage (H_DOOR_TILES); voted stations have door stage 0."""
    out = []
    done = set()
    for i in range(1024):
        c = v[0x400 + i]
        if c not in DOOR_TILES or not visible_tile(v, i):
            continue
        r, cc = divmod(i, 32)
        if v[0x400 + ((r - 1) % 32) * 32 + cc] in DOOR_TILES:   # lower half of the core: use the upper tile
            continue
        r0, c0 = (r - 3) % 32, (cc - 4) % 32
        # alone, with the block's tiles below it and none above: the lower half (see written())
        if v[0x400 + ((r + 1) % 32) * 32 + cc] not in DOOR_TILES and \
                (written(v, r + 1, cc - 1) or written(v, r + 1, cc + 1)) and \
                not written(v, r - 1, cc - 1) and not written(v, r - 1, cc + 1):
            r0 = (r - 4) % 32
        if (r0, c0) in done:
            continue
        done.add((r0, c0))
        out.append((r0, c0, DOOR_TILES[c], True, "vertical"))

    def overlap(p, q):
        """p, q = (r0, c0, ..., facing): do their blocks share a cell (on the 32 x 32 torus)?"""
        (hp, wp), (hq, wq) = BLOCK[p[-1]], BLOCK[q[-1]]
        return ((q[0] - p[0]) % 32 < hp or (p[0] - q[0]) % 32 < hq) and \
               ((q[1] - p[1]) % 32 < wp or (p[1] - q[1]) % 32 < wq)

    def voted(table, codes, facing):
        votes = {}
        for i in range(1024):
            c = v[0x400 + i]
            if c not in codes or not visible_tile(v, i):
                continue
            r, cc = divmod(i, 32)
            for a, b in table[c]:
                k = ((r - a) % 32, (cc - b) % 32)
                votes[k] = votes.get(k, 0) + 1
        cand = sorted((k for k, n in votes.items() if n >= 4), key=lambda k: (-votes[k], k[0], k[1]))
        for r0, c0 in cand:
            st = (r0, c0, 0, False, facing)
            if not any(overlap(st, x) for x in out):
                out.append(st)

    voted(STATION_TILE_OFFSETS, STATION_TILE_OFFSETS, "vertical")
    for i in range(1024):
        c = v[0x400 + i]
        if c not in H_CORE_TILES or not visible_tile(v, i):
            continue
        r, cc = divmod(i, 32)
        if v[0x400 + r * 32 + (cc - 1) % 32] in H_CORE_TILES:   # right half of the core: use the left tile
            continue
        r0, c0 = (r - 4) % 32, (cc - 3) % 32
        # alone, with the block's tiles to its right and none to its left: the right half
        if v[0x400 + r * 32 + (cc + 1) % 32] not in H_CORE_TILES and \
                (written(v, r - 1, cc + 1) or written(v, r + 1, cc + 1)) and \
                not written(v, r - 1, cc - 1) and not written(v, r + 1, cc - 1):
            c0 = (cc - 4) % 32
        st = (r0, c0, H_DOOR_TILES[c], True, "horizontal")
        if not any(overlap(st, x) for x in out):
            out.append(st)
    voted(H_TILE_OFFSETS, set(H_VOTE_CODES), "horizontal")
    return out


def scene(d, D):
    """-> list of (lines, brightness, kind) in screen pixels, clipped later to the playfield"""
    v = bytes.fromhex(d["vram"])
    regs = d["regs"]
    out = []
    # sprites
    for s in d["sprites"]:
        name = SPRITE_FAMILY.get(s["code"])
        if not name or not s["color"] or not (-16 < s["y"] - 16 < 224) or not (-16 < s["x"] < 224):
            continue
        o = D[name]
        colour = s["color"] & 63
        lead = D.get(name + " leader")
        if lead and colour in lead["source"]["colours"]:     # the formation leader's own design
            o = lead
        src = o["source"]
        angle = 0.0
        if "frame_of_code" in src:
            angle = src["frame_of_code"][src["codes"].index(s["code"])] * src["step"]
        sc = o.get("scale", 1.0)
        if name == "Small explosion":
            sc *= {40: 0.8, 41: 1.1, 42: 1.2}[s["code"]]
        cx, cy = s["x"] + 8, s["y"] - 16 + 8
        bright = D["Hit flash"]["brightness"] if colour in D["Hit flash"]["source"]["colours"] else o["brightness"]
        out.append((A.transform(o["lines"], angle, bool(s["flipx"]), bool(s["flipy"]), sc, cx, cy), bright, name))
    # 2x2 tile objects: mines and asteroids (top-left tile of the group)
    for i in range(1024):
        if not visible_tile(v, i):
            continue
        c = v[0x400 + i]
        if c in TILE_BURSTS:
            name, sc, h = TILE_BURSTS[c]
            r, cc = divmod(i, 32)
            x, y = tile_screen(r, cc, regs)
            if on_field(x + h, y + h, 8):
                o = D[name]
                out.append((A.transform(o["lines"], 0, scale=sc, dx=x + h, dy=y + h), o["brightness"], name))
            continue
        if c == MINE or c in ASTEROIDS:
            r, cc = divmod(i, 32)
            x, y = tile_screen(r, cc, regs)
            if on_field(x + 8, y + 8, 8):
                name = "Cosmo-mine" if c == MINE else "Asteroid"
                o = D[name]
                out.append((A.transform(o["lines"], 0, scale=o.get("scale", 1.0), dx=x + 8, dy=y + 8), o["brightness"], name))
    # the base explosion (STATION_BURSTS): anchored on its block's top-left cell from whichever corner tile is
    # written (blocks are written and erased half at a time), once per block
    seen = []
    for i in range(1024):
        b = v[0x400 + i]
        if b not in STATION_BURSTS or not visible_tile(v, i):
            continue
        r, c = divmod(i, 32)
        # which corner it is comes from its flip bits (0x40: left half, 0x80: bottom half), not from its neighbour:
        # a corner written a frame before the tile beside it put the block 7 columns left (console, 2026-11-26)
        a = v[0xC00 + i]
        c0 = c if a & 0x40 else (c - 7) % 32
        r0 = (r - 7) % 32 if a & 0x80 else r
        if (r0, c0) in seen:
            continue
        seen.append((r0, c0))
        # centred from the corner tile's own (wrapped) place, so the block stays with the tiles on screen; wrapping
        # the centre itself at 240 put an explosion leaving the top or left edge on the far edge (console 2026-11-27)
        tx, ty = tile_screen(r, c, regs)
        cx = tx + 32 if a & 0x40 else tx - 24
        cy = ty - 24 if a & 0x80 else ty + 32
        if on_field(cx, cy, 48):
            o = D[STATION_BURSTS[b]]
            out.append((A.transform(o["lines"], 0, dx=cx, dy=cy), o["brightness"], STATION_BURSTS[b]))
    # stations: core stations, then stations found by the votes of any of their tiles (vertical facing: the
    # core is rows 3-4 of col 4)
    st = D["Space station"]
    for r0, c0, door, from_core, facing in find_stations(v):
        pods = []
        for pr, pc in (VERT_PODS if facing == "vertical" else H_PODS):
            cells = [((pr + a, pc + b), ((r0 + pr + a) % 32) * 32 + (c0 + pc + b) % 32) for a in (0, 1) for b in (0, 1)]
            if facing == "vertical":
                codes = [v[0x400 + k] for _, k in cells if visible_tile(v, k)]
                pods.append(0 if (not codes or any(x in FRAGMENTS for x in codes)) else 1)
            else:
                # intact while every written pod tile is the intact block's (a shot pod's codes differ: the
                # explosion's 112-121, then e.g. 222 221 / 0 1; the other pods' wreck codes aren't measured)
                seen = [(ab, v[0x400 + k]) for ab, k in cells if visible_tile(v, k)]
                pods.append(1 if seen and all(H_INTACT.get(ab) == c for ab, c in seen) else 0)
        ca, cb = CORE_CELL[facing]
        x, y = tile_screen((r0 + ca) % 32, (c0 + cb) % 32, regs)
        cx, cy = (x + 4, y + 8) if facing == "vertical" else (x + 8, y + 4)
        # A station is 72 x 64 px; the tile wrap (at 240) is for 8-px tiles. Of the station's copies 256 px
        # apart, use the one that puts more of its written (visible) block tiles on the field: a core in the
        # hidden margin belongs to a station on the right edge if its left tiles are there, else to the left.
        cx, cy, shown = station_wrap(v, r0, c0, cx, cy, facing)
        # A station with none of its tiles on the field is not on the arcade's screen: its tiles are left over
        # in the hidden 32-px margin, or wholly past the edge, and drawing it put a station on the wrong edge
        # (console, 2026-11-26 and 2026-12-01).
        if shown == 0:
            continue
        if not on_field(cx, cy, 48):
            continue
        ls, wr, br = A.station_lines(st, tuple(pods), door, facing)
        mv = lambda L: [[(px + cx, py + cy) for px, py in p] for p in L]
        out.append((mv(ls), st["brightness"], "Space station"))
        if wr:
            out.append((mv(wr), st["station"]["wreck_brightness"], "station wreck"))
        if br:
            out.append((mv(br), 127, "station eye"))
    # bullets in the playfield
    for b in d["bullets"]:
        x, y = b["x"], b["y"] - 16
        if 0 <= x < 224 and 0 <= y < 224:
            out.append(([[(x + 2, y + 1), (x + 2, y + 3)]], 127, "bullet"))
    return out


def clip_segments(lines):
    """count strokes that touch the playfield (a stroke entirely outside is not drawn)"""
    n = 0
    for p in lines:
        for (x0, y0), (x1, y1) in zip(p, p[1:]):
            if max(x0, x1) < 0 or min(x0, x1) > 224 or max(y0, y1) < 0 or min(y0, y1) > 224:
                continue
            n += 1
    return n


def export_frame(fx, sx, frame, d, sc):
    """frames.txt: F frame / V vram(4096 bytes hex) / R scrollx scrolly / P code x y flipx flipy color (6) /
    B x y (12).  strokes.txt: F frame / S x0 y0 x1 y1 brightness, for every segment clip_segments() counts,
    in scene() order, coordinates in arcade screen pixels with 2 decimals."""
    fx.write(f"F {frame}\nV {d['vram']}\nR {d['regs']['scrollx']} {d['regs']['scrolly']}\n")
    for s in d["sprites"]:
        fx.write(f"P {s['code']} {s['x']} {s['y']} {s['flipx']} {s['flipy']} {s['color']}\n")
    for b in d["bullets"]:
        fx.write(f"B {b['x']} {b['y']}\n")
    sx.write(f"F {frame}\n")
    for lines, br, _ in sc:
        for p in lines:
            for (x0, y0), (x1, y1) in zip(p, p[1:]):
                if max(x0, x1) < 0 or min(x0, x1) > 224 or max(y0, y1) < 0 or min(y0, y1) > 224:
                    continue
                sx.write(f"S {x0:.2f} {y0:.2f} {x1:.2f} {y1:.2f} {br}\n")


def hud_strokes(d):
    """estimate for the portrait HUD strip: 7 score + 5 hi-score digits, "ROUND n" (7), condition word (6) at
    ~4 strokes a character, the radar box (4), one stroke per radar dot, three ship icons (10 strokes each)"""
    radar_dots = sum(1 for b in d["bullets"] if b["x"] >= 224 and 0 <= b["y"] - 16 < 224)
    return 4 * (7 + 5 + 7 + 6) + 4 + radar_dots + 30

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--designs", default=os.path.join(REPO, "prototype", "art", "designs.json"))
    ap.add_argument("--sheet", type=int, default=12, help="frames in compare.html (worst first, then spread)")
    ap.add_argument("--every", type=int, default=1, help="use every K-th dumped frame")
    ap.add_argument("--export", action="store_true",
                    help="also write vector/frames.txt (the renderer's input) and vector/strokes.txt (its expected "
                         "output) for the C renderer's check (P1-7)")
    a = ap.parse_args()
    D = {o["name"]: o for o in json.load(open(a.designs))["objects"]}
    idx = json.load(open(os.path.join(a.dump, "index.json")))["frames"][::a.every]
    out_dir = os.path.join(a.dump, "vector")
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    if a.export:
        fx = open(os.path.join(out_dir, "frames.txt"), "w")
        sx = open(os.path.join(out_dir, "strokes.txt"), "w")
    for f in idx:
        d = json.load(open(os.path.join(a.dump, f["json"])))
        sc = scene(d, D)
        play = sum(clip_segments(l) for l, _, _ in sc)
        if a.export:
            export_frame(fx, sx, f["frame"], d, sc)
        hud = hud_strokes(d)
        kinds = {}
        for _, _, k in sc:
            kinds[k] = kinds.get(k, 0) + 1
        rows.append((f["frame"], play, hud, kinds, f["png"]))
    with open(os.path.join(out_dir, "strokes.csv"), "w") as fh:
        fh.write("frame,playfield,hud,total,objects\n")
        for fr, p, h, k, _ in rows:
            fh.write(f"{fr},{p},{h},{p + h},\"{' '.join(f'{n}:{c}' for n, c in sorted(k.items()))}\"\n")
    tot = sorted(p + h for _, p, h, _, _ in rows)
    pl = sorted(p for _, p, _, _, _ in rows)
    q = lambda xs, f: xs[min(len(xs) - 1, int(f * len(xs)))]
    worst = sorted(rows, key=lambda r: -(r[1] + r[2]))[:10]
    summary = {"frames": len(rows), "total": {"max": tot[-1], "p99": q(tot, .99), "p95": q(tot, .95), "mean": round(sum(tot) / len(tot), 1)},
               "playfield": {"max": pl[-1], "p99": q(pl, .99), "p95": q(pl, .95), "mean": round(sum(pl) / len(pl), 1)},
               "worst": [{"frame": r[0], "playfield": r[1], "hud": r[2], "objects": r[3]} for r in worst]}
    json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), indent=1)

    # compare sheet: worst frames, then evenly spread
    pick = [r for r in worst[:a.sheet // 2]]
    step = max(1, len(rows) // max(1, a.sheet - len(pick)))
    pick += [r for r in rows[::step] if r not in pick][:a.sheet - len(pick)]
    cells = []
    for fr, p, h, k, png in pick:
        d = json.load(open(os.path.join(a.dump, f"f{fr}.json")))
        sc = scene(d, D)
        svg = ['<svg viewBox="0 0 224 224" width="448" height="448" style="background:#05070a">']
        svg.append('<clipPath id="c%d"><rect x="0" y="0" width="224" height="224"/></clipPath><g clip-path="url(#c%d)">' % (fr, fr))
        for l, b, _ in sc:
            svg.append(A.svg_lines(l, b, width=0.7))
        svg.append("</g></svg>")
        img = base64.b64encode(open(os.path.join(a.dump, png), "rb").read()).decode()
        cells.append(f'<figure><img src="data:image/png;base64,{img}" width="576" height="448">{"".join(svg)}'
                     f'<figcaption>frame {fr}: {p} playfield strokes + ~{h} HUD = {p + h}; '
                     f'{", ".join(f"{n} x{c}" for n, c in sorted(k.items()))}</figcaption></figure>')
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Vexonian P0-6 vector frames</title><style>
body{{background:#0b0d12;color:#cfd6e4;font:14px/1.4 system-ui,sans-serif;margin:24px}} figure{{margin:0 0 22px}}
img{{image-rendering:pixelated;vertical-align:top;margin-right:12px}} figcaption{{color:#9aa6bf;margin-top:4px}}
.warn{{color:#e8b86b}}</style></head><body>
<h1>Vexonian P0-6: arcade frame | vector render</h1>
<p class="warn">Left: MAME snapshots of your own romset. Keep local, do not commit or publish.</p>
<p>{summary['frames']} frames. Strokes per frame (playfield + estimated portrait HUD): max {summary['total']['max']},
99th percentile {summary['total']['p99']}, 95th {summary['total']['p95']}, mean {summary['total']['mean']}.
Playfield alone: max {summary['playfield']['max']}, p99 {summary['playfield']['p99']}, mean {summary['playfield']['mean']}.</p>
{''.join(cells)}</body></html>"""
    open(os.path.join(out_dir, "compare.html"), "w").write(html)
    print(f"{len(rows)} frames -> {out_dir}: total strokes max {summary['total']['max']}, p99 {summary['total']['p99']}, "
          f"mean {summary['total']['mean']}; playfield max {summary['playfield']['max']}")


if __name__ == "__main__":
    main()
