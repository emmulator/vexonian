#!/usr/bin/env python3
"""hud.py -- the HUD and the playfield text, as vector strokes (the reference for the C port).

    python3 tools/hud.py FRAMES.txt OUT.txt [--landscape] [--svg FRAME,FRAME,... SVGDIR]

--landscape gives the SCREEN HORIZONTAL layout (280 x 224 canvas, the panel in a column right of the playfield,
L_* constants); without it, the portrait layout below.

FRAMES.txt is `vector_frame.py --export` output (F / V / R / P / B records). OUT.txt gets, for every frame,
`F <frame>` and then `S x0 y0 x1 y1 brightness` lines, 2 decimals, in this order:
  1. playfield text: every visible font tile (codes 0-35) of the playfield tilemap, at its scrolled position,
     clipped by the playfield rule of vector_frame.clip_segments();
  2. the HUD strip below the playfield (y 228-280 of the 224 x 280 portrait canvas), from the radar panel
     tilemap ($8000-$83FF, 8 columns x 32 rows, cell (r, c) at byte r * 32 + c).
Coordinates are arcade pixels with the playfield at x 0-224, y 0-224 (y down); the cart maps the canvas
onto the Vectrex screen with one transform.

Panel rows used (docs/catalogue.md): 2 "HI-SCORE", 3 high score, 4 "1UP", 5 score, 8-11 the message block
(CONDITION + bars + GREEN/YELLOW/RED, or FORMATION + ATTACK + the formation dots), 12-25 the radar map
(tile $27 = a station), 26-27 the remaining-ship icons (one 2x2 group per ship, $30 top left), 29 ROUND n.
A panel tile is drawn only if its colour shows: the game hides leading zeros and blinks 1UP by switching to
a colour whose four pens are all black. That table comes from the colour PROMs (`visible_colours`).

Text is the UVMC2 kit's 4x6 stroke font (sdk/uvm2-sdk/uvm2_font.h, Dani Ferrer, MIT intent), one glyph per
8 x 8 cell drawn 1 px per font unit, so the C port can use the kit's header directly.
"""
import argparse, os, re, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import art_sheet as A      # noqa: E402
import vector_frame as V   # noqa: E402

KIT = os.environ.get("UVMC2_KIT", os.path.join(REPO, "third_party", "uvmc2-starter-kit"))   # the pinned submodule
FONT_H = os.path.join(KIT, "sdk", "uvm2-sdk", "uvm2_font.h")
ROMZIP = os.path.join(REPO, "roms", "bosco1.zip")

# brightness per element (tunable in playtesting, P1-9)
B_TEXT, B_SCORE, B_MSG, B_BAR, B_BOX, B_STATION, B_DOT, B_SHIP, B_FIELDTEXT = 96, 112, 127, 64, 48, 96, 127, 96, 100

# layout (canvas pixels, top-left of each 8-cell text row; cells advance 6 px)
ADV = 6
LEFT, MID = 4, 98                  # MID centred between the left column (4-52) and the radar (192-220)
ROW_1UP, ROW_SCORE, ROW_HILABEL, ROW_HI, ROW_SHIPS = 230, 238, 250, 258, 274
ROW_MSG = (230, 238, 246, 254)          # panel rows 8-11
ROW_ROUND = 268
RADAR = (192.0, 227.0, 28.0, 49.0)      # x, y, w, h of the radar box: the panel's 64 x 112 map at 7/16, true shape
# (it was 56 x 46, which squashed y 2.1x more than x: a column of stations became a short bar, console 2026-11-26)
SHIP_SCALE = 0.5

