#!/usr/bin/env python3
"""perfmon.py -- read the cart's perf counters over the UVMC2 USB debug monitor while it plays (P1-9 diagnostics).

    python3 tools/perfmon.py [PORT] [SECONDS]      PORT default /dev/ttyACM0 (the monitor's first port), every 2 s
    python3 tools/perfmon.py dump OUT.bin [SYMBOL] [PORT]   copy a variable's bytes (default `frame`, the decoded
                                                     arcade frame the renderer draws from) off the cart: pause first
    python3 tools/perfmon.py spikes OUT.csv [PORT]   the spike recorder (monitor builds): the last 2048 Vectrex
                                                     frames, one row each (Z80s / 54xx / 52xx / WSG / list / wait
                                                     times, CPU switches, sound command bytes), as CSV, and the
                                                     worst frames with what they had in them
    python3 tools/perfmon.py list OUT.bin [PORT]     the beam command list of the last finished frame, straight from
                                                     the kit's buffer (pause the game first: the read is slow and
                                                     must see the same list twice), with its bus cycles per VIA
                                                     register; OUT.bin is the raw 3-byte commands
    python3 tools/perfmon.py history OUTDIR [PORT]   the last 128 decoded arcade frames (monitor builds keep them in
                                                     the PSRAM at 0x15200000), oldest first, as OUTDIR/h000.bin ...

Needs a build made with `make uvm2 UVM2_USB_MONITOR=1` (and the kit's prebuilt MONITOR.BIN at the card's root).
The address of `perf` (main.c struct perf_block) comes from build_uvm2/pico/vexonian.elf, so run it against the
build that is on the card. Each line: the interval's speed (arcade frames vs the board's 60.606/s), Vectrex frames/s,
and per Vectrex frame the average/worst emulation, wait-for-beam and list-building time (ms), strokes, jack
shortfalls and the star setting. The worst values are reset after every read (written back as 0 over the monitor).
Standard library only (no pyserial).
"""
import os
import struct
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ELF = os.environ.get("PERF_ELF") or os.path.join(HERE, "..", "build_uvm2", "pico", "vexonian.elf")
NM = os.path.expanduser("~/.local/opt/arm-gnu-toolchain-15.2.rel1-x86_64-arm-none-eabi/bin/arm-none-eabi-nm")
FIELDS = ("magic vframes aframes emu_sum emu_max wait_sum wait_max list_sum list_max strokes_sum strokes_max "
          "jack_short star_mode t_now snd_sum snd_max scene_sum hud_sum star_sum").split()
MAXES = {"emu_max": 4, "wait_max": 6, "list_max": 8, "strokes_max": 10, "snd_max": 15}   # field index of each worst value


