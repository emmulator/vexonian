#!/usr/bin/env python3
"""sound54.py -- the 54xx noise as the arcade makes it: the chip's own program (54xx.bin, from the player's
namco54.zip) on an MB8844 interpreter, its three 4-bit outputs through Bosconian's resistor DACs, op-amp
band-pass filters and mixers.

Our own code. The behaviour follows MAME (BSD-3-Clause): the MB88xx core (mb88xx.cpp, Ernesto Corvi), the 54xx
hookup (namco54.cpp, Aaron Giles), the 06xx chip select (namco06.cpp) and Bosconian's discrete circuit
(galaga_a.cpp, Derrick Renaud; disc_flt.hxx / disc_mth.hxx, K. Wilkins and Derrick Renaud).

    python3 tools/sound54.py raw   NAMCO54.zip LOG.txt OUT.raw     the 54xx at 32 kHz, little-endian int16 (Sound54)
    python3 tools/sound54.py check NAMCO54.zip LOG.txt MAME.wav    third-octave bands per burst type vs MAME's 54xx track

THE REFERENCE FOR THE C PORT is Sound54 / CircuitInt / MB88 (integers). `Circuit` (float) is MAME's circuit as
written, kept to derive CircuitInt's constants and to check it.

Measured 2026-11-27 against MAME's 54xx-only track of session 2 (prototype/out/sound/session2-noise.wav): mean
third-octave error per isolated burst 1.2 dB (A), 1.0 (B), 1.0 (C, the shot) -- the noise54.py model was 5.3 / 4.2
/ 2.2 -- loudness envelope correlation 0.961 (noise54: 0.911), level 0.996 of MAME's, and the power-on thump the
same (-10,537..7,041 vs MAME's -10,742..7,090).

Timing: 256,000 MB88 cycles a second (1.536 MHz / 6), so 8 per 32 kHz sample and FRAME_CYCLES = 4,224 per arcade
frame. A frame's 54xx command bytes (`N` lines, in order) go in one per 06xx transfer: byte k at the frame's cycle
k * BYTE_CYCLES sets the command latch and raises the IRQ line, which drops SELECT_CYCLES later (MAME: the 06xx's
chip select is high for half its clock). The frame's commands are not otherwise timed in the log.
"""
import math
import sys
import zipfile

CPU_HZ = 256000                 # 1.536 MHz MB8844, internally divided by 6
FRAME_CYCLES = 4224             # one arcade frame (60.606 Hz) in MB88 cycles
BYTE_CYCLES = 171               # one 06xx transfer at its 1.5 kHz clock: 256000 / 1500
SELECT_CYCLES = 85              # the chip select (the 54xx's IRQ line) is high for the first half of it
TIMER_PRESCALE = 32