# Landscape (SCREEN HORIZONTAL on the kit's OPTIONS screen, 2026-11-27): a 280 x 224 canvas, the playfield where it
# always is (x 0-224) and the panel in a 56 px column to its right, every element on the arcade's own panel row
# (row r at y = 8 r - 16, as the arcade shows it). Text cells start at L_TEXT_X (8 cells x 6 px end at 276); the
# CONDITION / FORMATION block at L_MSG_X, because those words are spelled out in 9 cells (227-279). The radar is the
# panel's 64 x 112 map at 7/8 (true shape, 4 x the portrait radar's area), centred on rows 12-25 (y 80-192); station
# marks and dots are 1.5 x the portrait ones; ship icons at 3/4.
L_TEXT_X, L_MSG_X = 226, 225
L_RADAR = (224.0, 87.0, 56.0, 98.0)
L_SHIP_SCALE = 0.75
L_SHIP_X, L_SHIP_DX, L_SHIP_Y = 232, 14, 198
# rows of the panel's text, by arcade row (console 2026-11-27: on the arcade's own 8 px rows HI-SCORE and its value
# ran together in the tube's top-right corner, so the top block is spread and ROUND lifted off the bottom corner)
L_ROW = {2: 2, 3: 13, 4: 28, 5: 39, 29: 209}
L_MSG_DY = 3                           # the message rows (8-11), each 3 px lower than the arcade's
L_STATION, L_DOT = 1.5, 0.75          # half-sizes of the radar x and dot (portrait: 1 and 0.5)


def load_font(path=FONT_H):
    """{char code: [polyline, ...]} in font units (x 0-4, y 0-6, y up)"""
    src = open(path).read()

    def arr(name):
        body = re.search(name + r"\[\]\s*=\s*\{(.*?)\};", src, re.S).group(1)
        return [int(t) for t in re.findall(r"\d+", body)]
    data, off, length = arr("uvm2_font_data"), arr("uvm2_font_offset"), arr("uvm2_font_length")
    first = int(re.search(r"#define UVM2_FONT_FIRST\s+(\d+)", src).group(1))
    glyphs = {}
    for i, (o, n) in enumerate(zip(off, length)):
        lines, cur = [], None
        for k in range(o, o + n, 3):
            cmd, gx, gy = data[k], data[k + 1], data[k + 2]
            if cmd == 1 or cur is None:
                cur = [(gx, gy)]
                lines.append(cur)
            else:
                cur.append((gx, gy))
        glyphs[first + i] = [p for p in lines if len(p) > 1]
    return glyphs


FONT = load_font()
# Line-saving glyphs on top of the kit font (proposal B, chosen 2026-11-26): the same grid, the rounded corners of
# R, D, P and 2 cut to one line or a slant, G without its inner bar. Each line costs ~110 us of beam whatever its
# length, so these save ~15 strokes a frame of readouts. cart/src/hud.c font_lean[] must match.
FONT_LEAN = {
    "R": [[(0, 0), (0, 6), (4, 6), (4, 3), (0, 3), (4, 0)]],
    "D": [[(0, 0), (0, 6), (4, 5), (4, 1), (0, 0)]],
    "P": [[(0, 0), (0, 6), (4, 6), (4, 3), (0, 3)]],
    "2": [[(0, 6), (4, 6), (4, 3), (0, 0), (4, 0)]],
    "G": [[(4, 6), (0, 6), (0, 0), (4, 0), (4, 3)]],
}
FONT.update({ord(k): v for k, v in FONT_LEAN.items()})


def tile_char(code):
    """the character a font tile shows: 0-9, then A-Z; $26 is the hyphen; None for anything else"""
    if code < 10:
        return chr(48 + code)
    if code < 36:
        return chr(55 + code)
    if code == 0x26:
        return "-"
    return None


def glyph(ch, x, y):
    """polylines for one character in the 8 x 8 cell whose top-left is (x, y): 1 px per font unit"""
    return [[(x + 2 + gx, y + 7 - gy) for gx, gy in p] for p in FONT.get(ord(ch), [])]


def visible_colours(romzip=ROMZIP):
    """64 flags: does panel colour c have any non-black pen (MAME bosco.cpp: chars use lookup | 0x10)"""
    z = zipfile.ZipFile(romzip)
    pal, lut = z.read("bos1-6.6b"), z.read("bos1-5.4m")
    return [any(pal[(lut[c * 4 + p] & 0x0F) | 0x10] != 0 for p in range(4)) for c in range(64)]


def panel(v, r, c):
    """(code, colour) of the tile in panel row r, display column c (0 = left). MAME repeats the 8-column
    tilemap across the screen and shows it from screen column 28, so display column c is tilemap column
    (c + 4) % 8."""
    i = r * 32 + (c + 4) % 8
    return v[i], v[0x800 + i] & 0x3F


