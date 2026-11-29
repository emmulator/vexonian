#!/usr/bin/env python3
"""chip_streams.py -- P1-1: turn a vexio trace into one transaction stream per Namco custom chip.

    python3 tools/chip_streams.py IODIR      (IODIR = prototype/out/io/<run>-a, from the vexio plugin)

Writes IODIR/chips/<chip>.txt, the form the C replay tools read (hex, one record per line):
    F <frame> <IN0> <IN1> <DSWA> <DSWB>     for EVERY frame, in order (the input ports during that frame)
    T <ctrl> <R|W> <byte> <byte> ...         a transaction of that frame, after its F line, in order
and IODIR/chips/<chip>.jsonl, one transaction per line:
    {"frame": F, "cpu": "m"|"s", "ctrl": "71", "dir": "R"|"W", "bytes": [..], "ports": {"IN0":..,"IN1":..,"DSWA":..,"DSWB":..}}
A transaction is everything between a control write that selects the chip and the next control write on the
same 06xx. Control byte (MAME namco06.cpp): bits 0-3 select devices, bit 4 = read mode, bits 5-7 = clock
divider (0 = stopped). 06xx_0 ($7000/$7100, main CPU): bit0 51xx, bit2 50xx_1, bit3 54xx. 06xx_1 ($9000/$9100,
sub CPU): bit0 50xx_2, bit1 52xx. Ports are the frame's input port values (ports.txt)."""
import json, os, sys

CHIPS = {(0, 0): "51xx", (0, 2): "50xx_1", (0, 3): "54xx", (1, 0): "50xx_2", (1, 1): "52xx"}


def main(d):
    ports = {}
    names = None
    for line in open(os.path.join(d, "ports.txt")):
        p = line.split()
        if p[0] == "#":
            names = [n.lstrip(":") for n in p[2:]]
            continue
        ports[int(p[0])] = {n: int(v, 16) for n, v in zip(names, p[1:])}
    out_dir = os.path.join(d, "chips")
    os.makedirs(out_dir, exist_ok=True)
    files = {c: open(os.path.join(out_dir, c + ".jsonl"), "w") for c in CHIPS.values()}
    cur = [None, None]          # open transaction per 06xx
    counts = {c: 0 for c in CHIPS.values()}

    def close(n):
        t = cur[n]
        if t and t["bytes"] is not None:
            for chip in t.pop("chips"):
                files[chip].write(json.dumps(t) + "\n")
                counts[chip] += 1
        cur[n] = None

    for line in open(os.path.join(d, "io.txt")):
        f, cpu, kind, addr, data, _ = line.split()
        a, v, f = int(addr, 16), int(data, 16), int(f)
        hi = a & 0xFF00
        if hi not in (0x7000, 0x7100, 0x9000, 0x9100):
            continue
        n = 0 if hi in (0x7000, 0x7100) else 1
        if hi in (0x7100, 0x9100):
            if kind != "W":
                continue
            close(n)
            if v & 0xE0 and v & 0x0F:
                chips = [CHIPS[(n, b)] for b in range(4) if v >> b & 1 and (n, b) in CHIPS]
                cur[n] = {"frame": f, "cpu": cpu, "ctrl": f"{v:02x}", "dir": "R" if v & 0x10 else "W",
                          "bytes": [], "ports": ports.get(f, {}), "chips": chips}
            continue
        t = cur[n]
        if t is None:
            continue
        if (kind == "R") == (t["dir"] == "R"):
            t["bytes"].append(v)
    close(0); close(1)
    for fh in files.values():
        fh.close()
    nframes = max(ports) + 1
    for chip in CHIPS.values():
        by_frame = {}
        for line in open(os.path.join(out_dir, chip + ".jsonl")):
            t = json.loads(line)
            by_frame.setdefault(t["frame"], []).append(t)
        with open(os.path.join(out_dir, chip + ".txt"), "w") as fh:
            for f in range(nframes):
                p = ports.get(f) or ports[max(k for k in ports if k <= f)] if any(k <= f for k in ports) else {"IN0": 255, "IN1": 255, "DSWA": 255, "DSWB": 255}
                fh.write(f"F {f} {p['IN0']:02x} {p['IN1']:02x} {p['DSWA']:02x} {p['DSWB']:02x}\n")
                for t in by_frame.get(f, []):
                    fh.write(f"T {t['ctrl']} {t['dir']} " + " ".join(f"{b:02x}" for b in t["bytes"]) + "\n")
    print(json.dumps(counts))


if __name__ == "__main__":
    main(sys.argv[1])