class MB88:
    """MB8844: 1 KB program, 64 nibbles of RAM, 4-level stack, K / O / R ports, timer and external IRQ"""

    def __init__(self, rom):
        self.rom = rom
        self.ram = [0] * 64
        self.cmd = 0
        self.out = [0, 0, 0]       # the three 4-bit outputs: O low nibble, O high nibble, R1
        self.o = 0
        self.reset()

    def reset(self):
        self.PC = self.PA = 0
        self.SP = [0, 0, 0, 0]
        self.SI = 0
        self.A = self.X = self.Y = 0
        self.st, self.zf, self.cf, self.vf, self.sf, self.iff = 1, 0, 0, 0, 0, 0
        self.pio = 0
        self.TH = self.TL = self.TP = 0
        self.SB = 0
        self.pending = 0
        self.in_irq = False
        self.cycles = 0

    # ports (namco54.cpp): K = command high nibble, R0 = low nibble, O and R1 the outputs; unmapped reads are 0
    def read_r(self, p):
        return self.cmd & 15 if p == 0 else 0

    def write_r(self, p, v):
        if p == 1:
            self.out[2] = v & 15

    def irq_line(self, state):
        if not self.iff and state and (self.pio & 4):
            self.pending |= 4
        self.iff = 1 if state else 0

    def ea(self):
        return ((self.X << 4) + self.Y) & 63

    def fetch(self):
        return self.rom[((self.PA << 6) + self.PC) & 1023]

    def incpc(self):
        self.PC += 1
        if self.PC >= 64:
            self.PC = 0
            self.PA = (self.PA + 1) & 31

    def timer_inc(self):
        self.TL = (self.TL + 1) & 15
        if self.TL == 0:
            self.TH = (self.TH + 1) & 15
            if self.TH == 0:
                self.vf = 1
                self.pending |= 2

    def burn(self, n):
        self.cycles += n
        if self.pio & 0x80:
            self.TP += n
            while self.TP >= TIMER_PRESCALE:
                self.TP -= TIMER_PRESCALE
                self.timer_inc()
        if not self.in_irq and self.pending & self.pio:
            self.in_irq = True
            self.SP[self.SI] = ((self.PA << 6) + self.PC) | (self.cf << 15) | (self.zf << 14) | (self.st << 13)
            self.SI = (self.SI + 1) & 3
            p = self.pending & self.pio
            self.PC = 2 if p & 4 else 4 if p & 2 else 6
            self.PA = 0
            self.st = 1
            self.pending = 0
            self.burn(3)

    def step(self):
        op = self.fetch()
        self.incpc()
        oc = 1
        A, ram = self.A, self.ram
        if op >= 0xC0:                                   # jmp
            if self.st:
                self.PC = op & 0x3F
            self.st = 1
        elif op >= 0xB0:                                 # ci
            arg = (op & 15) - A
            self.cf = 1 if arg & 0x10 else 0
            arg &= 15
            self.st = 0 if arg == 0 else 1
            self.zf = self.st ^ 1
        elif op >= 0xA0:                                 # cyi
            arg = (op & 15) - self.Y
            self.cf = 1 if arg & 0x10 else 0
            arg &= 15
            self.st = 0 if arg == 0 else 1
            self.zf = self.st ^ 1
        elif op >= 0x90:                                 # li
            self.A = op & 15
            self.zf = 1 if self.A == 0 else 0
            self.st = 1
        elif op >= 0x80:                                 # ly
            self.Y = op & 15
            self.zf = 1 if self.Y == 0 else 0
            self.st = 1
        elif op >= 0x70:                                 # ai
            arg = (op & 15) + A
            self.st = 0 if arg & 0x10 else 1
            self.cf = self.st ^ 1
            self.A = arg & 15
            self.zf = 1 if self.A == 0 else 0
        elif op >= 0x60:                                 # call / jpl
            arg = self.fetch()
            self.incpc()
            oc += 1
            if self.st:
                if op < 0x68:
                    self.SP[self.SI] = (self.PA << 6) + self.PC
                    self.SI = (self.SI + 1) & 3
                self.PC = arg & 0x3F
                self.PA = ((op & 7) << 2) | (arg >> 6)
            self.st = 1
        elif op >= 0x58:                                 # lxi
            self.X = op & 7
            self.zf = 1 if self.X == 0 else 0
            self.st = 1
        elif op >= 0x54:                                 # xyd
            a = (op & 3) + 4
            arg = ram[a]
            ram[a] = self.Y & 15
            self.Y = arg
            self.zf = 1 if self.Y == 0 else 0
            self.st = 1
        elif op >= 0x50:                                 # xd
            a = op & 3
            arg = ram[a]
            ram[a] = A & 15
            self.A = arg
            self.zf = 1 if self.A == 0 else 0
            self.st = 1
        elif op >= 0x4C:                                 # tba
            self.st = 0 if A & (1 << (op & 3)) else 1
        elif op >= 0x48:                                 # tstD
            self.st = 0 if self.read_r(2) & (1 << (op & 3)) else 1
        elif op >= 0x44:                                 # rstD
            self.write_r(0, self.read_r(0) & ~(1 << (op & 3)))
            self.st = 1
        elif op >= 0x40:                                 # setD
            self.write_r(0, self.read_r(0) | (1 << (op & 3)))
            self.st = 1
        elif op >= 0x30:
            e = self.ea()
            arg = ram[e]
            if op < 0x34:                                # sbit
                ram[e] = arg | (1 << (op & 3))
                self.st = 1
            elif op < 0x38:                              # rbit
                ram[e] = arg & ~(1 << (op & 3)) & 15
                self.st = 1
            elif op < 0x3C:                              # tbit
                self.st = 0 if arg & (1 << (op & 3)) else 1
            elif op == 0x3C:                             # rti
                self.in_irq = False
                self.SI = (self.SI - 1) & 3
                v = self.SP[self.SI]
                self.PC = v & 0x3F
                self.PA = (v >> 6) & 0x1F
                self.st, self.zf, self.cf = (v >> 13) & 1, (v >> 14) & 1, (v >> 15) & 1
            elif op == 0x3D:                             # jpa
                self.PA = self.fetch() & 0x1F
                self.PC = A * 4
                oc += 1
                self.st = 1
            elif op == 0x3E:                             # en
                self.pio |= self.fetch()
                self.incpc()
                oc += 1
                self.st = 1
            else:                                        # dis
                self.pio &= ~self.fetch() & 0xFF
                self.incpc()
                oc += 1
                self.st = 1
        else:
            self._low(op)
        self.burn(oc)

    def _low(self, op):
        A, ram = self.A, self.ram
        e = self.ea()
        if op == 0x00:
            self.st = 1
        elif op == 0x01:                                 # outO through the 8-bit PLA: cf picks the nibble
            if self.cf:
                self.o = (self.o & 0x0F) | (A << 4)
                self.out[1] = A
            else:
                self.o = (self.o & 0xF0) | A
                self.out[0] = A
            self.st = 1
        elif op == 0x02:
            self.st = 1                                  # outP: not connected
        elif op == 0x03:
            self.write_r(self.Y & 3, A)
            self.st = 1
        elif op == 0x04:
            self.Y = A; self.st = 1
        elif op == 0x05:
            self.TH = A; self.st = 1
        elif op == 0x06:
            self.TL = A; self.st = 1
        elif op == 0x07:
            self.SB = A; self.st = 1
        elif op in (0x08, 0x18):                         # icy / dcy
            y = self.Y + (1 if op == 0x08 else -1)
            self.st = 0 if y & 0x10 else 1
            self.Y = y & 15
            if op == 0x08:
                self.zf = 1 if self.Y == 0 else 0
        elif op in (0x09, 0x19):                         # icm / dcm
            arg = ram[e] + (1 if op == 0x09 else -1)
            self.st = 0 if arg & 0x10 else 1
            arg &= 15
            self.zf = 1 if arg == 0 else 0
            ram[e] = arg
        elif op in (0x0A, 0x1A):                         # stic / stdc
            ram[e] = A
            y = self.Y + (1 if op == 0x0A else -1)
            self.st = 0 if y & 0x10 else 1
            self.Y = y & 15
            self.zf = 1 if self.Y == 0 else 0
        elif op == 0x0B:                                 # x
            ram[e], self.A = A, ram[e]
            self.zf = 1 if self.A == 0 else 0
            self.st = 1
        elif op == 0x0C:                                 # rol
            a = (A << 1) | self.cf
            self.st = 0 if a & 0x10 else 1
            self.cf = self.st ^ 1
            self.A = a & 15
            self.zf = 1 if self.A == 0 else 0
        elif op == 0x0D:                                 # l
            self.A = ram[e]
            self.zf = 1 if self.A == 0 else 0
            self.st = 1
        elif op == 0x0E:                                 # adc
            arg = ram[e] + A + self.cf
            self.st = 0 if arg & 0x10 else 1
            self.cf = self.st ^ 1
            self.A = arg & 15
            self.zf = 1 if self.A == 0 else 0
        elif op == 0x0F:                                 # and
            self.A = A & ram[e]
            self.zf = 1 if self.A == 0 else 0
            self.st = self.zf ^ 1
        elif op in (0x10, 0x11):                         # daa / das
            a = A + (6 if op == 0x10 else 10) if (self.cf or A > 9) else A
            self.st = 0 if a & 0x10 else 1
            self.cf = self.st ^ 1
            self.A = a & 15
        elif op == 0x12:                                 # inK
            self.A = (self.cmd >> 4) & 15
            self.zf = 1 if self.A == 0 else 0
            self.st = 1
        elif op == 0x13:                                 # inR
            self.A = self.read_r(self.Y & 3) & 15
            self.zf = 1 if self.A == 0 else 0
            self.st = 1
        elif op == 0x14:
            self.A = self.Y; self.zf = 1 if self.A == 0 else 0; self.st = 1
        elif op == 0x15:
            self.A = self.TH; self.zf = 1 if self.A == 0 else 0; self.st = 1
        elif op == 0x16:
            self.A = self.TL; self.zf = 1 if self.A == 0 else 0; self.st = 1
        elif op == 0x17:
            self.A = self.SB; self.zf = 1 if self.A == 0 else 0; self.st = 1
        elif op == 0x1B:                                 # xx
            self.X, self.A = A, self.X
            self.zf = 1 if self.A == 0 else 0
            self.st = 1
        elif op == 0x1C:                                 # ror
            a = A | (self.cf << 4)
            self.st = 0 if (a << 4) & 0x10 else 1
            self.cf = self.st ^ 1
            self.A = (a >> 1) & 15
            self.zf = 1 if self.A == 0 else 0
        elif op == 0x1D:                                 # st
            ram[e] = A; self.st = 1
        elif op == 0x1E:                                 # sbc
            arg = ram[e] - A - self.cf
            self.st = 0 if arg & 0x10 else 1
            self.cf = self.st ^ 1
            self.A = arg & 15
            self.zf = 1 if self.A == 0 else 0
        elif op == 0x1F:                                 # or
            self.A = A | ram[e]
            self.zf = 1 if self.A == 0 else 0
            self.st = self.zf ^ 1
        elif op in (0x20, 0x22):                         # setR / rstR
            p = self.Y >> 2
            arg = self.read_r(p) & 15
            b = 1 << (self.Y & 3)
            self.write_r(p, arg | b if op == 0x20 else arg & ~b)
            self.st = 1
        elif op == 0x21:
            self.cf = 1; self.st = 1
        elif op == 0x23:
            self.cf = 0; self.st = 1
        elif op == 0x24:                                 # tstr
            self.st = 0 if self.read_r(self.Y >> 2) & (1 << (self.Y & 3)) else 1
        elif op == 0x25:
            self.st = self.iff ^ 1
        elif op == 0x26:
            self.st = self.vf ^ 1; self.vf = 0
        elif op == 0x27:
            self.st = self.sf ^ 1; self.sf = 0
        elif op == 0x28:
            self.st = self.cf ^ 1
        elif op == 0x29:
            self.st = self.zf ^ 1
        elif op == 0x2A:                                 # sts
            ram[e] = self.SB; self.zf = 1 if self.SB == 0 else 0; self.st = 1
        elif op == 0x2B:                                 # ls
            self.SB = ram[e]; self.zf = 1 if self.SB == 0 else 0; self.st = 1
        elif op == 0x2C:                                 # rts
            self.SI = (self.SI - 1) & 3
            v = self.SP[self.SI]
            self.PC, self.PA = v & 0x3F, (v >> 6) & 0x1F
            self.st = 1
        elif op == 0x2D:                                 # neg
            self.A = (-A) & 15
            self.st = 0 if self.A == 0 else 1
        elif op == 0x2E:                                 # c
            arg = ram[e] - A
            self.cf = 1 if arg & 0x10 else 0
            arg &= 15
            self.st = 0 if arg == 0 else 1
            self.zf = self.st ^ 1
        elif op == 0x2F:                                 # eor
            self.A = A ^ ram[e]
            self.st = 0 if self.A == 0 else 1
            self.zf = self.st ^ 1


