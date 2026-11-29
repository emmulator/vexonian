#!/usr/bin/env python3
"""sound_map.py -- P0-8: re-voice Bosconian's sound for the Vectrex's own AY-3-8912 and render it.

    python3 tools/sound_map.py SOUNDDIR [--name session2]

Inputs in SOUNDDIR (made by the vexsound plugin replaying a recorded session, see docs/plan-phase0.md):
    NAME.txt            per-frame WSG registers (W), 54xx noise commands (N), 52xx speech commands (S)
    NAME-noise.wav      MAME's 54xx noise alone      (VEXSOUND_SOLO=noise)
    NAME-speech.wav     MAME's 52xx speech alone     (VEXSOUND_SOLO=speech)
Outputs:
    NAME-ay.wav         the whole session as the AY would play it (speaker mode)
    NAME-ay-tones.wav   the WSG voices only, as AY squares (to compare with NAME-wsg.wav)
    NAME-ay.json        the mapping's numbers: noise shapes per 54xx command, channel stealing, waveforms

THE MAPPING
  * WSG voice v -> AY tone channel v. Pitch: f = freq * 96 kHz / 2^20 (MAME namco.cpp, clock 18.432 MHz/6/32),
    AY period = 1.5 MHz / (16 f). Volume: WSG is linear 0-15, the AY is about 3 dB a step, so
    L = 15 + 2 log2(v/15). The 8 WSG waveforms all become the AY's square: the main thing lost.
  * 54xx noise -> the AY noise generator on the quietest channel for the length of the burst. Each command
    type's loudness curve and brightness are MEASURED from MAME's noise-only track, not guessed.
  * 52xx speech -> 4-bit samples at 12 kHz through one channel's volume register (the way the kit's Tac/Scan
    plays samples on the PSG), taking channel C while a phrase plays.
Output is ROM-derived (it is the game's sound): keep it under prototype/out/, which is git-ignored.
"""
import argparse, json, os, wave
import numpy as np

AY_CLOCK = 1_500_000
WSG_HZ_PER_UNIT = 96000 / 2 ** 20
FPS = 60.606
SR = 48000
SPEECH_SR = 12000
AYVOL = np.array([0.0] + [2 ** ((L - 15) / 2) for L in range(1, 16)])   # ~3 dB per step


def load_wav(path):
    w = wave.open(path)
    a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)
    a = a.reshape(-1, w.getnchannels()).mean(1)
    assert w.getframerate() == SR, path
    return a / 32768.0


def save_wav(path, x):
    x = np.clip(x, -1, 1)
    w = wave.open(path, "w")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((x * 32767).astype(np.int16).tobytes())
    w.close()


def parse_log(path):
    regs, wsg, noise, speech = None, {}, [], []
    for line in open(path):
        k, f, v = line.split()
        f = int(f)
        if k == "W":
            wsg[f] = [int(c, 16) for c in v]
        elif k == "N":
            noise.append((f, int(v, 16)))
        elif k == "S":
            speech.append((f, int(v, 16)))
    return wsg, noise, speech


def voices(r):
    """-> [(freq_units, waveform, volume)] for the 3 voices (MAME namco.cpp pacman_sound_w)"""
    out = []
    for ch in range(3):
        f = r[0x10] if ch == 0 else 0
        for i in range(4):
            f += r[ch * 5 + 0x11 + i] << (4 * (i + 1))
        out.append((f, r[ch * 5 + 0x05] & 7, r[ch * 5 + 0x15]))
    return out


def noise_events(cmds):
    """54xx byte stream -> [(frame, type)] for 'play' commands; parameter bytes are skipped"""
    ev, skip = [], 0
    for f, b in cmds:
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
    return ev


def frame_rms(x, nframes):
    spf = SR / FPS
    out = np.zeros(nframes)
    for i in range(nframes):
        a, b = int(i * spf), int((i + 1) * spf)
        if a < len(x):
            out[i] = np.sqrt(np.mean(x[a:b] ** 2)) if b > a else 0
    return out


def lfsr_bits(n=1 << 17):
    r, bits = 1, np.zeros(n, dtype=np.uint8)
    for i in range(n):
        bits[i] = r & 1
        r = (r >> 1) | (((r ^ (r >> 3)) & 1) << 16)
    return bits


