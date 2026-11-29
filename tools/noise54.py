#!/usr/bin/env python3
"""noise54.py -- JACK sound mode, part 2: the 54xx explosion/shot noise at the jack's 32 kHz, and the jack mix.
The reference for the C port (cart/src/noise54.c, and the mix in cart/src/main.c).

    python3 tools/noise54.py raw   LOG.txt OUT.raw                 the noise alone, headerless little-endian int16
    python3 tools/noise54.py mix   ROMS.zip LOG.txt OUT.raw        the jack's mix of tools/wsg.py and the noise
    python3 tools/noise54.py check LOG.txt MAME-noise.wav          compare with MAME's 54xx-only recording

AN APPROXIMATION, NOT AN EMULATION. The 54xx is a 4-bit microcontroller with its own program driving analog
filters; we don't emulate it. Instead each of the three bursts Bosconian plays is white noise through a filter
chain, shaped by a per-frame loudness table, all three MEASURED from MAME's 54xx-only track of session 2
(tools/sound_map.py measure_noise; scripts in the Task 24 spec):

  * The command stream: `N <frame> <byte>` lines of the vexsound log, parsed as tools/ay_frames.py does (high
    nibble 1 / 2 / 5 = play burst A / B / C; 3 and 4 take 4 parameter bytes, 6 takes 5, anything else ignored).
    A play command (re)starts that burst at step 0. The three bursts play on three channels at once (summed), so
    a shot doesn't cut off an explosion (console 2026-11-26: with one burst at a time, explosions cut off).
  * Noise: a 17-bit LFSR, seed 0x1FFFF, stepped once per output sample, s = (s >> 1) | (((s ^ (s >> 3)) & 1) << 16),
    always running; its new bit 0 gives u = +AMP (1) or -AMP (0), AMP = 8192.
  * Filter, one chain per channel, all three run on every sample (in the order A, B, C) on the same u (and
    the previous sample up, 0 at the start); integers, `>>` = arithmetic shift (floor):
        hp = (H * (hp + u - up)) >> 14;  l1 += (L * (hp - l1)) >> 14;  l2 += (L * (l1 - l2)) >> 14
    a first-order high-pass then two first-order low-passes, H and L per channel in Q14 (FILTER). Fitted to
    MAME's per-burst spectra (25 bands, 20 Hz-16 kHz, ~2.7 dB mean error): A high-pass 253 Hz / low-pass 279 Hz,
    B 278 / 302 Hz, C (the shot) 144 / 1329 Hz. (The first model, a resonant band-pass, was 4-7 dB short of bass
    and 10-15 dB too bright above 4 kHz: on the console, explosions "like splashes".) The states persist.
  * Level: sample = the sum over the three channels of (l2 * ENV[step]) >> 10 (0 for a channel not playing),
    step = frames since that burst's command; once step reaches len(ENV) that burst ends.
  * Frames and order are as tools/wsg.py: FRAME_SAMPLES = 528 per arcade frame; for every frame f = 1 .. last, one
    frame() call renders with the burst state in force, then takes frame f's command bytes (so a command logged
    in frame f sounds from the next frame rendered); then each channel that was playing and wasn't restarted by
    them advances one step (and ends when step reaches len(ENV)).
    Frame 0's commands are taken before the first frame rendered.
  * The jack mix: mix = clamp(((wsg * 21) >> 5) + noise, -32768, 32767): wsg.py's samples scaled so that both keep
    MAME's balance (MAME full scale ~ 32,800 here).

Measured against MAME's 54xx-only track of session 2 with `check`: per-frame loudness correlation 0.910 at lag 0
(0.787 with one burst at a time), level ~32,800 per MAME full-scale unit, as the mix expects (the loudness tables
are rescaled for each filter and for three channels); in the whole session's mix 18 samples clip. Band balance
vs MAME over a busy 20 s: within about +5 / -7 dB from 20 Hz to 16 kHz.
"""
import sys