class Circuit:
    """Bosconian's 54xx outputs: per channel a 4-bit resistor DAC (47k/22k/10k/4.7k from 4 V) into an op-amp
    multiple-feedback band-pass, the three summed by an op-amp mixer, then the resistor mixer with VR1 and the
    output capacitor (galaga_a.cpp bosco_discrete). Float, at `rate` samples a second."""
    LADDER = (47e3, 22e3, 10e3, 4.7e3)
    VREF = 5.0 * 2.2e3 / (3.3e3 + 2.2e3)
    VP = 5.0 - 1.5                    # op-amp rail offset
    # (Rin, R3, rF, C1, C2) per channel: CHANL1 = 54XX_2, CHANL2 = 54XX_1, CHANL3 = 54XX_0
    FILT = {2: (100e3, 22e3, 220e3, 1e-9, 1e-9), 1: (47e3, 10e3, 150e3, 1e-8, 1e-8), 0: (150e3, 22e3, 470e3, 1e-8, 1e-8)}
    MIX_R = {2: 33e3, 1: 33e3, 0: 10e3}
    MIX_RF = 3.3e3

    def __init__(self, rate):
        g = [1 / r for r in self.LADDER]
        self.dac = [4.0 * sum(g[b] for b in range(4) if d >> b & 1) / sum(g) for d in range(16)]
        rdac = 1 / sum(g)
        T2 = 2.0 * rate
        self.f = {}
        for ch, (rin, r3, rf, c1, c2) in self.FILT.items():
            r1 = rdac + rin
            rt = 1 / (1 / r1 + 1 / r3)
            fc = 1 / (2 * math.pi * math.sqrt(rt * rf * c1 * c2))
            d = (c1 + c2) / math.sqrt(rf / rt * c1 * c2)
            gain = -rf / rt * c2 / (c1 + c2)
            wc = rate * 2.0 * math.tan(math.pi * fc / rate)
            den = T2 * T2 + d * wc * T2 + wc * wc
            a1 = 2.0 * (-T2 * T2 + wc * wc) / den
            a2 = (T2 * T2 - d * wc * T2 + wc * wc) / den
            b0 = d * wc * T2 / den * gain
            self.f[ch] = dict(r1=r1, rt=rt, a1=a1, a2=a2, b0=b0, b2=-b0, x1=0.0, x2=0.0, y1=0.0, y2=0.0)
        rtot = 1 / (1 / 10e3 + 1 / 10e3 + 1 / 1e3)
        self.k2 = rtot / 10e3
        self.e_amp = 1 - math.exp(-1 / rate / (100e3 * 0.1e-6))
        self.cap = 0.0

    def sample(self, out):
        i = 0.0
        for ch in (2, 1, 0):
            f = self.f[ch]
            v = (self.dac[out[ch]] - self.VREF) / f["r1"] * f["rt"]
            y = -f["a1"] * f["y1"] - f["a2"] * f["y2"] + f["b0"] * v + f["b2"] * f["x2"] + self.VREF
            f["x2"], f["x1"], f["y2"] = f["x1"], v, f["y1"]
            y = min(max(y, 0.0), self.VP)
            f["y1"] = y - self.VREF
            i += (self.VREF - y) / self.MIX_R[ch]
        v = i * self.MIX_RF * self.k2          # the second mixer: the 52xx input is not here (0 V)
        self.cap += (v - self.cap) * self.e_amp
        return (v - self.cap) * 462000