NOISE_BITS = lfsr_bits()


def ay_noise_centroid(np_):
    """spectral centroid (Hz) of the AY noise generator at period np_, for matching MAME's noise"""
    rate = AY_CLOCK / (16 * np_)
    idx = (np.arange(SR) * rate / SR).astype(np.int64) % len(NOISE_BITS)
    s = NOISE_BITS[idx].astype(float) - 0.5
    return centroid(s)


def centroid(s):
    sp = np.abs(np.fft.rfft(s * np.hanning(len(s))))
    fr = np.fft.rfftfreq(len(s), 1 / SR)
    return float((sp * fr).sum() / max(sp.sum(), 1e-12))


def measure_noise(noise_wav, events, nframes, length=60):
    """per type: mean loudness curve (per frame, peak-normalised) after the command, and AY noise period.
    Each occurrence only counts up to the next 54xx command (the shot sound C repeats every ~16 frames,
    so a fixed window would measure the overlap, not the sound)."""
    env = frame_rms(noise_wav, nframes)
    spf = SR / FPS
    shapes = {}
    cents = {n: ay_noise_centroid(n) for n in range(1, 32)}
    starts = sorted(f for f, _ in events)
    nxt = {}
    for i, f in enumerate(starts):
        later = [g for g in starts[i + 1:] if g > f]
        nxt[f] = later[0] if later else nframes
    for t in "ABC":
        fs = [f for f, tt in events if tt == t and f + length < nframes]
        if not fs:
            continue
        acc, cnt = np.zeros(length), np.zeros(length)
        for f in fs:
            m = min(length, nxt[f] - f)
            acc[:m] += env[f:f + m]
            cnt[:m] += 1
        valid = cnt >= max(3, 0.1 * len(fs))
        curve = np.where(valid, acc / np.maximum(cnt, 1), 0.0)
        peak = float(curve.max())
        dur = int(np.nonzero(curve > 0.1 * peak)[0].max()) + 1
        segs = [noise_wav[int(f * spf):int((f + min(dur, nxt[f] - f)) * spf)] for f in fs[:60]]
        c = float(np.mean([centroid(s) for s in segs if len(s) > 256]))
        np_ = min(cents, key=lambda n: abs(cents[n] - c))
        shapes[t] = {"count": len(fs), "peak_rms": round(peak, 4), "frames": dur, "centroid_hz": round(c),
                     "ay_noise_period": np_, "ay_centroid_hz": round(cents[np_]),
                     "curve": [round(float(v / peak), 3) for v in curve[:dur]]}
    top = max(s["peak_rms"] for s in shapes.values())
    for s in shapes.values():
        s["level_scale"] = round(s["peak_rms"] / top, 3)
    return shapes