def text_row(v, vis, r, x, y, cols=range(8), word=None):
    """one panel row as glyphs at fixed cells; hidden tiles leave their cell empty"""
    out = []
    if word is not None:
        return [g for i, ch in enumerate(word) for g in glyph(ch, x + i * ADV, y)]
    for i, c in enumerate(cols):
        code, col = panel(v, r, c)
        ch = tile_char(code)
        if ch and vis[col]:
            out += glyph(ch, x + i * ADV, y)
    return out


def message_row(v, vis, r, x, y):
    """panel rows 8-11: labels with the CONDITION/FORMATION ligature tiles, bar tiles ($7D) as one line,
    formation dots ($3D/$3E) as short strokes"""
    codes = [panel(v, r, c) for c in range(8)]
    shown = [(code, col) for code, col in codes]
    if r == 8:
        head = "".join(tile_char(code) or "?" for code, _ in shown[:5])
        if any(vis[col] for _, col in shown):
            if head.startswith("COND"):
                return [(text_row(v, vis, r, x, y, word="CONDITION"), B_TEXT)]
            if head.startswith("FORMA"):
                return [(text_row(v, vis, r, x, y, word="FORMATION"), B_TEXT)]
    out = []
    bars = [i for i, (code, col) in enumerate(shown) if code == 0x7D and vis[col]]
    if bars:
        out.append(([[(x + bars[0] * ADV, y + 3.5), (x + (bars[-1] + 1) * ADV, y + 3.5)]], B_BAR))
    dots = []
    for i, (code, col) in enumerate(shown):
        if code in (0x3D, 0x3E) and vis[col]:
            cx = x + i * ADV + 3
            dots.append([(cx - 1, y + 3.5), (cx + 1, y + 3.5)])
    if dots:
        out.append((dots, B_MSG))
    out.append((text_row(v, vis, r, x, y), B_MSG))
    return out


def radar_xy(sx, sy, box=RADAR):
    """panel screen position (x 224-288, y 80-192 before MAME's 3 px shift) -> canvas"""
    rx, ry, rw, rh = box
    return rx + (sx - 224) * rw / 64.0, ry + (sy - 80) * rh / 112.0


def hud(v, bullets, vis, D, landscape=False):
    """-> [(polylines, brightness)] for the HUD: the strip below the playfield (portrait) or the column to its
    right (landscape); the same elements in the same order either way"""
    out = []
    if landscape:
        ry_ = lambda r: 8 * r - 16
        out.append((text_row(v, vis, 4, L_TEXT_X, L_ROW[4], cols=range(3)), B_TEXT))
        out.append((text_row(v, vis, 5, L_TEXT_X, L_ROW[5]), B_SCORE))
        out.append((text_row(v, vis, 2, L_TEXT_X, L_ROW[2]), B_TEXT))
        out.append((text_row(v, vis, 3, L_TEXT_X, L_ROW[3]), B_SCORE))
        for r in range(8, 12):
            out += message_row(v, vis, r, L_MSG_X, ry_(r) + L_MSG_DY)
        out.append((text_row(v, vis, 29, L_TEXT_X, L_ROW[29]), B_TEXT))
        box, sh_scale, sh_xy, st_h, dot_h = L_RADAR, L_SHIP_SCALE, lambda i: (L_SHIP_X + L_SHIP_DX * i, L_SHIP_Y), \
            L_STATION, L_DOT
    else:
        out.append((text_row(v, vis, 4, LEFT, ROW_1UP, cols=range(3)), B_TEXT))
        out.append((text_row(v, vis, 5, LEFT, ROW_SCORE), B_SCORE))
        out.append((text_row(v, vis, 2, LEFT, ROW_HILABEL), B_TEXT))
        out.append((text_row(v, vis, 3, LEFT, ROW_HI), B_SCORE))
        for k, r in enumerate(range(8, 12)):
            out += message_row(v, vis, r, MID, ROW_MSG[k])
        out.append((text_row(v, vis, 29, MID, ROW_ROUND), B_TEXT))
        box, sh_scale, sh_xy, st_h, dot_h = RADAR, SHIP_SCALE, lambda i: (LEFT + 4 + 12 * i, ROW_SHIPS), 1.0, 0.5
    # remaining ships: one icon per visible $30 tile in row 26
    ships = sum(1 for c in range(8) if panel(v, 26, c)[0] == 0x30 and vis[panel(v, 26, c)[1]])
    icon = D["HUD ship"]
    for i in range(ships):
        dx, dy = sh_xy(i)
        out.append((A.transform(icon["lines"], 0, scale=icon.get("scale", 1.0) * sh_scale, dx=dx, dy=dy), B_SHIP))
    # radar: box, stations, dots
    rx, ry, rw, rh = box
    out.append(([[(rx, ry), (rx + rw, ry), (rx + rw, ry + rh), (rx, ry + rh), (rx, ry)]], B_BOX))
    st = []
    for r in range(12, 26):
        for c in range(8):
            code, col = panel(v, r, c)
            if code == 0x27 and vis[col]:
                x, y = radar_xy(224 + c * 8 + 4, r * 8 - 16 + 4, box)
                st += [[(x - st_h, y - st_h), (x + st_h, y + st_h)], [(x - st_h, y + st_h), (x + st_h, y - st_h)]]   # a small x
    if st:
        out.append((st, B_STATION))
    dots = []
    for bx, by in bullets:
        sx, sy = bx + 2, by - 16 + 2
        if 224 <= sx < 288 and 80 <= sy < 192:
            x, y = radar_xy(sx, sy, box)
            dots.append([(x - dot_h, y), (x + dot_h, y)])
    if dots:
        out.append((dots, B_DOT))
    return [(lines, b) for lines, b in out if lines]