def read_cmds(log):
    cmds, last = {}, 0
    for line in open(log):
        p = line.split()
        if len(p) != 3:
            continue
        f = int(p[1])
        last = max(last, f)
        if p[0] == "N":
            cmds.setdefault(f, []).append(int(p[2], 16))
    return cmds, last


def render(rom, log, rate, frames=None):
    """float, at any rate (MAME's circuit as written): for checking only"""
    cmds, last = read_cmds(log)
    if frames:
        last = min(last, frames)
    cpu = MB88(rom)
    circ = Circuit(rate)
    pcm = []
    n = 0
    for f in range(last + 1):
        base = f * FRAME_CYCLES
        events = []
        for k, b in enumerate(cmds.get(f, ())):
            events.append((base + k * BYTE_CYCLES, b, 1))
            events.append((base + k * BYTE_CYCLES + SELECT_CYCLES, b, 0))
        ei = 0
        end = base + FRAME_CYCLES
        while cpu.cycles < end:
            while ei < len(events) and events[ei][0] <= cpu.cycles:
                t, b, s = events[ei]
                if s:
                    cpu.cmd = b
                cpu.irq_line(s)
                ei += 1
            cpu.step()
            while (n + 1) * CPU_HZ <= cpu.cycles * rate:
                pcm.append(circ.sample(cpu.out))
                n += 1
    return pcm


