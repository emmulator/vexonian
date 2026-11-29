#!/usr/bin/env python3
"""art_sheet.py -- the phase 0 art sheet: arcade pixels next to the proposed vector art, plus screen mocks.

    python3 tools/atlas.py          # once: decodes the graphics from YOUR roms/bosco1.zip
    python3 tools/art_sheet.py      # -> prototype/out/art-sheet.html

The vector designs (prototype/art/designs.json) are ours and committed. The arcade pixels come from the
user's own romset via prototype/out/atlas/atlas.json, so the sheet is written to prototype/out/ (git-ignored)
and must not be committed or published.
"""
import argparse, base64, json, math, os, struct, sys, zlib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GREY = [(0, 0, 0), (90, 90, 90), (170, 170, 170), (255, 255, 255)]
BEAM = "#9fe8ff"


def png_data_uri(pixels, w, scale=4):
    h = len(pixels) // w
    rows = []
    for y in range(h * scale):
        row = bytearray()
        for x in range(w * scale):
            row += bytes(GREY[pixels[(y // scale) * w + x // scale]])
        rows.append(b"\0" + bytes(row))
    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w * scale, h * scale, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(data).decode()


def transform(lines, angle=0.0, flipx=False, flipy=False, scale=1.0, dx=0.0, dy=0.0):
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    out = []
    for poly in lines:
        pts = []
        for x, y in poly:
            x, y = x * scale, y * scale
            x, y = x * c - y * s, x * s + y * c      # y grows downward, so positive angles turn clockwise
            if flipx:
                x = -x
            if flipy:
                y = -y
            pts.append((x + dx, y + dy))
        out.append(pts)
    return out


def hexagon(cx, cy, r, start=90.0):
    pts = [(cx + r * math.cos(math.radians(start + 60 * k)), cy - r * math.sin(math.radians(start + 60 * k))) for k in range(6)]
    return pts + [pts[0]]


def station_lines(o, pods=(1, 1, 1, 1, 1, 1), door=0, facing="horizontal"):
    """The station as polylines for one state: pods (1 intact, 0 shot), door stage (0 closed .. 3 open), facing.
    Returns (lines at station brightness, dim wreck lines, full-brightness lines)."""
    S = o["station"]
    pr, rr, cr = S["pod_radius"], S["ring_radius"], S["core_radius"]
    g = S["door_gap"][door]
    hw = cr * math.sqrt(3) / 2                                                  # half the core's width
    centres = [(rr * math.sin(math.radians(a)), -rr * math.cos(math.radians(a))) for a in S["pod_angles"]]
    gaps = {tuple(sorted(g_)) for g_ in S["gaps"]}
    # The core is two half-hexagons that slide apart across the mouth axis (horizontal facing: top and bottom
    # halves, parting vertically), so an open station shows its heart between them, as the arcade's does; at rest
    # they meet and read as one hexagon with a seam (console 2026-11-27: the doors opening inside a closed core).
    # The halves are the core hexagon (hexagon(0, 0, cr): points up and down, so each spoke meets a corner) cut
    # through its side edges; closed, the bottom half leaves out its flat edge (the top half's already draws it).
    top = [(-hw, -g), (-hw, -cr / 2 - g), (0, -cr - g), (hw, -cr / 2 - g), (hw, -g), (-hw, -g)]
    bot = [(-hw, g), (-hw, cr / 2 + g), (0, cr + g), (hw, cr / 2 + g), (hw, g)] + ([(-hw, g)] if g > 0 else [])
    lines, wreck, bright = [top, bot], [], []
    for i, (cx, cy) in enumerate(centres):
        d = math.hypot(cx, cy)
        ux, uy = cx / d, cy / d
        sy = -g if cy < 0 else g                                                    # the spoke rides its half
        lines.append([(ux * cr, uy * cr + sy), (ux * (d - pr), uy * (d - pr))])     # spoke
        j = (i + 1) % 6
        if tuple(sorted((i, j))) not in gaps:                                       # strut, except across a mouth
            nx, ny = centres[j]
            dx, dy = nx - cx, ny - cy
            L = math.hypot(dx, dy)
            lines.append([(cx + dx / L * pr, cy + dy / L * pr), (nx - dx / L * pr, ny - dy / L * pr)])
        hx = hexagon(cx, cy, pr)
        if pods[i]:
            lines.append(hx)
        else:                                                                       # shot pod: the half facing the core + a crack
            best = max(range(6), key=lambda k: sum((hx[(k + t) % 6][0] - cx) * -ux + (hx[(k + t) % 6][1] - cy) * -uy
                                                   for t in range(4)))
            half = [hx[(best + t) % 6] for t in range(4)]
            A, D = half[0], half[-1]
            jag = [D,
                   (cx + 0.5 * (D[0] - cx) + 0.35 * pr * ux, cy + 0.5 * (D[1] - cy) + 0.35 * pr * uy),
                   (cx - 0.1 * pr * ux, cy - 0.1 * pr * uy),
                   (cx + 0.5 * (A[0] - cx) + 0.35 * pr * ux, cy + 0.5 * (A[1] - cy) + 0.35 * pr * uy),
                   A]
            wreck.append(half + jag[1:])                                            # half a pod, closed by a jagged break
    if g > 0:                                                                       # the heart, as wide as the gap
        e = S["eye_width"] * g / S["door_gap"][-1]
        bright.append([(-e, 0), (0, -g), (e, 0), (0, g), (-e, 0)])
    sc = o.get("scale", 1.0)
    rot = (lambda x, y: (y, -x)) if facing == "vertical" else (lambda x, y: (x, y))
    tf = lambda ls: [[rot(x * sc, y * sc) for x, y in p] for p in ls]
    return tf(lines), tf(wreck), tf(bright)

def strokes(lines):
    return sum(len(p) - 1 for p in lines)


def svg_lines(lines, brightness=127, width=0.6):
    op = 0.45 + 0.55 * brightness / 127
    return "".join(
        f'<polyline points="{" ".join(f"{x:.2f},{y:.2f}" for x, y in p)}" fill="none" stroke="{BEAM}" '
        f'stroke-opacity="{op:.2f}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>'
        for p in lines)


def obj_lines(o, code=None, extra_scale=1.0):
    src = o["source"]
    angle = 0.0
    if code is not None and "frame_of_code" in src:
        angle = src["frame_of_code"][src["codes"].index(code)] * src["step"]
    sc = o.get("scale", 1.0) * extra_scale
    if o["name"] == "Small explosion" and code is not None:
        sc *= {40: 0.5, 41: 0.75, 42: 1.0}.get(code, 1.0)
    return transform(o["lines"], angle, scale=sc)


def pair_cell(o, code, atlas):
    px = atlas["sprites"][code]
    img = png_data_uri(px, 16)
    vec = obj_lines(o, code)
    return (f'<div class="pair"><img src="{img}" width="64" height="64" alt="sprite {code}">'
            f'<svg viewBox="-8 -8 16 16" width="64" height="64">{svg_lines(vec, o["brightness"])}</svg>'
            f'<span>{code}</span></div>')


def text_strokes(s):
    return 4 * sum(1 for ch in s if ch != " ")   # estimate: the SDK's stroke font averages ~4 strokes a glyph


def mock(designs, layout):
    D = {o["name"]: o for o in designs["objects"]}
    items = []   # (lines, brightness)

    def put(name, x, y, angle=0.0, scale=1.0):
        o = D[name]
        items.append((transform(o["lines"], angle, scale=o.get("scale", 1.0) * scale, dx=x, dy=y), o["brightness"]))

    st_lines, st_wreck, st_bright = station_lines(D["Space station"], (1, 1, 0, 1, 1, 1), 3, "vertical")
    items.append(([[(x + 150, y + 70) for x, y in p] for p in st_lines], D["Space station"]["brightness"]))
    items.append(([[(x + 150, y + 70) for x, y in p] for p in st_wreck], D["Space station"]["station"]["wreck_brightness"]))
    items.append(([[(x + 150, y + 70) for x, y in p] for p in st_bright], 127))
    for i, (x, y) in enumerate([(40, 150), (52, 142), (52, 158), (64, 134), (64, 166)]):
        put("I-type", x, y, 90)
    put("P-type", 180, 170, -60)
    put("P-type", 196, 150, -45)
    put("E-type", 30, 40, 135)
    put("Spy ship", 200, 200, -90)
    for x, y in [(30, 100), (90, 200), (170, 120), (210, 40)]:
        put("Asteroid", x, y, 0)
    for x, y in [(100, 40), (60, 70), (130, 190)]:
        put("Cosmo-mine", x, y)
    put("Player fighter", 112, 112, 45)
    for x, y in [(122, 102), (127, 97), (102, 122)]:
        put("Bullet", x, y, 45)
    put("Small explosion", 177, 100)

    play = sum(strokes(l) for l, _ in items)
    texts, hud = [], []
    if layout == "portrait":
        W, H, field = 224, 280, (0, 0, 224, 224)
        radar = (160, 230, 56, 46)
        texts = [(6, 238, "1UP"), (6, 252, "0012340"), (6, 266, "HI 20000"), (86, 266, "ROUND 3")]
        cond = (86, 238, "RED")
        ship_icons = [(92 + 12 * i, 252) for i in range(3)]
    else:
        W, H, field = 288, 224, (0, 0, 224, 224)
        radar = (228, 96, 56, 96)
        texts = [(230, 10, "HI"), (230, 22, "20000"), (230, 38, "1UP"), (230, 50, "12340"), (230, 216, "ROUND 3")]
        cond = (230, 70, "RED")
        ship_icons = [(236 + 12 * i, 200) for i in range(3)]
    for x, y in ship_icons:
        hud.append((transform(D["Player fighter"]["lines"], 0, scale=0.6, dx=x, dy=y), 100))
    rx, ry, rw, rh = radar
    hud.append(([[(rx, ry), (rx + rw, ry), (rx + rw, ry + rh), (rx, ry + rh), (rx, ry)]], 70))
    dots = [(0.62, 0.30), (0.35, 0.75), (0.80, 0.62), (0.15, 0.20)]
    for fx, fy in dots:
        x, y = rx + fx * rw, ry + fy * rh
        hud.append(([[(x - 0.6, y), (x + 0.6, y)]], 127))
    px_, py_ = rx + 0.5 * rw, ry + 0.5 * rh
    hud.append(([[(px_ - 1.5, py_), (px_ + 1.5, py_)], [(px_, py_ - 1.5), (px_, py_ + 1.5)]], 127))
    hud_strokes = sum(strokes(l) for l, _ in hud) + sum(text_strokes(t) for *_, t in texts) + text_strokes(cond[2])

    fx, fy, fw, fh = field
    svg = [f'<svg viewBox="0 0 {W} {H}" class="mockscreen" width="{W * 2}" height="{H * 2}">',
           f'<rect x="0" y="0" width="{W}" height="{H}" fill="#05070a"/>',
           f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" fill="none" stroke="#223" stroke-dasharray="2 2" stroke-width="0.5"/>']
    # a few stars: dots the Vectrex draws for almost nothing
    for i in range(24):
        sx, sy = (i * 97) % fw, (i * 57 + 13) % fh
        svg.append(f'<circle cx="{sx}" cy="{sy}" r="0.35" fill="{BEAM}" fill-opacity="0.5"/>')
    svg.append(f'<g clip-path="url(#clip{layout})"><clipPath id="clip{layout}"><rect x="{fx}" y="{fy}" width="{fw}" height="{fh}"/></clipPath>')
    for l, b in items:
        svg.append(svg_lines(l, b))
    svg.append("</g>")
    for l, b in hud:
        svg.append(svg_lines(l, b))
    for x, y, t in texts + [cond]:
        svg.append(f'<text x="{x}" y="{y}" class="vtext">{t}</text>')
    svg.append("</svg>")
    return "".join(svg), play, hud_strokes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--atlas", default=os.path.join(REPO, "prototype", "out", "atlas", "atlas.json"))
    ap.add_argument("--designs", default=os.path.join(REPO, "prototype", "art", "designs.json"))
    ap.add_argument("--out", default=os.path.join(REPO, "prototype", "out", "art-sheet.html"))
    a = ap.parse_args()
    if not os.path.isfile(a.atlas):
        sys.exit("no atlas yet: run  python3 tools/atlas.py  (it needs your own roms/bosco1.zip)")
    atlas = json.load(open(a.atlas))
    designs = json.load(open(a.designs))

    sections = []
    total_rows = []
    for o in designs["objects"]:
        src = o["source"]
        if "station" in o:
            cells, n = "", None
            states = [("horizontal, doors closed", (1,) * 6, 0, "horizontal"),
                      ("vertical, doors closed", (1,) * 6, 0, "vertical"),
                      ("vertical, doors opening (1)", (1,) * 6, 1, "vertical"),
                      ("vertical, doors opening (2)", (1,) * 6, 2, "vertical"),
                      ("vertical, doors OPEN: eye lit, core blinks", (1,) * 6, 3, "vertical"),
                      ("vertical, two pods shot", (1, 0, 1, 1, 1, 0), 0, "vertical"),
                      ("horizontal, five pods shot, doors open", (0, 0, 1, 0, 0, 0), 3, "horizontal")]
            for label, alive, door, facing in states:
                ls, wr, br = station_lines(o, alive, door, facing)
                k = strokes(ls) + strokes(wr) + strokes(br)
                n = k if n is None else n
                cells += (f'<div class="pair solo"><svg viewBox="-40 -40 80 80" width="160" height="160">'
                          f'{svg_lines(ls, o["brightness"], width=0.5)}{svg_lines(wr, o["station"]["wreck_brightness"], width=0.5)}'
                          f'{svg_lines(br, 127, width=0.8)}</svg>'
                          f'<span>{label}: {k} strokes</span></div>')
            total_rows.append((o["name"] + " (intact)", n))
            sections.append(f'<section><h3>{o["name"]} <small>{n} strokes intact</small></h3><p>{o["note"]}</p>'
                            f'<div class="row">{cells}</div></section>')
            continue
        n = strokes(obj_lines(o))
        total_rows.append((o["name"], n))
        cells = ""
        if src["kind"] == "sprite":
            cells = "".join(pair_cell(o, c, atlas) for c in src["codes"])
        else:
            vec = obj_lines(o)
            ext = max(max(abs(x), abs(y)) for p in vec for x, y in p) + 2
            cells = (f'<div class="pair solo"><svg viewBox="{-ext} {-ext} {2 * ext} {2 * ext}" width="128" height="128">'
                     f'{svg_lines(vec, o["brightness"], width=0.6 * ext / 8)}</svg>'
                     f'<span>{src.get("note", "")}</span></div>')
        sections.append(f'<section><h3>{o["name"]} <small>{n} strokes</small></h3><p>{o["note"]}</p>'
                        f'<div class="row">{cells}</div></section>')

    m_por, play_p, hud_p = mock(designs, "portrait")
    m_lan, play_l, hud_l = mock(designs, "landscape")
    table = "".join(f"<tr><td>{nm}</td><td>{n}</td></tr>" for nm, n in total_rows)
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Vexonian phase 0 art sheet</title>
<style>
body{{background:#0b0d12;color:#cfd6e4;font:14px/1.45 system-ui,sans-serif;margin:0}}
.wrap{{max-width:1100px;margin:0 auto;padding:28px}}
h1{{font-weight:600;margin:0 0 4px}} h2{{margin-top:36px;border-bottom:1px solid #223;padding-bottom:6px}}
h3 small{{color:#7f8aa3;font-weight:400;margin-left:8px}}
.lede{{color:#9aa6bf;max-width:760px}}
.row{{display:flex;flex-wrap:wrap;gap:10px}}
.pair{{display:grid;grid-template-columns:64px 64px;gap:4px;background:#11151d;padding:6px;border-radius:6px;align-items:center}}
.pair img{{image-rendering:pixelated;background:#000}} .pair svg{{background:#000}}
.pair span{{grid-column:1/3;text-align:center;color:#7f8aa3;font-size:12px}}
.pair.solo{{grid-template-columns:auto;max-width:300px}} .pair.solo span{{grid-column:1}}
.mocks{{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start}}
figure{{margin:0}} figcaption{{color:#9aa6bf;margin-top:6px}}
.vtext{{font:7px monospace;fill:{BEAM};fill-opacity:.9}}
table{{border-collapse:collapse}} td{{padding:2px 12px 2px 0}}
.warn{{color:#e8b86b}}
</style></head><body><div class="wrap">
<h1>Vexonian: phase 0 art sheet</h1>
<p class="lede">First proposals for every object, drawn as vectors rather than traced from the pixels:
arcade pixels (decoded from your own romset) on the left of each pair, the proposed Vectrex art on the right.
Each rotating family is one drawing turned to the frame's angle and mirrored by the sprite's flip bits, so on
the Vectrex it can turn smoothly. Stroke counts are per object; the mocks add them up for a busy screen.</p>
<p class="warn">Contains graphics decoded from the arcade ROMs: keep it local, do not commit or publish it.</p>
<h2>Screen mocks</h2>
<div class="mocks">
<figure>{m_por}<figcaption>Portrait (Vectrex upright): playfield on top, score, ships, condition and radar along the
bottom. {play_p} playfield strokes + about {hud_p} HUD strokes = <b>{play_p + hud_p}</b> a frame.</figcaption></figure>
<figure>{m_lan}<figcaption>Landscape option (Vectrex on its side): the arcade layout, panel on the right.
{play_l} + about {hud_l} = <b>{play_l + hud_l}</b> strokes a frame.</figcaption></figure>
</div>
<p class="lede">Budget reference: a 50 Hz frame on the UVMC2 is about 30,000 bus cycles and a stroke costs about 13
commands plus ~5 for a blanked move, so roughly 1,600 strokes is the hard ceiling; real games sit at 150-250
for steady brightness. Text is estimated at 4 strokes a character (the SDK's stroke font).</p>
<h2>Objects</h2>
{''.join(sections)}
<h2>Stroke counts</h2><table>{table}</table>
</div></body></html>"""
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, "w").write(html)
    print(f"art sheet -> {a.out} (portrait mock {play_p + hud_p} strokes, landscape {play_l + hud_l})")


if __name__ == "__main__":
    main()