# The attract title: the arcade spells the game's name in big block letters made of tiles 37 and 126, rows 8-18,
# columns 2-26 of the tilemap, slid in with the scroll registers and erased row by row as it scrolls out. Ours is
# the word in the HUD stroke font, 4 px per font unit wide and 9 tall (54 px), drawn twice 1.5 px apart, each letter
# placed (and wrapped) by its own tile column and shown while any title tile is left in its columns, rows 12-18.
TITLE = "BOSCONIAN"
TITLE_CODES = (37, 126)
TITLE_ROW, TITLE_COL, TITLE_PITCH, TITLE_SX, TITLE_SY = 18, 2, 22, 3.25, 9
# (TITLE_SX was 4: 16-px letters on the 22-px pitch, doubled 1.5 px apart, touched on the console, 2026-11-27)
B_TITLE = 127
TITLE_MIN_TILES = 64


def title_kern():
    """per-letter x shift (px) so the ink gaps between the title's letters are all equal (B and I are narrower
    than the slots the arcade's tile columns give them), first letter's left and last letter's right kept"""
    ext = [(min(x for p in FONT[ord(ch)] for x, _ in p), max(x for p in FONT[ord(ch)] for x, _ in p)) for ch in TITLE]
    left = [4 + TITLE_PITCH * k + lo * TITLE_SX for k, (lo, hi) in enumerate(ext)]
    ink = sum((hi - lo) * TITLE_SX for lo, hi in ext)
    gap = (left[-1] + (ext[-1][1] - ext[-1][0]) * TITLE_SX - left[0] - ink) / (len(TITLE) - 1)
    out, x = [], left[0]
    for k, (lo, hi) in enumerate(ext):
        out.append(round((x - left[k]) * 16) / 16)      # whole 1/16 px, as the cart draws
        x += (hi - lo) * TITLE_SX + gap
    return out


TITLE_DX = title_kern()      # cart/src/hud.c title_dx[] (in 1/16 px) must match
# The copyright line under it: tile 40 is the copyright sign (ours: a C in a diamond), 52 a full stop; 41-47 are the
# maker's name as a 7-tile logo (ours: the name in the HUD font, centred on the 7 tiles, anchored on tile 41).
MAKER = "NAMCO"


def title_contrast(romzip=ROMZIP):
    """64 flags: in colour c, do pen 3 (the title's letter tiles, 37) and pen 0 (the fill round them, 126) differ?
    The arcade writes the title in colour 25 (letters and fill the same grey: a blank screen), then turns each
    column to 26 (black letters on grey) as it slides in, then 29 (red on black): a letter shows only then."""
    z = zipfile.ZipFile(romzip)
    pal, lut = z.read("bos1-6.6b"), z.read("bos1-5.4m")
    pen = lambda c, p: pal[(lut[c * 4 + p] & 0x0F) | 0x10] != 0
    return [pen(c, 0) != pen(c, 3) for c in range(64)]


_CONTRAST = None


