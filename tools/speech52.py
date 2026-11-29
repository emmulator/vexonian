#!/usr/bin/env python3
"""speech52.py -- JACK sound mode, part 3: the 52xx speech ("Alert! Alert!", "Condition red", ...) at 32 kHz, and the
final jack mix. The reference for the C port (cart/src/speech52.c).

    python3 tools/speech52.py raw   ROMS.zip LOG.txt OUT.raw    the speech alone, headerless little-endian int16
    python3 tools/speech52.py mix   ROMS.zip LOG.txt OUT.raw    the jack's mix: wsg.py + noise54.py + speech
    python3 tools/speech52.py check ROMS.zip LOG.txt MAME.wav   compare with MAME's 52xx-only recording

The 52xx is a microcontroller with its own program (MAME emulates it from a dump we don't use; MAME's
namco52.cpp, BSD-3, describes the pins). Its sample format was worked out here from the player's romset and
checked against MAME's 52xx-only track of session 2; this is our own code:

  * The speech ROM is bos1_9.5n + bos1_10.5m + bos1_11.5k (12 KB, in that order). Bytes 0-15 hold the low bytes
    and bytes 16-31 the high bytes of 16 pointers: ptr[k] = rom[k] | rom[k + 16] << 8. Phrase k (0-based) is the
    bytes ptr[k] .. ptr[k + 1] - 1, as 4-bit samples, low nibble first, then high nibble; a sample s is the
    level s - 8 (-8..7). Bosconian has 5 phrases (ptr[0..5]; ptr[6..15] are 0). A phrase k is playable when
    k < 15 and ptr[k] < ptr[k + 1] <= len(rom).
  * The command stream: `S <frame> <byte>` lines of the vexsound log. A command c in 1..15 plays phrase c - 1
    from its start (the newest command wins, cutting the one playing); 0, and a command whose phrase isn't
    playable, change nothing.
  * (2026-11-27) The 52xx's DAC HOLDS each level until the next (a step, not a ramp), and the board filters it
    (HP, LP below). Against MAME's 52xx track, the old ramp without the filter was 3.7 dB off in third-octave
    bands (3-10 dB too much bass, the highs missing); steps + the filter are 0.5 dB off, loudness correlation 0.98.
    So the ramp described next is gone: an output sample is level i * GAIN through HP then LP.
  * Playback is 4,000 samples/s (fitted: waveform correlation 0.91 / 0.90 / 0.82 with MAME on the three phrases
    session 2 uses, none at 3,995 or 4,005), so 8 output samples at 32 kHz per speech sample. Output sample j
    (j = 0, 1, 2, ... since the phrase started) uses i = j >> 3 and t = j & 7: a = level i, b = level i + 1
    (or a for the last one); value = ((a * 8 + (b - a) * t) * GAIN) >> 3, GAIN = 2100 (measured: MAME puts
    ~0.065 of full scale per level step; the mix's full scale is ~32,800). When i reaches the phrase's length
    the phrase ends and the output is 0.
  * Frames and order as tools/wsg.py and tools/noise54.py: FRAME_SAMPLES = 528; frame 0's commands are taken
    before the first frame; then for every frame f = 1 .. last, one frame() call renders 528 samples with the
    state in force, then takes frame f's commands.
  * The final jack mix: mix = clamp(((wsg * 21) >> 5) + noise + speech, -32768, 32767), with noise the int32 output
    of tools/noise54.py (unclamped) and wsg tools/wsg.py's.
"""
import os
import sys
import zipfile

FRAME_SAMPLES = 528
GAIN = 2428     # 2100 x 1 / 0.865: with the board filter, MAME's loudness (session 2's 52xx track, 2026-11-27)


def _filter2(fc, d, kind, rate=32000):
    """MAME's calculate_filter2_coefficients (disc_flt.hxx, K. Wilkins, BSD-3): a bilinear 2nd-order filter with
    pre-warping; -> (b0, b1, b2, a1, a2) in Q28"""
    import math
    t2 = 2.0 * rate
    wc = rate * 2.0 * math.tan(math.pi * fc / rate)
    den = t2 * t2 + d * wc * t2 + wc * wc
    a1 = 2.0 * (-t2 * t2 + wc * wc) / den
    a2 = (t2 * t2 - d * wc * t2 + wc * wc) / den
    if kind == "lp":
        b0 = wc * wc / den
        b = (b0, 2 * b0, b0)
    else:
        b0 = t2 * t2 / den
        b = (b0, -2 * b0, b0)
    return tuple(round(v * (1 << 28)) for v in b + (a1, a2))


