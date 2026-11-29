"""Reference decoder for the gate ONLY (scripts/check_task.py). Tools must not import it.

Decodes Bosconian graphics exactly as MAME 0.289 describes them (namco/galaga.cpp:
charlayout_2bpp and spritelayout_bosco). Bit offsets count from the MSB of byte 0; the first
plane listed is the high bit of the pixel value.
"""
def bit(data, off): return (data[off >> 3] >> (7 - (off & 7))) & 1
def step(start, inc, n=4): return [start + i*inc for i in range(n)]
CHAR = dict(w=8, h=8, planes=[0, 4], x=step(64,1)+step(0,1), y=step(0,8,8), inc=128)
SPR  = dict(w=16, h=16, planes=[0, 4], x=step(64,1)+step(128,1)+step(192,1)+step(0,1), y=step(0,8,8)+step(256,8,8), inc=512)
def decode(data, L, code):
    out = []
    for yy in range(L['h']):
        row = []
        for xx in range(L['w']):
            v = 0
            for p in L['planes']:
                v = (v << 1) | bit(data, code*L['inc'] + p + L['x'][xx] + L['y'][yy])
            row.append(v)
        out.append(row)
    return out