def title_lines(v, regs, vis):
    global _CONTRAST
    if _CONTRAST is None:
        _CONTRAST = title_contrast()
    out = []
    # the real title fills rows 8-18 with 141 tiles 37/126; the high-score screen's block lettering uses a few of
    # the same codes (14: drew "OSCONIA" over CONGRATULATIONS, console 2026-11-27), the RAM-test noise 2
    if sum(1 for i in range(8 * 32, 19 * 32) if v[0x400 + i] in TITLE_CODES) < TITLE_MIN_TILES:
        return out
    for k, ch in enumerate(TITLE):
        left = 4 + TITLE_PITCH * k
        c0, sub = TITLE_COL + left // 8, left % 8
        if not any(v[0x400 + r * 32 + (c % 32)] == TITLE_CODES[0] and _CONTRAST[v[0xC00 + r * 32 + (c % 32)] & 0x3F]
                   for r in range(TITLE_ROW - 6, TITLE_ROW + 1) for c in range(c0, c0 + 4)):
            continue
        # x not wrapped: the title slides in from the right through the tilemap's hidden 32 px (x 224-255)
        x = (c0 * 8 - regs["scrollx"]) % 256
        y = V.tile_screen(TITLE_ROW, c0 % 32, regs)[1]
        # drawn once (a second pass 1.5 px over looked misaligned on the console, 2026-11-27)
        for p in FONT.get(ord(ch), []):
            q = [(x + sub + TITLE_DX[k] + gx * TITLE_SX, y + 8 - gy * TITLE_SY) for gx, gy in p]
            # only segments wholly on the field: a 54-px letter half off an edge would reach past the
            # Vectrex screen (console window check, 2026-11-26), so it appears stroke by stroke
            for a, b in zip(q, q[1:]):
                if all(0 <= t <= 224 for t in (a[0], a[1], b[0], b[1])):
                    out.append([a, b])
    return out


# The high-score screen ("CONGRATULATIONS ... THE HIGH SCORE OF THE DAY") shows the score in big block digits built
# from the same 2 x 2 block-pixel tiles as the title. Ours: the HI-SCORE readout's digits in the HUD font, 4 x 5.25
# px a unit, one per equal slot across the block area (whole 1/16 px, as the cart draws).
BLOCK_TILES = (37, 54, 56, 57, 125, 126)


def big_score(v, regs, vis):
    if sum(1 for i in range(8 * 32, 19 * 32) if v[0x400 + i] in TITLE_CODES) >= TITLE_MIN_TILES:
        return []                                   # the real title (title_lines) owns these tiles
    cells = [(r, c) for r in range(8, 25) for c in range(32)
             if v[0x400 + r * 32 + c] in BLOCK_TILES and vis[v[0xC00 + r * 32 + c] & 0x3F]]
    if len(cells) < 8:
        return []
    digits = [tile_char(code) for code, col in (panel(v, 3, c) for c in range(8)) if code < 10 and vis[col]]
    if not digits:
        return []
    r0, r1 = min(r for r, _ in cells), max(r for r, _ in cells)
    c0, c1 = min(c for _, c in cells), max(c for _, c in cells)
    x, y = V.tile_screen(r0, c0, regs)
    slot = (c1 - c0 + 1) * 128 // len(digits)
    oy = (y + (r1 - r0 + 1) * 8) * 16 - 8
    out = []
    for k, ch in enumerate(digits):
        ox = x * 16 + k * slot + int((slot - 256) / 2)
        for p in FONT.get(ord(ch), []):
            q = [((ox + gx * 64) / 16, (oy - gy * 84) / 16) for gx, gy in p]
            for a, b in zip(q, q[1:]):
                if all(0 <= t <= 224 for t in (a[0], a[1], b[0], b[1])):
                    out.append([a, b])
    return out