# The board's filter after the 52xx's DAC (MAME galaga_a.cpp bosco_discrete CHANL4, Derrick Renaud, BSD-3:
# "simulated in SPICE"): a 2nd-order high-pass at 80 Hz (damping 1 / 0.3) then a 2nd-order low-pass at 2,400 Hz
# (damping 1 / 0.9). Q28, 64-bit products, y = (b0 x + b1 x1 + b2 x2 - a1 y1 - a2 y2) >> 28, on values carrying 8
# extra fractional bits (x = level * GAIN << 8, out = z >> 8): without them the 80 Hz high-pass, poles this close
# to 1, parks at an offset of up to ~800 after a phrase instead of decaying (seen: -214).
HP = _filter2(80, 1 / 0.3, "hp")
LP = _filter2(2400, 1 / 0.9, "lp")
ROMS = ("bos1_9.5n", "bos1_10.5m", "bos1_11.5k")


def load_rom(romzip):
    z = zipfile.ZipFile(romzip)
    return b"".join(z.read(n) for n in ROMS)


def phrases(rom):
    ptr = [rom[k] | rom[k + 16] << 8 for k in range(16)]
    out = {}
    for k in range(15):
        if ptr[k] < ptr[k + 1] <= len(rom):
            lv = []
            for b in rom[ptr[k]:ptr[k + 1]]:
                lv += [(b & 15) - 8, (b >> 4) - 8]
            out[k] = lv
    return out


def read_log(path):
    cmds, last = {}, 0
    for line in open(path):
        p = line.split()
        if len(p) != 3:
            continue
        f = int(p[1])
        last = max(last, f)
        if p[0] == "S":
            cmds.setdefault(f, []).append(int(p[2], 16))
    return cmds, last


class Speech52:
    def __init__(self, rom):
        self.ph = phrases(rom)
        self.cur = None           # levels of the phrase playing
        self.j = 0
        self.f = [0] * 8          # HP x1 x2 y1 y2, LP x1 x2 y1 y2 -> [hx1, hx2, hy1, hy2, lx1, lx2, ly1, ly2]

    def command(self, c):
        if 1 <= c <= 15 and (c - 1) in self.ph:
            self.cur, self.j = self.ph[c - 1], 0

    def frame(self, cmds=()):
        out = []
        for _ in range(FRAME_SAMPLES):
            x = 0
            if self.cur is not None:
                i = self.j >> 3
                if i >= len(self.cur):
                    self.cur = None
                else:
                    x = (self.cur[i] * GAIN) << 8
                    self.j += 1
            f = self.f
            b0, b1, b2, a1, a2 = HP
            y = (b0 * x + b1 * f[0] + b2 * f[1] - a1 * f[2] - a2 * f[3]) >> 28
            f[1], f[0], f[3], f[2] = f[0], x, f[2], y
            b0, b1, b2, a1, a2 = LP
            z = (b0 * y + b1 * f[4] + b2 * f[5] - a1 * f[6] - a2 * f[7]) >> 28
            f[5], f[4], f[7], f[6] = f[4], y, f[6], z
            out.append(z >> 8)
        for c in cmds:
            self.command(c)
        return out


def render(romzip, log):
    cmds, last = read_log(log)
    s = Speech52(load_rom(romzip))
    for c in cmds.get(0, ()):
        s.command(c)
    pcm = []
    for f in range(1, last + 1):
        pcm += s.frame(cmds.get(f, ()))
    return pcm


def mix(romzip, log):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import noise54
    import wsg
    w, n, s = wsg.render(romzip, log), noise54.render(log), render(romzip, log)
    return [max(-32768, min(32767, ((a * 21) >> 5) + b + c)) for a, b, c in zip(w, n, s)]


def write_raw(path, pcm):
    import struct
    open(path, "wb").write(struct.pack("<%dh" % len(pcm), *[max(-32768, min(32767, v)) for v in pcm]))


def check(romzip, log, mame):
    import numpy as np
    import wave
    ours = np.array(render(romzip, log), dtype=float)
    w = wave.open(mame)
    rate = w.getframerate()
    m = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32768.0
    mf = rate / 60.606
    n = min(len(ours) // FRAME_SAMPLES, int(len(m) / mf))
    a = np.array([np.sqrt(np.mean(ours[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES] ** 2)) for i in range(n)])
    b = np.array([np.sqrt(np.mean(m[int(i * mf):int((i + 1) * mf)] ** 2)) for i in range(n)])
    lags = {L: np.corrcoef(a[max(0, L):n + min(0, L)], b[max(0, -L):n - max(0, L)])[0, 1] for L in range(-5, 6)}
    L = max(lags, key=lags.get)
    A, B = a[max(0, L):n + min(0, L)], b[max(0, -L):n - max(0, L)]
    print(f"{n} frames; best lag {L}; loudness correlation {lags[L]:.3f}; "
          f"level ours / MAME {np.dot(A, B) / np.dot(B, B):.0f} per MAME unit (the mix expects ~32,800)")


if __name__ == "__main__":
    if sys.argv[1] == "raw":
        write_raw(sys.argv[4], render(sys.argv[2], sys.argv[3]))
    elif sys.argv[1] == "mix":
        write_raw(sys.argv[4], mix(sys.argv[2], sys.argv[3]))
    elif sys.argv[1] == "check":
        check(sys.argv[2], sys.argv[3], sys.argv[4])