def load54(zipname):
    return zipfile.ZipFile(zipname).read("54xx.bin")




class CircuitInt:
    """Circuit in integers, for the cart (and the C port's exact reference). Voltages in Q16 (1 V = 65536),
    band-pass coefficients in Q28 with 64-bit products, the output capacitor in Q24. Built from Circuit's own
    values, so the two agree to rounding; LEVEL sets MAME's loudness (session 2's 54xx track)."""
    LEVEL = 1 / 1.13

    def __init__(self, rate):
        c = Circuit(rate)
        self.V = {ch: [round((c.dac[d] - c.VREF) / c.f[ch]["r1"] * c.f[ch]["rt"] * 65536) for d in range(16)]
                  for ch in (0, 1, 2)}
        self.A1 = {ch: round(c.f[ch]["a1"] * (1 << 28)) for ch in (0, 1, 2)}
        self.A2 = {ch: round(c.f[ch]["a2"] * (1 << 28)) for ch in (0, 1, 2)}
        self.B0 = {ch: round(c.f[ch]["b0"] * (1 << 28)) for ch in (0, 1, 2)}
        self.LO = round(-c.VREF * 65536)
        self.HI = round((c.VP - c.VREF) * 65536)
        # out = -(sum ydev / R_ch) * RF * k2 * 462000 * LEVEL, ydev in Q16 -> gains in Q16
        self.G = {ch: round(c.MIX_RF * c.k2 * 462000 * self.LEVEL / c.MIX_R[ch]) for ch in (0, 1, 2)}
        self.E = round(c.e_amp * (1 << 24))
        self.s = {ch: [0, 0, 0, 0] for ch in (0, 1, 2)}      # x1, x2, y1, y2
        self.cap = 0                                          # Q16 of the output

    def sample(self, out):
        acc = 0
        for ch in (2, 1, 0):
            x1, x2, y1, y2 = self.s[ch]
            v = self.V[ch][out[ch]]
            y = (-self.A1[ch] * y1 - self.A2[ch] * y2 + self.B0[ch] * (v - x2)) >> 28
            y = min(max(y, self.LO), self.HI)
            self.s[ch] = [v, x1, y, y1]
            acc -= self.G[ch] * y
        self.cap += ((acc - self.cap) * self.E) >> 24
        return (acc - self.cap) >> 16