def to_level(a):
    """linear amplitude 0..1 -> nearest AY level"""
    if a <= 0:
        return 0
    return int(np.argmin(np.abs(AYVOL - a)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--name", default="session2")
    a = ap.parse_args()
    base = os.path.join(a.dir, a.name)
    wsg, ncmd, scmd = parse_log(base + ".txt")
    noise_wav = load_wav(base + "-noise.wav")
    speech_wav = load_wav(base + "-speech.wav")
    nframes = int(len(noise_wav) / SR * FPS)

    # WSG state per frame (forward-filled)
    state, cur = [], [0] * 32
    for f in range(nframes):
        cur = wsg.get(f, cur)
        state.append(voices(cur))

    events = noise_events(ncmd)
    shapes = measure_noise(noise_wav, events, nframes)

    # speech: active frames, and the 4-bit 12 kHz version of the phrase
    sp_env = frame_rms(speech_wav, nframes)
    sp_on = sp_env > 0.01
    sp12 = speech_wav[: len(speech_wav) // 4 * 4].reshape(-1, 4).mean(1)
    pk = np.abs(sp12).max() or 1.0
    u = np.clip(sp12 / pk * 0.5 + 0.5, 0, 1)                    # unipolar, as a volume DAC is
    lv = np.abs(AYVOL[None, :] - u[:, None]).argmin(1)           # nearest of the 16 levels
    sp_dac = np.repeat(AYVOL[lv], SR // SPEECH_SR)

    # noise schedule per frame: (type, level 0..1); a new command restarts the burst
    nz = [None] * nframes
    for f, t in events:
        if t not in shapes:
            continue
        s = shapes[t]
        for i, c in enumerate(s["curve"]):
            if f + i < nframes:
                lvl = c * s["level_scale"]
                if nz[f + i] is None or lvl >= nz[f + i][1]:
                    nz[f + i] = (t, lvl)

    spf = SR / FPS
    n_out = int(nframes * spf)
    out = np.zeros(n_out)
    tones_only = np.zeros(n_out)
    phase = [0.0, 0.0, 0.0]
    nphase = 0.0
    stolen = {"noise": 0, "speech": 0}
    audible = [0, 0, 0, 0]
    waves = {}
    t_idx = np.arange(int(spf) + 2)
    for fi in range(nframes):
        a0, a1 = int(fi * spf), int((fi + 1) * spf)
        n = a1 - a0
        vs = state[fi]
        aud = [v[2] > 0 and v[0] > 0 for v in vs]
        audible[sum(aud)] += 1
        for v in vs:
            if v[2] > 0 and v[0] > 0:
                waves[v[1]] = waves.get(v[1], 0) + 1
        # channel roles this frame
        speech_ch = 2 if sp_on[fi] else None
        noise_ch = None
        if nz[fi] is not None and nz[fi][1] > 0.02:
            cands = [c for c in range(3) if c != speech_ch]
            noise_ch = min(cands, key=lambda c: vs[c][2] if aud[c] else -1)
        for ch in range(3):
            f_units, _, vol = vs[ch]
            tone = np.zeros(n)
            if aud[ch]:
                hz = f_units * WSG_HZ_PER_UNIT
                period = max(1, min(4095, round(AY_CLOCK / (16 * hz))))
                ay_hz = AY_CLOCK / (16 * period)
                ph = phase[ch] + t_idx[:n] * ay_hz / SR
                phase[ch] = (phase[ch] + n * ay_hz / SR) % 1.0
                L = max(1, min(15, round(15 + 2 * np.log2(vol / 15))))
                tone = np.where((ph % 1.0) < 0.5, 1.0, 0.0) * AYVOL[L]
            tones_only[a0:a1] += tone
            if ch == speech_ch:
                if aud[ch]:
                    stolen["speech"] += 1
                out[a0:a1] += sp_dac[a0:a1] if a1 <= len(sp_dac) else 0
            elif ch == noise_ch:
                if aud[ch]:
                    stolen["noise"] += 1
                t, lvl = nz[fi]
                rate = AY_CLOCK / (16 * shapes[t]["ay_noise_period"])
                idx = ((nphase + t_idx[:n] * rate / SR).astype(np.int64)) % len(NOISE_BITS)
                nphase += n * rate / SR
                out[a0:a1] += NOISE_BITS[idx] * AYVOL[to_level(lvl)]
            else:
                out[a0:a1] += tone

    # AC-couple (the Vectrex's amplifier does) and match MAME's overall loudness for a fair A/B
    def finish(x, ref):
        x = x - np.convolve(x, np.ones(480) / 480, mode="same")
        g = np.sqrt(np.mean(ref ** 2)) / max(np.sqrt(np.mean(x ** 2)), 1e-9)
        return x * g
    mame = load_wav(base + "-mame.wav")
    wsg_only = load_wav(base + "-wsg.wav")
    save_wav(base + "-ay.wav", finish(out, mame))
    save_wav(base + "-ay-tones.wav", finish(tones_only, wsg_only))
    report = {
        "frames": nframes,
        "voices_audible_frames": {str(k): v for k, v in enumerate(audible)},
        "wsg_waveforms_used_frames": {str(k): v for k, v in sorted(waves.items())},
        "frames_a_voice_was_dropped": stolen,
        "speech_phrases": sum(1 for _, b in scmd if b),
        "noise_commands": {t: sum(1 for _, tt in events if tt == t) for t in "ABC"},
        "noise_shapes": shapes,
    }
    json.dump(report, open(base + "-ay.json", "w"), indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != "noise_shapes"}, indent=1))
    for t, s in shapes.items():
        print(t, {k: v for k, v in s.items() if k != "curve"})


if __name__ == "__main__":
    main()
