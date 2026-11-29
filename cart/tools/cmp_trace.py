#!/usr/bin/env python3
"""cmp_trace.py -- compare the harness's PC stream with a MAME debugger trace (P1-2 gate).

    python3 tools/cmp_trace.py MAME.tr HARNESS_PCS [N]

MAME prints each instruction as "PPPP: disassembly" and folds repeats into "(loops for K instructions)":
K more instructions ran, all inside the loop just printed. The harness prints one hex PC per line.
Reports how many instructions match before the first difference (or N reached)."""
import re, sys

mame, harn = sys.argv[1], sys.argv[2]
limit = int(sys.argv[3]) if len(sys.argv) > 3 else 10 ** 9
h = [int(l, 16) for l in open(harn) if re.fullmatch(r"[0-9A-Fa-f]{4}\n?", l)]
j, recent = 0, []
for line in open(mame):
    if j >= limit:
        break
    m = re.match(r"([0-9A-F]{4}): ", line)
    if m:
        pc = int(m.group(1), 16)
        if j >= len(h):
            print(f"harness stream ended at {j}"); sys.exit(1)
        if h[j] != pc:
            print(f"MISMATCH at instruction {j}: MAME {pc:04X}, harness {h[j]:04X}"); sys.exit(1)
        recent = (recent + [pc])[-256:]
        j += 1
        continue
    m = re.search(r"loops for (\d+) instructions", line)
    if m:
        k = int(m.group(1))
        loop = set(recent) | ({h[j]} if not recent else set())
        for i in range(k):
            if j + i >= len(h) or (recent and h[j + i] not in loop):
                print(f"MISMATCH inside a folded loop at instruction {j + i}"); sys.exit(1)
        j += k
        continue
    if "interrupted" in line:
        print(f"MAME takes an interrupt at instruction {j}: harness has none yet ({line.strip()})")
        print(f"MATCH {j}"); sys.exit(0 if j >= min(limit, 1000) else 1)
print(f"MATCH {min(j, limit)}")