def render_int(rom, log, frames=None):
    """the 54xx at 32 kHz in integers, exactly 528 samples per arcade frame. Frame f: its command bytes go in at
    cycle base + k * BYTE_CYCLES (k = 0, 1, ...: latch, IRQ line up; down SELECT_CYCLES later); sample s of the
    frame is taken once the CPU has run to base + 8 (s + 1) cycles (an instruction is never split: the CPU may
    run past and the next frame starts where it stopped)."""
    cmds, last = read_cmds(log)
    if frames:
        last = min(last, frames)
    s54 = Sound54(rom)
    pcm = []
    for f in range(last + 1):
        pcm += s54.frame(cmds.get(f, ()))
    return pcm


class Sound54:
    def __init__(self, rom):
        self.cpu = MB88(rom)
        self.circ = CircuitInt(32000)
        self.base = 0

    def frame(self, cmds):
        cpu, base = self.cpu, self.base
        ev = []
        for k, b in enumerate(cmds):
            ev.append((base + k * BYTE_CYCLES, b, 1))
            ev.append((base + k * BYTE_CYCLES + SELECT_CYCLES, b, 0))
        ei, out = 0, []
        for s in range(528):
            target = base + 8 * (s + 1)
            while cpu.cycles < target:
                while ei < len(ev) and ev[ei][0] <= cpu.cycles:
                    t, b, st = ev[ei]
                    if st:
                        cpu.cmd = b
                    cpu.irq_line(st)
                    ei += 1
                cpu.step()
            out.append(self.circ.sample(cpu.out))
        while ei < len(ev):                       # a 25th byte or later in one frame: delivered at once
            t, b, st = ev[ei]
            if st:
                cpu.cmd = b
            cpu.irq_line(st)
            ei += 1
        self.base = base + FRAME_CYCLES
        return out


