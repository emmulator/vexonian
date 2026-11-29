#!/usr/bin/env python3
"""starfield.py -- Bosconian's starfield (the Namco 05xx chip): the reference for the C port.

    python3 tools/starfield.py replay REGS.txt OUT.txt    stars per arcade frame from a register log
    python3 tools/starfield.py check RUNDIR [N]            fit MAME snapshots (RUNDIR/snap/*.png) one by one

The behaviour follows the description of the 05xx in MAME's namco/starfield_05xx.cpp (BSD-3-Clause, R. Hildinger,
from reverse engineering a real chip) and its use in namco/bosco.cpp / galaga.cpp; this is our own code.

  * A 16-bit Fibonacci LFSR (taps 16, 13, 11, 6; seed 0x7FFF; period 65,535) steps once per pixel clock: 256 per
    line. Per frame it steps through PRE lines before the visible area, the 224 visible lines, then POST lines.
    PRE and POST depend on the vertical speed (starcontrol bits 3-5); the horizontal speed (bits 0-2) adds -4..+3
    steps to PRE. A frame of 256 lines is 65,536 steps = one full period + 1, so a frame with no extra steps
    moves the stars one pixel; the speed tables move them by whole lines (vertical) and pixels (horizontal).
  * In the visible area, a state with (s & 0xFA14) == 0x7800 is a star at that pixel (x = step % 256,
    y = step // 256, 0-223) if x < 224 and its set, bits 10 and 8 of s, is one of the two active sets
    (videolatch Q4, and Q5 | 2). Colour: 6 bits from the state (see star()).
  * Writing $9840 turns the starfield on; until then (and whenever it is off) the LFSR holds its seed and nothing
    is drawn.

Because only the 256 hit states can be stars, a frame needs no stepping: each hit state's position in the cycle is
fixed (HIT_INDEX), and a frame starting at cycle position p shows hit h at step (HIT_INDEX[h] - p) mod 65,535
when that is inside the 224 x 256 visible window. The cart does the same with a 256-entry table.

REGS.txt: one line per arcade frame, `<frame> <starcontrol> <starclr> <q4> <q5>` (decimal; starclr 1 = $9840 has
been written). OUT.txt: for every frame `F <frame>`, then one `S <x> <y> <colour>` per star in raster order.
"""
import glob
import json
import os
import sys

SEED, N = 0x7FFF, 65535
HIT_MASK, HIT_VALUE = 0xFA14, 0x7800
PRE = (22, 23, 22, 23, 19, 20, 20, 22)       # lines before the visible area, by vertical speed index
POST = (10, 10, 12, 12, 9, 9, 10, 9)          # lines after it
XADJ = (0, 1, 2, 3, -4, -3, -2, -1)           # extra steps before it, by horizontal speed index
VIS = 224 * 256                               # steps in the visible area


def step(s):
    b = (s ^ (s >> 3) ^ (s >> 5) ^ (s >> 10)) & 1
    return (s >> 1) | (b << 15)


SEQ = []
_s = SEED
for _ in range(N):
    SEQ.append(_s)
    _s = step(_s)
HITS = [(i, s) for i, s in enumerate(SEQ) if (s & HIT_MASK) == HIT_VALUE]   # (cycle position, state), 256 of them


def star(s):
    """(set, colour) of hit state s"""
    st = ((s >> 10) & 1) << 1 | ((s >> 8) & 1)
    c = ((s >> 5) & 7) | ((s << 3) & 0x18) | ((s << 2) & 0x20)
    return st, (~c) & 0x3F


class Starfield:
    def __init__(self):
        self.pos = 0          # cycle position of the LFSR (0 = the seed)
        self.on = False

    def frame(self, starcontrol, starclr, q4, q5):
        """one arcade frame -> [(x, y, colour)] in raster order"""
        if not starclr:
            self.pos, self.on = 0, False
            return []
        self.on = True
        ix, iy = starcontrol & 7, (starcontrol >> 3) & 7
        self.pos = (self.pos + PRE[iy] * 256 + XADJ[ix]) % N          # before the visible area
        sets = (q4 & 1, (q5 & 1) | 2)
        out = []
        for i, s in HITS:
            k = (i - self.pos) % N
            if k < VIS and k % 256 < 224:
                st, col = star(s)
                if st in sets:
                    out.append((k, k % 256, k // 256, col))
        self.pos = (self.pos + VIS + POST[iy] * 256) % N              # the visible area and after it
        return [(x, y, c) for _, x, y, c in sorted(out)]


def replay(regs, out):
    sf = Starfield()
    with open(out, "w") as fh:
        for line in open(regs):
            p = line.split()
            if not p:
                continue
            f, sc, clr, q4, q5 = (int(v) for v in p)
            fh.write(f"F {f}\n")
            for x, y, c in sf.frame(sc, clr, q4, q5):
                fh.write(f"S {x} {y} {c}\n")


def check(rundir, limit=None):
    """Fit every MAME snapshot on its own: the cycle position that makes the most isolated non-black playfield
    pixels stars, and how many of them it explains."""
    from PIL import Image
    fs = sorted(glob.glob(os.path.join(rundir, "f*.json")), key=lambda p: int(os.path.basename(p)[1:-5]))
    hit_pos = [i for i, _ in HITS]
    tot = expl = frames = full = 0
    for n, p in enumerate(fs[:limit]):
        d = json.load(open(p))
        im = Image.open(os.path.join(rundir, "snap", f"{n:04d}.png")).convert("RGB")
        px = im.load()
        obs = []
        for y in range(224):
            for x in range(224):
                if px[x, y] != (0, 0, 0) and all(px[x + dx, y + dy] == (0, 0, 0)
                                                 for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                                                 if (dx or dy) and 0 <= x + dx < 288 and 0 <= y + dy < 224):
                    obs.append(y * 256 + x)
        if not obs:
            continue
        votes = {}
        for k in obs:
            for h in hit_pos:
                q = (h - k) % N
                votes[q] = votes.get(q, 0) + 1
        best = max(votes.values())
        frames += 1
        tot += len(obs)
        expl += best
        full += best == len(obs)
    print(f"{frames} snapshots with stars: {expl} of {tot} isolated pixels explained by one cycle position "
          f"({100.0 * expl / max(1, tot):.2f} %); {full} snapshots fully explained")


if __name__ == "__main__":
    if sys.argv[1] == "replay":
        replay(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "check":
        check(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else None)