AMP = 8192
FRAME_SAMPLES = 528
FILTER = {"A": (15590, 873), "B": (15514, 943), "C": (15927, 3763)}  # C's (H, L) is no longer used: SHOT below   # (H, L) in Q14, per burst type: high-pass, low-pass
# Burst C (the shot), refitted 2026-11-27 to MAME's isolated shots (session 2, 9 shots with no other burst near;
# third-octave bands 100 Hz-12.7 kHz, 9.8 dB mean error before, 1.0 after): its energy sits in resonances near 0.9,
# 1.45 and 2.9 kHz with almost no bass (the old high-pass/low-pass pair was ~25 dB too boomy and ~9 dB too dull at
# 3-4 kHz: "the original shot sound is very different", console 2026-11-27). A 40 Hz high-pass, then three
# band-passes in parallel, summed with gains; the sum has the old chain's RMS, so ENV_C and the mix are unchanged.
SHOT_H = 16256
SHOT_BP = [(339, -31541, 15707), (179, -31112, 16027), (489, -26709, 15406)]     # (b0, a1, a2) in Q14 per band-pass: y = (b0 * (x - x2) - a1 * y1 - a2 * y2) >> 14
SHOT_G = [13964, 24701, 9421]                                  # Q14 gains: c = (G0 * y0 + G1 * y1 + G2 * y2) >> 14
ENV_A = [
    3330, 8433, 13397, 12626, 11670, 13890, 13212, 13643, 13135, 13044, 13135, 14261, 15417, 15093, 13921, 13166,
    14044, 13011, 12857, 11224, 10407, 11070, 10807, 11809, 11269, 10545, 11701, 12349, 9928, 10838, 11131, 9976,
    10160, 9450, 8479, 9589, 8741, 8927, 7709, 10375, 9774, 9142, 8618, 9512, 8710, 8541, 8279, 5874, 6274, 6274,
    6322, 5905, 6984, 6398, 6475, 6444, 6444, 6414, 5782, 6105, 5535, 5104, 4455, 4903, 4687, 4780, 5273, 4501,
    4132, 4117, 3962, 4656, 3808, 4085, 3546, 3206, 3762, 3376, 3699, 3593, 3470, 3484, 3576, 3438, 3470, 3685,
    3593, 3084, 2498, 2652, 2328, 2605, 2574, 2559, 2375, 2451, 2544, 2467, 2405, 2574, 2235, 2097, 1896, 1866,
    2005, 1896, 1881, 1712
]
ENV_B = [
    3360, 5431, 7123, 5253, 5835, 8130, 7850, 8097, 7727, 8287, 8366, 9363, 10393, 10818, 10572, 9597, 10751,
    10707, 10135, 8589, 8646, 9161, 8869, 9620, 8298, 8601, 8881, 9956, 8388, 8814, 9374, 9430, 9385, 8792, 8321,
    8512, 8176, 8478, 7570, 11199, 9967, 9307, 8982, 10012, 8814, 9385, 9060, 6115, 6238, 6586, 6080, 5824, 6753,
    6563, 7156, 7078, 6653, 6540, 6058, 6697, 5925, 5297, 5018, 5219, 4928, 5320, 5611, 4793, 4055, 4110, 4256,
    5074, 4043, 4435, 3875, 3517, 4144, 3607, 3786, 3988, 3886, 3830, 3808, 3808, 3651, 3886, 3752, 3069, 2598,
    2620, 2330, 2711, 2677, 2609, 2453, 2632, 2688, 2643, 2620, 2811, 2430, 2251, 1960, 2028, 2151, 2095, 2028,
    1837, 1557, 1490, 1568, 1457, 1557, 1231, 1534, 1434, 1243, 1478, 1422, 1299, 1221, 1266, 1288, 1343, 1254,
    1153, 1378, 1321
]
ENV_C = [
    741, 961, 1085, 1078, 1068, 1078, 1084, 1067, 1017, 862, 856, 850, 850, 848, 842, 834, 740, 681, 695, 680, 682,
    663, 663, 564, 521, 561, 551, 535, 516
]
ENV = {"A": ENV_A, "B": ENV_B, "C": ENV_C}


def read_log(path):
    cmds, last = {}, 0
    for line in open(path):
        p = line.split()
        if len(p) != 3:
            continue
        f = int(p[1])
        last = max(last, f)
        if p[0] == "N":
            cmds.setdefault(f, []).append(int(p[2], 16))
    return cmds, last


