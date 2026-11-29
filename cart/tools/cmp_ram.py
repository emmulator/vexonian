#!/usr/bin/env python3
"""cmp_ram.py -- compare the harness's per-frame shared RAM with MAME's (P1-3).

    python3 tools/cmp_ram.py OURS.bin MAME_ram.bin [K]

MAME records a frame while a CPU may already be a few instructions past the boundary, so a byte that is
being written right at the boundary can differ for one frame without anything being wrong. A real
divergence persists: this reports bytes that differ for K or more consecutive frames (default 3)."""
import sys
import numpy as np

N = 0x1800
o = np.fromfile(sys.argv[1], dtype=np.uint8)
o = o[: len(o) // N * N].reshape(-1, N)
r = np.fromfile(sys.argv[2], dtype=np.uint8)
r = r[: len(r) // N * N].reshape(-1, N)[: len(o)]
o = o[: len(r)]
k = int(sys.argv[3]) if len(sys.argv) > 3 else 3
d = o != r
run = np.zeros(N, dtype=np.int32)
first = None
for f in range(len(o)):
    run = np.where(d[f], run + 1, 0)
    hit = np.nonzero(run >= k)[0]
    if len(hit) and first is None:
        first = f - k + 1
        print(f"first persistent difference starts frame {first}: {len(hit)} bytes, e.g. "
              + ", ".join(f"${0x7800 + i:04X} ours {o[f][i]:02X} mame {r[f][i]:02X}" for i in hit[:6]))
transient = int(d.any(axis=1).sum())
print(f"frames {len(o)}, frames with any difference {transient}, first persistent {first}")
