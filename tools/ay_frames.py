#!/usr/bin/env python3
"""ay_frames.py -- SPEAKER sound mode: the Vectrex AY's registers for every arcade frame (the reference for the C port).

    python3 tools/ay_frames.py LOG.txt OUT.txt [ROMS.zip]

LOG.txt is a vexsound log (prototype/mame-plugins/vexsound): `W <frame> <32 hex nibbles>` (the WSG registers
$6800-$681F at the end of a frame, only when they changed) and `N <frame> <byte>` (a command byte written to the
54xx noise chip in that frame). `S` (speech) lines are ignored unless ROMS.zip is given (see SPEECH below).
OUT.txt gets one line per frame 0..last frame in the log: `<frame> r0 r1 ... r10` in hex, the AY registers
R0-R10 to write at the end of that frame (R0/R1 .. R4/R5 tone periods A-C, R6 noise period, R7 mixer, R8-R10
volumes). This is the P0-8 mapping (tools/sound_map.py, judged by ear 2026-11-25), made per frame and integer:

  * WSG voice v (MAME namco.cpp: 20-bit frequency, voice 0 has the extra low nibble at $10; volume at
    $15/$1A/$1F) -> AY tone channel v. f_wsg = freq * 96000 / 2^20 Hz and the AY period is 1.5 MHz / (16 f),
    so period = 1024000 / freq, rounded half up, clamped to 1..4095.
  * Volume: WSG 0-15 is linear, the AY ~3 dB a step: VOL[v] = round(15 + 2 log2(v / 15)), at least 1.
  * A voice is audible when its volume and frequency are both non-zero. An inaudible channel gets volume 0 and
    its tone off; its period registers keep their last value.
  * 54xx noise: the command stream is parsed as sound_map.noise_events() does (high nibble 1/2/5 = play A/B/C;
    3 and 4 take 4 parameter bytes, 6 takes 5; anything else is ignored). A play command (re)starts that burst;
    the three types play at the same time, as the 54xx's three outputs do (until 2026-11-27 the newest won, so a
    shot cut off a station's explosion). Each type has a level envelope (one AY level per frame from the command's frame on)
    shaped from the P0-8 loudness measurements of MAME's noise; the noise period is 31 for all three (P0-8:
    MAME's noise centres at 1.5-3 kHz, the AY's darkest noise is ~5.5 kHz at 31).
  * While a burst plays, noise goes out on one channel instead of its tone: the first inaudible channel not yet
    taken, or if none, the quietest one left (lowest WSG volume; lowest index on a tie). Bursts take channels in
    the order A, B, C; one with no channel left is silent that frame (its envelope still runs). In P0-8's session 2 no voice
    was ever displaced this way.
  * R7: bits 0-2 tone off, bits 3-5 noise off (1 = off), bits 6-7 zero (port A stays an input: the Vectrex
    reads its buttons through it).
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import speech52 as S52   # noqa: E402

# SPEECH (2026-11-27). The 52xx's phrases are already 4-bit samples (level + 8, low nibble first) at 4,000 a second:
# exactly the kit's .vsmp format (uvm2_smp.h: u32 rate, u32 n, then n packed nibbles, 8 = silence), which the kit
# plays through channel C's volume register, written inside the drawing list. So the cart builds one .vsmp per
# phrase from the speech ROM at start-up (speech_vsmp below) and calls uvm2_smp_play on each speech command.
# While a phrase plays, channel C belongs to the kit: the mapping turns C's tone and noise off in R7, leaves R10
# alone (written "--", the cart must not write it) and puts a noise burst on A or B only. "Plays" is
# speech52.Speech52's own state: after frame f's frame() call and commands, a phrase is current
# (frame 0: after its commands alone). Without ROMS.zip nothing is reserved and the output is as before.
SPEECH_RATE = 4000


# The kit holds each .vsmp sample until the next (no interpolation), so the 52xx's 4 kHz levels came out as a
# staircase whose steps sounded scratchy (console 2026-11-27). speech_vsmp() smooths them once at load: 4x linear
# interpolation to 16 kHz (the kit's DAC rate), the board's 2,400 Hz low-pass (speech52.LP's filter at 16 kHz: MAME
# galaga_a.cpp CHANL4, BSD-3), rounded back to 4 bits around the kit's middle (8). The phrase's length is unchanged.
SMP_RATE, SMP_UP = 16000, 4
SMP_LP = S52._filter2(2400, 1 / 0.9, "lp", SMP_RATE)


def smooth_nibbles(nib):
    """4-bit levels at 4 kHz -> 4-bit levels at 16 kHz (Q12 values, Q28 coefficients, 64-bit products)"""
    b0, b1, b2, a1, a2 = SMP_LP
    x = [v - 8 for v in nib] + [0]
    x1 = x2 = y1 = y2 = 0
    out = []
    for i in range(len(nib)):
        for f in range(SMP_UP):
            v = (x[i] * (SMP_UP - f) + x[i + 1] * f) << 10
            y = (b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2) >> 28
            x2, x1, y2, y1 = x1, v, y1, y
            out.append(min(15, max(0, ((y + 2048) >> 12) + 8)))
    return out


def speech_vsmp(rom):
    """-> {phrase k: the .vsmp bytes the cart builds for it}: rate 16000 (LE u32), n = 8 * bytes (LE u32), then
    smooth_nibbles() of the phrase's levels (low nibble first, as the kit reads them) packed 2 a byte, low nibble
    first. Only playable phrases (speech52.phrases)."""
    ptr = [rom[k] | rom[k + 16] << 8 for k in range(16)]
    res = {}
    for k in S52.phrases(rom):
        raw = rom[ptr[k]:ptr[k + 1]]
        nib = []
        for byte in raw:
            nib += [byte & 15, byte >> 4]
        sm = smooth_nibbles(nib)
        res[k] = struct.pack("<II", SMP_RATE, len(sm)) + bytes(sm[i] | sm[i + 1] << 4 for i in range(0, len(sm), 2))
    return res

VOL = [0, 7, 9, 10, 11, 12, 12, 13, 13, 14, 14, 14, 14, 15, 15, 15]
NOISE_PERIOD = 31
ENVELOPE = {   # AY level per frame of the burst
    "A": [11, 13, 15] + [15] * 16 + [14] * 16 + [13] * 14 + [12] * 11,      # 60 frames
    "B": [11, 12, 13] + [13] * 8 + [14] * 8 + [13] * 28 + [12] * 13,        # 60 frames
    "C": [15, 14, 14, 13, 13, 12, 12, 11, 11, 10, 10, 10, 9, 9, 9, 8, 8, 8, 7, 7, 7, 6, 6, 6, 5, 5],   # 26 (the shot)
}
# The shot is noise alone whose period falls from a hiss to the explosions' rumble over its first ten frames, then
# a fading tail at that rumble: the arcade's shot sounds as if fired in a tunnel, and this was the player's pick
# of the candidates rendered for the console's speaker (2026-12-03). Level noise sounded like static, noise gated
# by a tone whiny and metallic. SHOT_NOISE is the noise period per frame of the shot while no explosion (A, B) is
# sounding: with one sounding the single noise generator keeps the explosions' period.
SHOT_NOISE = [3, 4, 5, 7, 8, 11, 14, 18, 24, 31] + [31] * 16


def voices(r):
    """-> [(freq, volume)] for the 3 WSG voices from the 32 register nibbles"""
    out = []
    for ch in range(3):
        f = r[0x10] if ch == 0 else 0
        for i in range(4):
            f += r[ch * 5 + 0x11 + i] << (4 * (i + 1))
        out.append((f, r[ch * 5 + 0x15]))
    return out


class AyMap:
    def __init__(self):
        self.wsg = [0] * 32
        self.skip = 0
        self.bursts = {}           # type -> frames played
        self.period = [0, 0, 0]

    def noise_byte(self, b):
        if self.skip:
            self.skip -= 1
            return
        hi = b >> 4
        if hi in (1, 2, 5):
            self.bursts["ABC"[(1, 2, 5).index(hi)]] = 0
        elif hi in (3, 4):
            self.skip = 4
        elif hi == 6:
            self.skip = 5

    def frame(self, wsg=None, noise=(), speech=False):
        """end of one arcade frame: wsg = the 32 nibbles if they changed, noise = this frame's 54xx bytes,
        speech = a phrase is playing (channel C reserved for the kit's sample DAC)"""
        if wsg is not None:
            self.wsg = list(wsg)
        for b in noise:
            self.noise_byte(b)
        vs = voices(self.wsg)
        aud = [v > 0 and f > 0 for f, v in vs]
        level = [0, 0, 0]
        mixer = 0x3F
        for ch, (f, v) in enumerate(vs):
            if aud[ch]:
                self.period[ch] = max(1, min(4095, (2 * 1024000 + f) // (2 * f)))
                level[ch] = VOL[v]
                mixer &= ~(1 << ch)
        chans = (0, 1) if speech else (0, 1, 2)
        if speech:                                   # C is the DAC: no tone, no noise, R10 not ours
            mixer |= 0x04 | 0x20
            level[2] = None
        free = list(chans)
        noise_period = NOISE_PERIOD
        boom = False
        for t in "ABC":
            if t not in self.bursts:
                continue
            i = self.bursts[t]
            env = ENVELOPE[t]
            if i < len(env):
                if t != "C":
                    boom = True
                elif not boom:
                    noise_period = SHOT_NOISE[i]
                if free:
                    quiet = [c for c in free if not aud[c]]
                    ch = quiet[0] if quiet else min(free, key=lambda c: (vs[c][1], c))
                    free.remove(ch)
                    mixer |= 1 << ch
                    mixer &= ~(1 << (3 + ch))
                    level[ch] = env[i]
                self.bursts[t] = i + 1
            else:
                del self.bursts[t]
        r = []
        for c, p in enumerate(self.period):
            r += [p & 0xFF, p >> 8]
        return r + [noise_period, mixer] + level


def main(log, out, romzip=None):
    wsg, noise, last = {}, {}, 0
    for line in open(log):
        k, f, v = line.split()
        f = int(f)
        last = max(last, f)
        if k == "W":
            wsg[f] = [int(c, 16) for c in v]
        elif k == "N":
            noise.setdefault(f, []).append(int(v, 16))
    sp = None
    if romzip:
        cmds, _ = S52.read_log(log)
        sp = S52.Speech52(S52.load_rom(romzip))
        for c in cmds.get(0, ()):
            sp.command(c)
    m = AyMap()
    with open(out, "w") as fh:
        for f in range(last + 1):
            if sp is not None and f > 0:
                sp.frame(cmds.get(f, ()))
            r = m.frame(wsg.get(f), noise.get(f, ()), sp is not None and sp.cur is not None)
            fh.write(f"{f} " + " ".join("--" if x is None else f"{x:02x}" for x in r) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