class Noise54:
    """three channels, one per burst type (A, B, C), each with its own filter and loudness step; one LFSR"""
    def __init__(self):
        self.lfsr = 0x1FFFF
        self.u = 0                         # the previous noise sample (for the high-passes)
        self.hp = [0, 0, 0]
        self.l1 = [0, 0, 0]
        self.l2 = [0, 0, 0]
        self.bq = [[0, 0, 0, 0] for _ in range(3)]   # burst C's band-passes: x1, x2, y1, y2
        self.step = [None, None, None]     # None = that burst isn't playing
        self.skip = 0

    def command(self, b):
        """one command byte; the channel (0-2) it (re)started, or -1"""
        if self.skip:
            self.skip -= 1
            return -1
        hi = b >> 4
        if hi in (1, 2, 5):
            k = (1, 2, 5).index(hi)
            self.step[k] = 0
            return k
        if hi in (3, 4):
            self.skip = 4
        elif hi == 6:
            self.skip = 5
        return -1

    def frame(self, cmds=()):
        env = [ENV["ABC"[k]][self.step[k]] if self.step[k] is not None else 0 for k in range(3)]
        coef = [FILTER["ABC"[k]] for k in range(3)]
        out = []
        s, up = self.lfsr, self.u
        hp, l1, l2 = self.hp, self.l1, self.l2
        for _ in range(FRAME_SAMPLES):
            s = (s >> 1) | (((s ^ (s >> 3)) & 1) << 16)
            u = AMP if s & 1 else -AMP
            v = 0
            for k in range(2):
                H, L = coef[k]
                hp[k] = (H * (hp[k] + u - up)) >> 14
                l1[k] += (L * (hp[k] - l1[k])) >> 14
                l2[k] += (L * (l1[k] - l2[k])) >> 14
                v += (l2[k] * env[k]) >> 10
            # burst C: high-pass, then the three band-passes in parallel (state kept in l2[2] as the output)
            hp[2] = (SHOT_H * (hp[2] + u - up)) >> 14
            x = hp[2]
            c = 0
            for j in range(3):
                b0, a1, a2 = SHOT_BP[j]
                q = self.bq[j]
                y = (b0 * (x - q[1]) - a1 * q[2] - a2 * q[3]) >> 14
                q[1], q[0], q[3], q[2] = q[0], x, q[2], y
                c += SHOT_G[j] * y
            l2[2] = c >> 14
            v += (l2[2] * env[2]) >> 10
            up = u
            out.append(v)
        self.lfsr, self.u = s, up
        playing = [st is not None for st in self.step]
        started = [False, False, False]
        for b in cmds:
            k = self.command(b)
            if k >= 0:
                started[k] = True
        for k in range(3):
            if playing[k] and not started[k]:
                self.step[k] += 1
                if self.step[k] >= len(ENV["ABC"[k]]):
                    self.step[k] = None
        return out


def render(log):
    cmds, last = read_log(log)
    n = Noise54()
    for b in cmds.get(0, ()):
        n.command(b)
    pcm = []
    for f in range(1, last + 1):
        pcm += n.frame(cmds.get(f, ()))
    return pcm


def mix(romzip, log):
    sys.path.insert(0, __import__("os").path.dirname(__file__))
    import wsg
    w, n = wsg.render(romzip, log), render(log)
    return [max(-32768, min(32767, ((a * 21) >> 5) + b)) for a, b in zip(w, n)]


def write_raw(path, pcm):
    import struct
    open(path, "wb").write(struct.pack("<%dh" % len(pcm), *[max(-32768, min(32767, v)) for v in pcm]))


def check(log, mame):
    import numpy as np
    import wave
    ours = np.array(render(log), dtype=float)
    w = wave.open(mame)
    rate = w.getframerate()
    m = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32768.0   # MAME full scale = 1
    mf = rate / 60.606
    n = min(len(ours) // FRAME_SAMPLES, int(len(m) / mf))
    a = np.array([np.sqrt(np.mean(ours[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES] ** 2)) for i in range(n)])
    b = np.array([np.sqrt(np.mean(m[int(i * mf):int((i + 1) * mf)] ** 2)) for i in range(n)])
    lags = {L: np.corrcoef(a[max(0, L):n + min(0, L)], b[max(0, -L):n - max(0, L)])[0, 1] for L in range(-5, 6)}
    L = max(lags, key=lags.get)
    A, B = a[max(0, L):n + min(0, L)], b[max(0, -L):n - max(0, L)]
    k = np.dot(A, B) / np.dot(B, B)
    print(f"{n} frames; best lag {L}; loudness correlation {lags[L]:.3f}; level ours / MAME {k:.0f} per MAME unit "
          f"(the mix expects ~32,800)")


if __name__ == "__main__":
    if sys.argv[1] == "raw":
        write_raw(sys.argv[3], render(sys.argv[2]))
    elif sys.argv[1] == "mix":
        write_raw(sys.argv[4], mix(sys.argv[2], sys.argv[3]))
    elif sys.argv[1] == "check":
        check(sys.argv[2], sys.argv[3])
