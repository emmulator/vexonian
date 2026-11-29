#!/usr/bin/env python3
"""wsg.py -- JACK sound mode, part 1: Namco's 3-voice waveform sound generator (WSG) at the jack's 32 kHz.
The reference for the C port (cart/src/wsg.c).

    python3 tools/wsg.py render ROMS.zip LOG.txt OUT.wav      the log's WSG registers -> 16-bit mono 32 kHz
    python3 tools/wsg.py raw    ROMS.zip LOG.txt OUT.raw      the same samples, headerless little-endian int16
    python3 tools/wsg.py check  ROMS.zip LOG.txt MAME.wav     compare with MAME's WSG-only recording

Checked against MAME's WSG-only recording of session 2 (15,463 frames): per-frame loudness correlation 0.992 at a
lag of 1 frame; spectra (80 Hz-8 kHz, 8192-sample windows) median cosine similarity 0.82 at our pitch, ~0.6 if
our pitch were 6 % off either way. Replay (render) order: the registers logged at frame 0 are in force for the
first frame rendered; then, for every frame f = 1 .. last, one frame() call that renders with the registers in
force and then takes frame f's registers if it logged any.

Behaviour as described in MAME's namco.cpp (BSD-3-Clause) and the Pac-Man-family hardware notes; this is our own
code and our own integer output format.

  * LOG.txt is a vexsound log: `W <frame> <32 hex nibbles>` = the registers $6800-$681F at the end of an arcade
    frame (only when they changed; other line types are ignored). The registers hold from the end of the frame
    they were logged in for the whole next frame.
  * Voice v (0-2): waveform = reg[5v+5] & 7; volume = reg[5v+0x15] (0-15); 20-bit frequency = reg[5v+0x11..0x14]
    as nibbles 1-4 (<< 4, 8, 12, 16), plus reg[0x10] as nibble 0 for voice 0 only.
  * The chip runs at 96 kHz. Each tick every voice adds its frequency to a 20-bit phase (wrapping); its sample
    is WAVE[waveform][phase >> 15] (the 1D PROM, bos1-1.1d: 8 waveforms x 32 4-bit samples), centred:
    (sample - 8) * volume. A voice with volume 0 or frequency 0 still advances (frequency 0: it doesn't move).
  * Output: one sample per 3 chips ticks (96 kHz / 3 = 32 kHz): the sum over the 3 ticks and the 3 voices,
    times SCALE (24): at most 3 x 3 x 8 x 15 x 24 = 25,920, so it never clips. Phases start at 0 at frame 0.
  * An arcade frame is FRAME_SAMPLES = 528 output samples (60.606 Hz -> 528.0); the registers change between
    frames.
"""
import sys
import wave
import zipfile

SCALE = 24
TICKS = 3
FRAME_SAMPLES = 528
PROM = "bos1-1.1d"


def load_waves(romzip):
    d = zipfile.ZipFile(romzip).read(PROM)
    return [[b & 15 for b in d[w * 32:w * 32 + 32]] for w in range(8)]


def read_log(path):
    regs, last = {}, 0
    for line in open(path):
        p = line.split()
        if len(p) == 3 and p[0] == "W":
            f = int(p[1])
            regs[f] = [int(c, 16) for c in p[2]]
            last = max(last, f)
        elif len(p) == 3:
            last = max(last, int(p[1]))
    return regs, last


def voices(r):
    out = []
    for v in range(3):
        f = r[0x10] if v == 0 else 0
        for i in range(4):
            f += r[v * 5 + 0x11 + i] << (4 * (i + 1))
        out.append((f, r[v * 5 + 5] & 7, r[v * 5 + 0x15]))
    return out


class Wsg:
    def __init__(self, waves):
        self.waves = waves
        self.phase = [0, 0, 0]
        self.regs = [0] * 32

    def frame(self, regs=None):
        """FRAME_SAMPLES samples with the registers in force; then take regs (if given) for the next frame"""
        vs = voices(self.regs)
        out = []
        ph = self.phase
        for _ in range(FRAME_SAMPLES):
            acc = 0
            for _t in range(TICKS):
                for v, (f, w, vol) in enumerate(vs):
                    ph[v] = (ph[v] + f) & 0xFFFFF
                    acc += (self.waves[w][ph[v] >> 15] - 8) * vol
            out.append(acc * SCALE)
        if regs is not None:
            self.regs = list(regs)
        return out


def render(romzip, log):
    regs, last = read_log(log)
    g = Wsg(load_waves(romzip))
    g.regs = regs.get(0, [0] * 32)
    pcm = []
    for f in range(1, last + 1):
        pcm += g.frame(regs.get(f))
    return pcm


def write_wav(path, pcm, rate=32000):
    import struct
    w = wave.open(path, "w")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
    w.writeframes(struct.pack("<%dh" % len(pcm), *pcm))
    w.close()


def check(romzip, log, mame):
    """per-frame loudness (RMS) of ours vs MAME's, at the best lag; and per-frame pitch (zero crossings)"""
    import numpy as np
    ours = np.array(render(romzip, log), dtype=float)
    w = wave.open(mame)
    rate = w.getframerate()
    m = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float)
    if w.getnchannels() > 1:
        m = m.reshape(-1, w.getnchannels()).mean(axis=1)
    mf = rate / 60.606
    n = min(len(ours) // FRAME_SAMPLES, int(len(m) / mf))
    a = np.array([np.sqrt(np.mean(ours[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES] ** 2)) for i in range(n)])
    b = np.array([np.sqrt(np.mean(m[int(i * mf):int((i + 1) * mf)] ** 2)) for i in range(n)])
    best = max(range(-10, 11), key=lambda L: np.corrcoef(a[max(0, L):n + min(0, L)], b[max(0, -L):n - max(0, L)])[0, 1])
    A, B = a[max(0, best):n + min(0, best)], b[max(0, -best):n - max(0, best)]
    print(f"{n} frames; best lag {best} frames; loudness correlation {np.corrcoef(A, B)[0, 1]:.3f}")
    # pitch: zero-crossing rate per frame, on frames where both are clearly sounding
    def zc(x):
        x = x - x.mean()
        return np.count_nonzero(np.diff(np.signbit(x)))
    agree = tot = 0
    for i in range(n):
        j = i + best
        if not (0 <= j < n) or A.size == 0:
            continue
        if a[i] < 0.2 * a.max() or b[j] < 0.2 * b.max():
            continue
        za = zc(ours[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES]) / (FRAME_SAMPLES / 32000)
        zb = zc(m[int(j * mf):int((j + 1) * mf)]) / (mf / rate)
        tot += 1
        agree += abs(za - zb) <= 0.1 * max(za, zb)
    print(f"pitch (zero-crossing rate within 10 %): {agree} of {tot} sounding frames ({100.0 * agree / max(1, tot):.1f} %)")


if __name__ == "__main__":
    if sys.argv[1] == "render":
        write_wav(sys.argv[4], render(sys.argv[2], sys.argv[3]))
    elif sys.argv[1] == "raw":          # the same samples as headerless little-endian int16 (the C port's gate)
        import struct
        pcm = render(sys.argv[2], sys.argv[3])
        open(sys.argv[4], "wb").write(struct.pack("<%dh" % len(pcm), *pcm))
    elif sys.argv[1] == "check":
        check(sys.argv[2], sys.argv[3], sys.argv[4])
