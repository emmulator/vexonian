#!/usr/bin/env python3
"""warp_scan.py -- look for stations that jump across the field in frames copied off the cart.

    python3 tools/warp_scan.py DIR          DIR = tools/perfmon.py history output (h000.bin ...)

Each frame is a raw struct vex_frame (vram 4 KB, scrollx, scrolly, ...). For every frame the stations are found and
placed as the renderer does (tools/vector_frame.py: find_stations, then station_wrap on the core's screen position);
a station whose position moves more than 64 px from the nearest station of the frame before is reported, with both
frames' positions and tile counts, so the frame pair can be drawn (build/frame_svg) and compared.
"""
import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import vector_frame as vf  # noqa: E402


def stations(b):
    v = b[:0x1000]
    regs = {"scrollx": b[0x1000], "scrolly": b[0x1001]}
    out = []
    for r0, c0, door, core in vf.find_stations(v):
        x, y = vf.tile_screen((r0 + 3) % 32, (c0 + 4) % 32, regs)
        cx, cy, n = vf.station_wrap(v, r0, c0, x + 4, y + 8)
        out.append((cx, cy, n, r0, c0, core))
    return out, regs


def main(d):
    files = sorted(glob.glob(os.path.join(d, "h*.bin")))
    prev = None
    jumps = 0
    for f in files:
        b = open(f, "rb").read()
        st, regs = stations(b)
        if prev is not None:
            for s in st:
                if s[2] == 0:
                    continue
                near = min(prev[0], key=lambda p: (p[0] - s[0]) ** 2 + (p[1] - s[1]) ** 2, default=None)
                if near is None:
                    continue
                dist = ((near[0] - s[0]) ** 2 + (near[1] - s[1]) ** 2) ** 0.5
                same_anchor = [p for p in prev[0] if (p[3], p[4]) == (s[3], s[4])]
                drawn = [p for p in same_anchor if p[2] > 0 or p[5]]   # a voted station with n = 0 isn't drawn
                if drawn and abs(drawn[0][0] - s[0]) + abs(drawn[0][1] - s[1]) > 64:
                    p = drawn[0]
                    jumps += 1
                    print(f"{os.path.basename(prev[2])} -> {os.path.basename(f)}: station r0,c0 {s[3]},{s[4]} "
                          f"({'core' if s[5] else 'voted'}) moved ({p[0]},{p[1]}) n={p[2]} -> ({s[0]},{s[1]}) n={s[2]}; "
                          f"scroll {prev[1]['scrollx']},{prev[1]['scrolly']} -> {regs['scrollx']},{regs['scrolly']}")
        prev = (st, regs, f)
    print(f"{len(files)} frames, {jumps} jumps of more than 64 px")


if __name__ == "__main__":
    main(sys.argv[1])
