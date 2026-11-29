#!/usr/bin/env python3
"""align_trace.py -- walk a MAME debugger trace (with "F<frame> " tracelog prefixes) against the harness's
per-instruction trace (build/mtrace.txt) from a common PC, and report where the two paths really part.

    python3 tools/align_trace.py MAME.tr build/mtrace.txt START_PC [MAX_SKIPS]

Folded loops ("loops for N") skip N of ours. A single instruction missing on one side (MAME's trace drops one
now and then around a synchronising write) is skipped up to MAX_SKIPS times (default 20) and listed."""
import re, sys

mame_path, ours_path, start = sys.argv[1], sys.argv[2], sys.argv[3].upper()
max_skips = int(sys.argv[4]) if len(sys.argv) > 4 else 20
ours = []
for l in open(ours_path):
    p = l.split()
    if p and p[0].isdigit():
        ours.append((p[2], int(p[0]), int(p[1])))
m = []
for l in open(mame_path):
    a = re.match(r"F(\d+) ([0-9A-F]{4}):\s*(.*)", l)
    if a:
        m.append(("pc", a.group(2), a.group(3).strip(), int(a.group(1))))
        continue
    b = re.search(r"loops for (\d+)", l)
    if b:
        m.append(("loop", int(b.group(1))))
mi = next(i for i, x in enumerate(m) if x[0] == "pc" and x[1] == start)
j = next(i for i, x in enumerate(ours) if x[0] == start)
skips, matched = 0, 0
k = mi
while k < len(m):
    x = m[k]
    if x[0] == "loop":
        # loop counts depend on timing (another CPU ends the wait): re-sync on the first instruction after the
        # loop, searching around where MAME's count puts it
        nxt = next((y for y in m[k + 1:] if y[0] == "pc"), None)
        guess = j + x[1]
        if nxt:
            cands = [i for i in range(max(j, guess - 3000), min(len(ours), guess + 3000)) if ours[i][0] == nxt[1]]
            if cands:
                best = min(cands, key=lambda i: abs(i - guess))
                if best != guess:
                    print(f"  loop before {nxt[1]} (F{nxt[3]}): MAME {x[1]} instructions, ours {best - j}")
                guess = best
        j = guess; k += 1; continue
    if j >= len(ours):
        print(f"our trace ends; {matched} instructions matched"); sys.exit(0)
    if ours[j][0] == x[1]:
        j += 1; k += 1; matched += 1; continue
    # one-sided skip?
    if j + 1 < len(ours) and ours[j + 1][0] == x[1] and skips < max_skips:
        print(f"  skip ours {ours[j][0]} (frame {ours[j][1]})"); skips += 1; j += 1; continue
    nxt = next((y for y in m[k + 1:k + 3] if y[0] == "pc"), None)
    if nxt and j + 1 < len(ours) and ours[j + 1][0] == nxt[1] and skips < max_skips:
        # each side drops one line: mz80 runs the instruction after EI in the same step, MAME's trace omits EI
        print(f"  skip both: ours {ours[j][0]}, MAME {x[1]} (F{x[3]})"); skips += 1; j += 1; k += 1; continue
    if nxt and nxt[1] == ours[j][0] and skips < max_skips:
        print(f"  skip MAME {x[1]} {x[2]} (F{x[3]})"); skips += 1; k += 1; continue
    # an extra instruction or two on our side (a branch taken differently that rejoins): try to rejoin
    rj = next((d for d in range(1, 6) if j + d < len(ours) and ours[j + d][0] == x[1]), None)
    if rj and skips < max_skips:
        print(f"  rejoin: ours ran {[o[0] for o in ours[j:j + rj]]} extra before MAME {x[1]} (frame {ours[j][1]})")
        skips += 1; j += rj; continue
    print(f"DIVERGE after {matched} matched: MAME F{x[3]} {x[1]} {x[2]} | ours frame {ours[j][1]} pc {ours[j][0]}")
    print("  MAME:", [(y[1], y[2]) if y[0] == "pc" else y for y in m[max(mi, k - 10):k + 5]])
    print("  ours:", [o[0] for o in ours[max(0, j - 10):j + 5]])
    sys.exit(1)
print(f"matched to the end of MAME's trace: {matched} instructions, {skips} skips")