def sym(name="perf"):
    """(address, size) of a variable in the build's ELF"""
    out = subprocess.run([NM, "-S", ELF], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        p = line.split()
        if len(p) == 4 and p[3] == name:
            return int(p[0], 16), int(p[1], 16)
    sys.exit(f"no symbol {name!r} in " + ELF)


def perf_addr():
    """PERF_ADDR (hex) overrides the ELF, for a card build whose ELF is gone (find it: the block starts 'VXPF')"""
    return int(os.environ["PERF_ADDR"], 16) if os.environ.get("PERF_ADDR") else sym("perf")[0]


def dump(out, name="frame", path="/dev/ttyACM0"):
    addr, size = sym(name)
    port = Port(path)
    data = b""
    while len(data) < size:
        n = min(256, size - len(data))
        data += bytes.fromhex(port.cmd(f"r {addr + len(data):x} {n}").replace(" ", "")[:2 * n])
    open(out, "wb").write(data)
    print(f"{name}: {len(data)} bytes from {addr:#x} -> {out}")


class Port:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        a = termios.tcgetattr(self.fd)
        a[0] = a[1] = a[3] = 0                       # raw: no input/output/local processing
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        a[6][termios.VMIN], a[6][termios.VTIME] = 0, 1
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        self.buf = b""

    def cmd(self, line, timeout=2.0):
        os.write(self.fd, (line + "\r").encode())
        end = time.time() + timeout
        while time.time() < end:
            chunk = os.read(self.fd, 4096)
            if chunk:
                self.buf += chunk
            while b"\n" in self.buf:
                ln, self.buf = self.buf.split(b"\n", 1)
                ln = ln.strip().decode(errors="replace")
                if ln and not ln.startswith("!"):     # '!' lines are unasked (debug text)
                    return ln
        raise TimeoutError(line)


def history(outdir, path="/dev/ttyACM0", base=0x15200000, n_hist=128):
    size = sym("frame")[1]
    hn_addr = sym("hist_n")[0]
    port = Port(path)
    hn = struct.unpack("<I", bytes.fromhex(port.cmd(f"r {hn_addr:x} 4").replace(" ", "")[:8]))[0]
    count = min(hn, n_hist)
    os.makedirs(outdir, exist_ok=True)
    t0 = time.time()
    for j in range(count):
        slot = (hn - count + j) % n_hist
        addr, data = base + slot * size, b""
        while len(data) < size:
            n = min(256, size - len(data))
            data += bytes.fromhex(port.cmd(f"r {addr + len(data):x} {n}").replace(" ", "")[:2 * n])
        open(os.path.join(outdir, f"h{j:03d}.bin"), "wb").write(data)
    print(f"{count} frames (of {hn} written) -> {outdir} in {time.time() - t0:.1f} s")


SPIKE_FIELDS = ("vframe aframe z80_us s54_us s52_us wsg_us list_us wait_us switches strokes "
                "afr noise_n speech_n flags").split()
SPIKE_FMT = "<IIHHHHHHHHBBBB"                          # main.c struct spike_rec, 28 bytes


def spikes(out, path="/dev/ttyACM0", base=0x15140000, n_rec=2048):
    size = struct.calcsize(SPIKE_FMT)
    sn_addr = sym("spike_n")[0]
    port = Port(path)
    sn = struct.unpack("<I", bytes.fromhex(port.cmd(f"r {sn_addr:x} 4").replace(" ", "")[:8]))[0]
    count = min(sn, n_rec)
    first = (sn - count) % n_rec                     # the oldest record still there
    raw = b""
    total = n_rec * size
    while len(raw) < total:                          # the whole ring, then put it in order
        n = min(256, total - len(raw))
        raw += bytes.fromhex(port.cmd(f"r {base + len(raw):x} {n}").replace(" ", "")[:2 * n])
    rows = []
    for j in range(count):
        slot = (first + j) % n_rec
        rows.append(dict(zip(SPIKE_FIELDS, struct.unpack_from(SPIKE_FMT, raw, slot * size))))
    rows.sort(key=lambda r: r["vframe"])
    with open(out, "w") as f:
        f.write(",".join(SPIKE_FIELDS + ["emu_us"]) + "\n")
        for r in rows:
            emu = r["z80_us"] + r["s54_us"] + r["s52_us"] + r["wsg_us"]
            f.write(",".join(str(r[k]) for k in SPIKE_FIELDS) + f",{emu}\n")
    print(f"{len(rows)} Vectrex frames (of {sn} recorded) -> {out}")
    if not rows:
        return
    def emu(r): return r["z80_us"] + r["s54_us"] + r["s52_us"] + r["wsg_us"]
    def per_af(r, k): return r[k] / max(r["afr"], 1)
    hdr = "  vframe  afr   emu   z80   54xx  52xx  wsg   list  wait  switch strokes noise speech built"
    print("worst 15 by emulation (us; per Vectrex frame):")
    print(hdr)
    for r in sorted(rows, key=emu, reverse=True)[:15]:
        print(f"  {r['vframe']:6d} {r['afr']:3d} {emu(r):6d} {r['z80_us']:5d} {r['s54_us']:5d} {r['s52_us']:5d} "
              f"{r['wsg_us']:5d} {r['list_us']:5d} {r['wait_us']:5d} {r['switches']:6d} {r['strokes']:6d} "
              f"{r['noise_n']:5d} {r['speech_n']:5d}  {'P' if r['flags'] & 1 else '-'}{'F' if r['flags'] & 2 else '-'}")
    # per arcade frame, so a 2-frame catch-up does not look like a spike: averages and the top 2% against the rest
    keys = ("z80_us", "s54_us", "s52_us", "wsg_us", "switches", "noise_n", "speech_n")
    ok = [r for r in rows if r["afr"] > 0]
    ok.sort(key=lambda r: emu(r) / r["afr"])
    cut = max(1, len(ok) // 50)
    top, rest = ok[-cut:], ok[:-cut]
    print(f"per arcade frame, the top 2% ({len(top)} frames) against the rest:")
    for k in keys:
        a = sum(per_af(r, k) for r in top) / len(top)
        b = sum(per_af(r, k) for r in rest) / max(len(rest), 1)
        print(f"  {k:9s} {a:9.1f} {b:9.1f}")


VIA_REG = {0: "PORT_B mux / sample", 1: "PORT_A DAC", 2: "DDRB", 3: "DDRA", 4: "T1CL ramp scale", 5: "T1CH starts the ramp",
           6: "T1LL waits", 10: "SR brightness", 11: "ACR", 12: "PCR blank / zero"}


def beam_list(out, path="/dev/ttyACM0"):
    """the kit's uvm2_draw.c statics: s_cmds[2][capacity * 3], s_len[2], s_buf (the buffer being built)"""
    cmds_addr, cmds_size = sym("s_cmds")
    len_addr, buf_addr = sym("s_len")[0], sym("s_buf")[0]
    port = Port(path)
    u32 = lambda a, n=1: struct.unpack("<%dI" % n, bytes.fromhex(port.cmd(f"r {a:x} {4 * n}").replace(" ", "")[:8 * n]))

    def read_once(buf=0):                              # a fixed buffer: a paused game still redraws and swaps
        n = u32(len_addr, 2)[buf]
        base, data = cmds_addr + buf * (cmds_size // 2), b""
        while len(data) < n * 3:
            k = min(256, n * 3 - len(data))
            data += bytes.fromhex(port.cmd(f"r {base + len(data):x} {k}").replace(" ", "")[:2 * k])
        return buf, n, data
    for _ in range(6):                                 # the same frame is rebuilt in place while paused
        a, b = read_once(), read_once()
        if a == b:
            break
    else:
        sys.exit("the list changed between two reads: pause the game (button 2) and try again")
    buf, n, data = a
    open(out, "wb").write(data)
    cyc, cnt = {}, {}
    for i in range(n):
        v = data[3 * i] | data[3 * i + 1] << 8 | data[3 * i + 2] << 16
        reg, delay = (v >> 8) & 15, v >> 12
        cnt[reg] = cnt.get(reg, 0) + 1
        cyc[reg] = cyc.get(reg, 0) + 1 + delay
    total = sum(cyc.values())
    print(f"buffer {buf}: {n} commands, {total} bus cycles ({total / 1500.0:.1f} ms) -> {out}")
    for reg in sorted(cnt):
        print(f"  {VIA_REG.get(reg, 'register %d' % reg):24s} {cnt[reg]:6d} commands {cyc[reg]:7d} cycles")


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "list":
        return beam_list(sys.argv[2], *sys.argv[3:4])
    if len(sys.argv) > 2 and sys.argv[1] == "spikes":
        return spikes(sys.argv[2], *sys.argv[3:4])
    if len(sys.argv) > 2 and sys.argv[1] == "history":
        return history(sys.argv[2], *(sys.argv[3:4]))
    if len(sys.argv) > 2 and sys.argv[1] == "dump":
        return dump(sys.argv[2], *(sys.argv[3:5]))
    path = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 1e9
    addr = perf_addr()
    port = Port(path)
    print("monitor:", port.cmd("v"), " perf at", hex(addr))
    n = len(FIELDS) * 4
    prev, t_end = None, time.time() + secs
    print("   SPD%   vfps   emu avg/max ms   wait avg/max ms   list avg/max ms   strokes avg/max  jack_short  stars   snd avg/max ms  scene/hud/stars ms")
    while time.time() < t_end:
        hexs = port.cmd(f"r {addr:x} {n}").replace(" ", "")
        v = dict(zip(FIELDS, struct.unpack("<%dI" % len(FIELDS), bytes.fromhex(hexs[:2 * n]))))
        if v["magic"] != 0x46505856:
            sys.exit(f"bad magic {v['magic']:#x}: is the build on the card the one in build_uvm2?")
        for f, i in MAXES.items():                     # reset the worst values for the next interval
            port.cmd(f"w {addr + 4 * i:x} 00000000")
        if prev:
            dv = v["vframes"] - prev["vframes"]
            dt = (v["t_now"] - prev["t_now"]) / 1e6
            if dv > 0 and dt > 0:
                da = v["aframes"] - prev["aframes"]
                avg = lambda k: (v[k] - prev[k]) / dv / 1000.0
                print(f"{100.0 * da / (dt * 60.606):7.1f} {dv / dt:6.1f}   "
                      f"{avg('emu_sum'):6.2f} / {v['emu_max'] / 1000:5.2f}    "
                      f"{avg('wait_sum'):6.2f} / {v['wait_max'] / 1000:5.2f}    "
                      f"{avg('list_sum'):6.2f} / {v['list_max'] / 1000:5.2f}    "
                      f"{(v['strokes_sum'] - prev['strokes_sum']) / dv:6.0f} / {v['strokes_max']:4d}   "
                      f"{v['jack_short'] - prev['jack_short']:8d}      S{v['star_mode'] & 255} budget {v['star_mode'] >> 8}   "
                      f"{avg('snd_sum'):5.2f} / {v['snd_max'] / 1000:5.2f}   "
                      f"{avg('scene_sum'):4.2f} / {avg('hud_sum'):4.2f} / {avg('star_sum'):4.2f}", flush=True)
        prev = v
        time.sleep(2.0)


if __name__ == "__main__":
    main()