def check(romzip, log, mame):
    import numpy as np
    import wave
    w = wave.open(mame)
    sr, ch = w.getframerate(), w.getnchannels()
    m = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float)
    if ch > 1:
        m = m.reshape(-1, ch).mean(1)
    o = np.array(render_int(load54(romzip), log), dtype=float)
    fps = 32000 / 528
    ev, skip = [], 0
    for line in open(log):
        p = line.split()
        if len(p) != 3 or p[0] != "N":
            continue
        f, b = int(p[1]), int(p[2], 16)
        if skip:
            skip -= 1
            continue
        hi = b >> 4
        if hi in (1, 2, 5):
            ev.append((f, "ABC"[(1, 2, 5).index(hi)]))
        elif hi in (3, 4):
            skip = 4
        elif hi == 6:
            skip = 5
    ev = sorted(set(ev))
    dur = {"A": 45, "B": 45, "C": 27}

    def isolated(i):
        f, t = ev[i]
        if t == "C":
            return all(not (f - 25 <= g <= f + dur[t]) for j, (g, _) in enumerate(ev) if j != i)
        return all(not (f - 60 <= g <= f + dur[t]) for j, (g, u) in enumerate(ev) if j != i and u != "C")
    cent = [100 * 2 ** (k / 3) for k in range(22)]

    def bands(x, r):
        X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
        fr = np.fft.rfftfreq(len(x), 1 / r)
        return np.array([10 * np.log10(X[(fr >= c * 2 ** (-1 / 6)) & (fr < c * 2 ** (1 / 6))].sum() + 1e-9) for c in cent])
    for t in "ABC":
        err = []
        for i, (f, u) in enumerate(ev):
            if u != t or not isolated(i):
                continue
            a = m[int((f + 2) / fps * sr):int((f + 2 + dur[t]) / fps * sr)]
            b = o[int((f + 1) / fps * 32000):int((f + 1 + dur[t]) / fps * 32000)]
            bm, bo = bands(a, sr), bands(b, 32000)
            bm -= bm.max()
            bo -= bo.max()
            k = bm > -40
            err.append(np.abs(bm - bo)[k].mean())
        print(f"burst {t}: {len(err)} isolated, third-octave error mean {np.mean(err):.1f} dB, max {np.max(err):.1f}")


if __name__ == "__main__":
    import struct
    if sys.argv[1] == "raw":
        pcm = render_int(load54(sys.argv[2]), sys.argv[3])
        open(sys.argv[4], "wb").write(struct.pack("<%dh" % len(pcm), *[max(-32768, min(32767, v)) for v in pcm]))
    elif sys.argv[1] == "check":
        check(sys.argv[2], sys.argv[3], sys.argv[4])
