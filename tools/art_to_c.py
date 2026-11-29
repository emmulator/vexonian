#!/usr/bin/env python3
"""art_to_c.py -- generate cart/src/art_tables.h from the phase 0 vector art.

    python3 tools/art_to_c.py

The tables are the pre-transformed art that cart/src/render.c draws.  They are built with
tools/art_sheet.py and tools/vector_frame.py so they cannot drift from the Python reference:
every rotation, flip and scale is computed here, and the renderer only adds whole-pixel offsets.
Coordinates are int16 in 1/16 arcade pixel.  The output is deterministic.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import art_sheet as A  # noqa: E402
import hud as H  # noqa: E402
import vector_frame as V  # noqa: E402

DESIGNS = os.path.join(REPO, "prototype", "art", "designs.json")
OUT = os.path.join(REPO, "cart", "src", "art_tables.h")
UNIT = 16  # 1/16 arcade pixel


def q(v):
    """nearest 1/16 pixel"""
    return int(round(v * UNIT))


def sign(v):
    return -1 if v < 0.0 else (1 if v > 0.0 else 0)


def edge_signs(r, qr):
    """Exact signs for the two playfield edges.

    The renderer adds an integer pixel offset.  A rounded coordinate can only land exactly on
    x/y = 0 or 224 when its 1/16 value is a whole pixel, so only then do we need the sign of the
    reference's floating-point sum.  These two offsets are the only ones that can reach an edge.
    """
    if qr % 16 != 0:
        return (0, 0)
    o0 = -(qr // 16)
    o224 = 224 - (qr // 16)
    return (sign(r + o0), sign(r + o224 - 224))


class Pool:
    """unique rounded point runs; a run is a polyline (not necessarily closed)

    The edge signs are kept per coordinate so render.c can reproduce the reference's exact
    float clip test at the playfield edge.
    """

    def __init__(self):
        self.points = []   # flat int16 x, y, x, y ...
        self.edge0 = []    # flat int8, exact sign at the 0 edge
        self.edge224 = []  # flat int8, exact sign at the 224 edge
        self.runs = []     # (offset in int16 elements, number of points)
        self.index = {}

    def add(self, poly):
        key = []
        for x, y in poly:
            qx, qy = q(x), q(y)
            ex0, ex224 = edge_signs(x, qx)
            ey0, ey224 = edge_signs(y, qy)
            key.append((qx, qy, ex0, ex224, ey0, ey224))
        key = tuple(key)
        if key in self.index:
            return self.index[key]
        idx = len(self.runs)
        self.index[key] = idx
        self.runs.append((len(self.points), len(key)))
        for qx, qy, ex0, ex224, ey0, ey224 in key:
            self.points.append(qx)
            self.points.append(qy)
            self.edge0.append(ex0)
            self.edge0.append(ey0)
            self.edge224.append(ex224)
            self.edge224.append(ey224)
        return idx


def make_set(polys, bright, pool):
    return ([pool.add(p) for p in polys], bright)


def emit_array(fh, name, typ, vals, per_line=12, fmt=str, shared=False):
    # shared: one copy for every file that includes the header (weak, not static): render.c and hud.c both use it
    fh.append(("const %s %s[] __attribute__((weak)) = {" if shared else "static const %s %s[] = {") % (typ, name))
    for i in range(0, len(vals), per_line):
        fh.append("    " + ", ".join(fmt(v) for v in vals[i:i + per_line]) + ",")
    fh.append("};")


def emit_run_refs(fh, name, idxs):
    emit_array(fh, name, "uint16_t", idxs, per_line=16)


def main():
    designs = json.load(open(DESIGNS))
    D = {o["name"]: o for o in designs["objects"]}
    pool = Pool()

    # ---- sprites: one table per drawable code and flip combination -------------------------
    sprite_codes = sorted(V.SPRITE_FAMILY)
    sprite_entries = []  # (array name, run indices, brightness)
    sprite_base = {}
    for base, code in enumerate(sprite_codes):
        name = V.SPRITE_FAMILY[code]
        o = D[name]
        src = o["source"]
        angle = 0.0
        if "frame_of_code" in src:
            angle = src["frame_of_code"][src["codes"].index(code)] * src["step"]
        sc = o.get("scale", 1.0)
        if name == "Small explosion":
            sc *= {40: 0.8, 41: 1.1, 42: 1.2}[code]
        sprite_base[code] = base
        for flip in range(4):
            fx = bool(flip & 1)
            fy = bool(flip & 2)
            lines = A.transform(o["lines"], angle, fx, fy, sc, 0.0, 0.0)
            idxs, bright = make_set(lines, o["brightness"], pool)
            sprite_entries.append(("art_sprite_%d_%d" % (code, flip), idxs, bright))

    # ---- formation leaders: a family's "<name> leader" design, drawn when the sprite's colour is one of its
    # colours; appended to art_sprites (art_leader_base[code] = its base, in units of 4 flips, or -1)
    leader_base = {}
    leader_colours = set()
    nbase = len(sprite_codes)
    for code in sprite_codes:
        o = D.get(V.SPRITE_FAMILY[code] + " leader")
        if not o:
            continue
        leader_colours |= set(o["source"]["colours"])
        src = o["source"]
        angle = src["frame_of_code"][src["codes"].index(code)] * src["step"] if "frame_of_code" in src else 0.0
        leader_base[code] = nbase
        nbase += 1
        for flip in range(4):
            lines = A.transform(o["lines"], angle, bool(flip & 1), bool(flip & 2), o.get("scale", 1.0), 0.0, 0.0)
            idxs, bright = make_set(lines, o["brightness"], pool)
            sprite_entries.append(("art_sprite_lead_%d_%d" % (code, flip), idxs, bright))

    # ---- tiles: cosmo-mine and asteroid ---------------------------------------------------
    mine = D["Cosmo-mine"]
    mine_lines = A.transform(mine["lines"], 0, scale=mine.get("scale", 1.0), dx=0.0, dy=0.0)
    mine_refs, mine_bright = make_set(mine_lines, mine["brightness"], pool)

    ast = D["Asteroid"]
    ast_lines = A.transform(ast["lines"], 0, scale=ast.get("scale", 1.0), dx=0.0, dy=0.0)
    ast_refs, ast_bright = make_set(ast_lines, ast["brightness"], pool)
    # ---- tile explosions: the 2 x 2 burst's three stages, and the base explosion ----------------
    burst_codes = sorted(V.TILE_BURSTS)
    tb_sets = []
    for code in burst_codes:
        name, sc, h = V.TILE_BURSTS[code]
        tb_sets.append(make_set(A.transform(D[name]["lines"], 0, scale=sc, dx=0.0, dy=0.0), D[name]["brightness"], pool))
    sb_codes = sorted(V.STATION_BURSTS)
    sb_sets = [make_set(A.transform(D[V.STATION_BURSTS[b]]["lines"], 0, dx=0.0, dy=0.0),
                        D[V.STATION_BURSTS[b]]["brightness"], pool) for b in sb_codes]

    # ---- stations: 64 pod states x 4 door stages, vertical facing ------------------------
    st = D["Space station"]
    station_entries = []  # (state, line refs, line bright, wreck refs, wreck bright, eye refs, eye bright)
    for podbits in range(64):
        pods = tuple((podbits >> i) & 1 for i in range(6))
        for door in range(4):
            ls, wr, br = A.station_lines(st, pods, door, "vertical")
            state = podbits * 4 + door
            l_refs, l_b = make_set(ls, st["brightness"], pool)
            w_refs, w_b = make_set(wr, st["station"]["wreck_brightness"], pool)
            e_refs, e_b = make_set(br, 127, pool)
            station_entries.append((state, l_refs, l_b, w_refs, w_b, e_refs, e_b))

    # ---- stations: 64 pod states x 4 door stages, horizontal facing -----------------------
    station_h_entries = []  # (state, line refs, line bright, wreck refs, wreck bright, eye refs, eye bright)
    for podbits in range(64):
        pods = tuple((podbits >> i) & 1 for i in range(6))
        for door in range(4):
            ls, wr, br = A.station_lines(st, pods, door, "horizontal")
            l_refs, l_b = make_set(ls, st["brightness"], pool)
            w_refs, w_b = make_set(wr, st["station"]["wreck_brightness"], pool)
            e_refs, e_b = make_set(br, 127, pool)
            station_h_entries.append((podbits * 4 + door, l_refs, l_b, w_refs, w_b, e_refs, e_b))

    # ---- HUD ship icon: the 'HUD ship' design at hud.SHIP_SCALE, around its centre -------------
    icon = D["HUD ship"]
    ship_lines = A.transform(icon["lines"], 0, scale=icon.get("scale", 1.0) * H.SHIP_SCALE,
                             dx=0.0, dy=0.0)
    ship_refs, ship_bright = make_set(ship_lines, H.B_SHIP, pool)
    # landscape: the same design at hud.L_SHIP_SCALE (3/4)
    ship_l_lines = A.transform(icon["lines"], 0, scale=icon.get("scale", 1.0) * H.L_SHIP_SCALE,
                               dx=0.0, dy=0.0)
    ship_l_refs, ship_l_bright = make_set(ship_l_lines, H.B_SHIP, pool)

    # ---- emit ----------------------------------------------------------------------------
    out = []
    out.append("/* Generated by tools/art_to_c.py -- do not edit. */")
    out.append("#ifndef ART_TABLES_H")
    out.append("#define ART_TABLES_H")
    out.append("#include <stdint.h>")
    out.append("")
    out.append("typedef struct { uint16_t off; uint16_t n; } art_run;")
    out.append("typedef struct { const uint16_t *runs; uint8_t nruns; uint8_t bright; } art_set;")
    out.append("typedef struct { art_set lines, wreck, eye; } art_station;")
    out.append("")

    emit_array(out, "art_pool", "int16_t", pool.points, per_line=12, shared=True)
    emit_array(out, "art_edge0", "int8_t", pool.edge0, per_line=16)
    emit_array(out, "art_edge224", "int8_t", pool.edge224, per_line=16)
    out.append("const art_run art_runs[] __attribute__((weak)) = {   /* one copy: render.c and hud.c share it */")
    for off, n in pool.runs:
        out.append("    { %d, %d }," % (off, n))
    out.append("};")
    out.append("")

    for name, idxs, _ in sprite_entries:
        emit_run_refs(out, name, idxs)
    out.append("static const art_set art_sprites[%d] = {" % len(sprite_entries))
    for name, idxs, bright in sprite_entries:
        out.append("    { %s, %d, %d }," % (name, len(idxs), bright))
    out.append("};")
    out.append("")

    sprite_base_vals = [-1] * 256
    for code, base in sprite_base.items():
        sprite_base_vals[code] = base
    emit_array(out, "art_sprite_base", "int8_t", sprite_base_vals, per_line=16)
    leader_vals = [-1] * 256
    for code, base in leader_base.items():
        leader_vals[code] = base
    emit_array(out, "art_leader_base", "int8_t", leader_vals, per_line=16)
    emit_array(out, "art_leader_colour", "uint8_t", [int(c in leader_colours) for c in range(64)], per_line=16)
    flash = D["Hit flash"]
    emit_array(out, "art_flash_colour", "uint8_t", [int(c in flash["source"]["colours"]) for c in range(64)], per_line=16)
    out.append("#define ART_FLASH_BRIGHT %d" % flash["brightness"])
    out.append("")

    emit_run_refs(out, "art_mine_refs", mine_refs)
    out.append("static const art_set art_mine = { art_mine_refs, %d, %d };" % (len(mine_refs), mine_bright))
    emit_run_refs(out, "art_asteroid_refs", ast_refs)
    out.append("static const art_set art_asteroid = { art_asteroid_refs, %d, %d };" % (len(ast_refs), ast_bright))
    for k, (refs, br) in enumerate(tb_sets):
        emit_run_refs(out, "art_tile_burst_%d_refs" % k, refs)
    out.append("static const art_set art_tile_burst[%d] = {" % len(tb_sets))
    for k, (refs, br) in enumerate(tb_sets):
        out.append("    { art_tile_burst_%d_refs, %d, %d }," % (k, len(refs), br))
    out.append("};")
    idx = [-1] * 256
    for k, code in enumerate(burst_codes):
        idx[code] = k
    emit_array(out, "art_tile_burst_of", "int8_t", idx, per_line=16)      # tile code -> burst, or -1
    out.append("static const uint8_t art_tile_burst_half[%d] = { %s };" % (len(burst_codes),
               ", ".join(str(V.TILE_BURSTS[c][2]) for c in burst_codes)))
    for k, (refs, br) in enumerate(sb_sets):
        emit_run_refs(out, "art_station_burst_%d_refs" % k, refs)
    out.append("static const art_set art_station_burst[%d] = {" % len(sb_sets))
    for k, (refs, br) in enumerate(sb_sets):
        out.append("    { art_station_burst_%d_refs, %d, %d }," % (k, len(refs), br))
    out.append("};")
    sb_idx = [-1] * 256
    for k, b in enumerate(sb_codes):
        sb_idx[b] = k
    emit_array(out, "art_station_burst_of", "int8_t", sb_idx, per_line=16)   # corner code -> stage, or -1
    out.append("")

    for state, l_refs, l_b, w_refs, w_b, e_refs, e_b in station_entries:
        emit_run_refs(out, "art_station_%d_lines" % state, l_refs)
        if w_refs:
            emit_run_refs(out, "art_station_%d_wreck" % state, w_refs)
        if e_refs:
            emit_run_refs(out, "art_station_%d_eye" % state, e_refs)
    out.append("static const art_station art_stations[256] = {")
    for state, l_refs, l_b, w_refs, w_b, e_refs, e_b in station_entries:
        l = "{ art_station_%d_lines, %d, %d }" % (state, len(l_refs), l_b)
        w = ("{ art_station_%d_wreck, %d, %d }" % (state, len(w_refs), w_b)) if w_refs else \
            "{ 0, 0, %d }" % w_b
        e = ("{ art_station_%d_eye, %d, %d }" % (state, len(e_refs), e_b)) if e_refs else \
            "{ 0, 0, %d }" % e_b
        out.append("    { %s, %s, %s }," % (l, w, e))
    out.append("};")
    out.append("")

    for podbits, l_refs, l_b, w_refs, w_b, e_refs, e_b in station_h_entries:
        emit_run_refs(out, "art_station_h_%d_lines" % podbits, l_refs)
        if w_refs:
            emit_run_refs(out, "art_station_h_%d_wreck" % podbits, w_refs)
        if e_refs:
            emit_run_refs(out, "art_station_h_%d_eye" % podbits, e_refs)
    out.append("static const art_station art_stations_h[64 * 4] = {")
    for podbits, l_refs, l_b, w_refs, w_b, e_refs, e_b in station_h_entries:
        l = "{ art_station_h_%d_lines, %d, %d }" % (podbits, len(l_refs), l_b)
        w = ("{ art_station_h_%d_wreck, %d, %d }" % (podbits, len(w_refs), w_b)) if w_refs else \
            "{ 0, 0, %d }" % w_b
        e = ("{ art_station_h_%d_eye, %d, %d }" % (podbits, len(e_refs), e_b)) if e_refs else \
            "{ 0, 0, %d }" % e_b
        out.append("    { %s, %s, %s }," % (l, w, e))
    out.append("};")
    out.append("")

    emit_run_refs(out, "art_hud_ship_refs", ship_refs)
    out.append("static const art_set art_hud_ship = { art_hud_ship_refs, %d, %d };"
               % (len(ship_refs), ship_bright))
    emit_run_refs(out, "art_hud_ship_l_refs", ship_l_refs)
    out.append("static const art_set art_hud_ship_l = { art_hud_ship_l_refs, %d, %d };"
               % (len(ship_l_refs), ship_l_bright))
    out.append("")

    out.append("#define ART_BLANK %d" % V.BLANK)
    out.append("#define ART_MINE %d" % V.MINE)
    emit_array(out, "art_asteroid_codes", "uint8_t", list(V.ASTEROIDS), per_line=8)
    out.append("#define ART_ASTEROID_COUNT %d" % len(V.ASTEROIDS))
    out.append("#define ART_FRAG_LO %d" % min(V.FRAGMENTS))
    out.append("#define ART_FRAG_HI %d" % max(V.FRAGMENTS))
    out.append("static const int8_t art_vert_pods[6][2] = {")
    for pr, pc in V.VERT_PODS:
        out.append("    { %d, %d }," % (pr, pc))
    out.append("};")
    out.append("")

    # ---- station tile offsets: code -> where that code appears in the 8 x 9 block ------------
    offs = []
    off_lo = [0] * 256
    off_n = [0] * 256
    for code in sorted(V.STATION_TILE_OFFSETS):
        off_lo[code] = len(offs)
        offs.extend(V.STATION_TILE_OFFSETS[code])
        off_n[code] = len(V.STATION_TILE_OFFSETS[code])
    emit_array(out, "art_station_offs", "uint8_t", [x for pair in offs for x in pair], per_line=16)
    out.append("static const struct { uint16_t off; uint8_t n; } art_station_offsets[256] = {")
    for code in range(256):
        out.append("    { %d, %d }," % (off_lo[code], off_n[code]))
    out.append("};")
    out.append("")

    # ---- horizontal station tables, from vector_frame.py --------------------------------
    out.append("#define ART_H_ROWS %d" % V.BLOCK["horizontal"][0])
    out.append("#define ART_H_COLS %d" % V.BLOCK["horizontal"][1])
    out.append("#define ART_H_CORE_R %d" % V.CORE_CELL["horizontal"][0])
    out.append("#define ART_H_CORE_C %d" % V.CORE_CELL["horizontal"][1])
    out.append("static const uint8_t art_h_intact[ART_H_ROWS][ART_H_COLS] = {")
    for a in range(V.BLOCK["horizontal"][0]):
        out.append("    { " + ", ".join(str(V.H_INTACT.get((a, b), 0))
                                          for b in range(V.BLOCK["horizontal"][1])) + " },")
    out.append("};")
    out.append("static const int8_t art_h_pods[6][2] = {")
    for pr, pc in V.H_PODS:
        out.append("    { %d, %d }," % (pr, pc))
    out.append("};")
    out.append("")
    h_offs = []
    h_off_lo = [0] * 256
    h_off_n = [0] * 256
    for code in sorted(V.H_TILE_OFFSETS):
        h_off_lo[code] = len(h_offs)
        h_offs.extend(V.H_TILE_OFFSETS[code])
        h_off_n[code] = len(V.H_TILE_OFFSETS[code])
    emit_array(out, "art_h_station_offs", "uint8_t", [x for pair in h_offs for x in pair], per_line=16)
    out.append("static const struct { uint16_t off; uint8_t n; } art_h_station_offsets[256] = {")
    for code in range(256):
        out.append("    { %d, %d }," % (h_off_lo[code], h_off_n[code]))
    out.append("};")
    h_vote = [1 if code in set(V.H_VOTE_CODES) else 0 for code in range(256)]
    emit_array(out, "art_h_vote", "uint8_t", h_vote, per_line=16)
    h_core = [V.H_DOOR_TILES[code] + 1 if code in V.H_DOOR_TILES else 0 for code in range(256)]   # door stage + 1
    emit_array(out, "art_h_core", "uint8_t", h_core, per_line=16)
    out.append("")

    door_vals = [-1] * 256
    for code, stage in sorted(V.DOOR_TILES.items()):
        door_vals[code] = stage
    emit_array(out, "art_door_stage", "int8_t", door_vals, per_line=16)
    out.append("")
    out.append("#endif")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        fh.write("\n".join(out) + "\n")
    print("art tables -> %s (%d runs, %d points)" % (OUT, len(pool.runs), len(pool.points) // 2))


if __name__ == "__main__":
    main()