def field_text(v, scroll, vis):
    """visible font tiles of the playfield tilemap (attract text, READY, GAME OVER, ...), the copyright line's
    sign, full stop and maker's name, then the attract title"""
    regs = {"scrollx": scroll[0], "scrolly": scroll[1]}
    out = []
    for i in range(1024):
        code, col = v[0x400 + i], v[0xC00 + i] & 0x3F
        if not col or not vis[col] or not (code < 36 or code in (0x26, 40, 41, 52)):
            continue
        r, c = divmod(i, 32)
        x, y = V.tile_screen(r, c, regs)
        if not V.on_field(x + 4, y + 4, 8):
            continue
        if code < 36 or code == 0x26:          # 0x26: the hyphen (COSMO-MINE)
            out += glyph(tile_char(code), x, y)
        elif code == 40:
            out += [[(x + 4, y + 0.5), (x + 7.5, y + 4), (x + 4, y + 7.5), (x + 0.5, y + 4), (x + 4, y + 0.5)],
                    [(x + 5.5, y + 2.5), (x + 2.5, y + 2.5), (x + 2.5, y + 5.5), (x + 5.5, y + 5.5)]]
        elif code == 52:
            out += [[(x + 4, y + 6.5), (x + 4, y + 7.5)]]
        else:
            for k, ch in enumerate(MAKER):
                out += glyph(ch, x + 12 + 6 * k, y)
    res = [(out, B_FIELDTEXT)] if out else []
    t = title_lines(v, regs, vis) or big_score(v, regs, vis)
    if t:
        res.append((t, B_TITLE))
    return res


def clipped(lines):
    for p in lines:
        for (x0, y0), (x1, y1) in zip(p, p[1:]):
            if max(x0, x1) < 0 or min(x0, x1) > 224 or max(y0, y1) < 0 or min(y0, y1) > 224:
                continue
            yield x0, y0, x1, y1


def segments(lines):
    for p in lines:
        for (x0, y0), (x1, y1) in zip(p, p[1:]):
            yield x0, y0, x1, y1


def read_frames(path):
    cur = None
    for line in open(path):
        t = line.split()
        if not t:
            continue
        if t[0] == "F":
            if cur:
                yield cur
            cur = {"frame": int(t[1]), "bullets": []}
        elif t[0] == "V":
            cur["vram"] = bytes.fromhex(t[1])
        elif t[0] == "R":
            cur["scroll"] = (int(t[1]), int(t[2]))
        elif t[0] == "B":
            cur["bullets"].append((int(t[1]), int(t[2])))
    if cur:
        yield cur


def frame_strokes(f, vis, D, landscape=False):
    out = []
    for lines, b in field_text(f["vram"], f["scroll"], vis):
        out += [(s, b) for s in clipped(lines)]
    for lines, b in hud(f["vram"], f["bullets"], vis, D, landscape):
        out += [(s, b) for s in segments(lines)]
    return out


def svg(strokes, path, landscape=False):
    W, H = (280, 224) if landscape else (224, 280)
    body = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -4 {W + 8} {H + 8}" width="{(W + 8) * 3}" '
            f'height="{(H + 8) * 3}"><rect x="-4" y="-4" width="{W + 8}" height="{H + 8}" fill="#05070a"/>'
            f'<rect x="0" y="0" width="224" height="224" fill="none" stroke="#334" stroke-width="0.4"/>']
    for (x0, y0, x1, y1), b in strokes:
        op = 0.35 + 0.65 * b / 127
        body.append(f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="#bfe8ff" '
                    f'stroke-opacity="{op:.2f}" stroke-width="0.6" stroke-linecap="round"/>')
    body.append("</svg>")
    open(path, "w").write("".join(body))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frames")
    ap.add_argument("out")
    ap.add_argument("--svg", nargs=2, metavar=("FRAMES", "DIR"))
    ap.add_argument("--landscape", action="store_true", help="the SCREEN HORIZONTAL layout (280 x 224 canvas)")
    a = ap.parse_args()
    D = {o["name"]: o for o in __import__("json").load(open(os.path.join(REPO, "prototype", "art", "designs.json")))["objects"]}
    vis = visible_colours()
    want = set(int(x) for x in a.svg[0].split(",")) if a.svg else set()
    n = 0
    with open(a.out, "w") as fh:
        for f in read_frames(a.frames):
            st = frame_strokes(f, vis, D, a.landscape)
            fh.write(f"F {f['frame']}\n")
            for (x0, y0, x1, y1), b in st:
                fh.write(f"S {x0:.2f} {y0:.2f} {x1:.2f} {y1:.2f} {b}\n")
            n += len(st)
            if f["frame"] in want:
                os.makedirs(a.svg[1], exist_ok=True)
                svg(st, os.path.join(a.svg[1], f"hud-{f['frame']}.svg"), a.landscape)
    print(f"{n} strokes")


if __name__ == "__main__":
    main()
