#!/usr/bin/env python3
"""sprite_census.py -- sprite codes with no vector art (explosions, score pop-ups): counts, episodes, patterns.

    python3 tools/sprite_census.py OUT.txt RUNDIR...

Spec and output format: docs/tasks/phase1.md, Task 20. Reads the local per-frame dumps; writes nothing ROM-derived
to the repo."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vector_frame as V
out, runs = sys.argv[1], sys.argv[2:]
C, Q = {}, []
for rd in runs:
    fs = sorted((int(f[1:-5]), f) for f in os.listdir(rd) if re.fullmatch(r"f\d+\.json", f))
    open_ep = {}; prev = {}
    for fr, f in fs:
        d = json.load(open(os.path.join(rd, f)))
        for slot, s in enumerate(d["sprites"]):
            vis = s["color"] and -16 < s["y"] - 16 < 224 and -16 < s["x"] < 224
            code = s["code"] if vis else None
            if vis: C[code] = C.get(code, 0) + 1
            if code is not None and code not in V.SPRITE_FAMILY:
                if slot in open_ep: e = open_ep[slot]; e[3] = fr; (e[5][-1] != code) and e[5].append(code)
                else: open_ep[slot] = [os.path.basename(rd), slot, fr, fr, prev.get(slot), [code]]
            elif slot in open_ep: Q.append(open_ep.pop(slot))
            prev[slot] = code
    Q.extend(open_ep.values())
Q.sort(key=lambda e: (runs.index(next(r for r in runs if os.path.basename(r) == e[0])), e[2], e[1]))
P = {}
for e in Q:
    fam = V.SPRITE_FAMILY.get(e[4], "-").replace(" ", "_") if e[4] is not None else "-"
    k = (fam, ",".join(map(str, e[5]))); P[k] = P.get(k, 0) + 1
with open(out, "w") as fh:
    for c in sorted(C): fh.write(f"C {c} {C[c]}\n")
    for e in Q: fh.write(f"Q {e[0]} {e[1]} {e[2]} {e[3]} {'-' if e[4] is None else e[4]} {','.join(map(str, e[5]))}\n")
    for (fam, codes), n in sorted(P.items(), key=lambda kv: (-kv[1], kv[0][1], kv[0][0])): fh.write(f"P {n} {fam} {codes}\n")
