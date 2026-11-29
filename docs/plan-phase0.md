# Phase 0 plan: from arcade video state to vectors, on the desktop

Goal: before any cartridge code, know exactly what Bosconian puts on screen each frame, have vector
art for all of it, and have real numbers for the two budgets that decide the port (strokes per frame,
emulated CPU time). Everything runs in MAME 0.289 (flatpak) plus small tools in this repo.

## What the hardware draws (MAME 0.289 `namco/galaga.cpp`, `namco/bosco.cpp`, BSD-3-Clause)

- **Screen:** 288x224 raster, ROT0 (landscape), 60.6 Hz. Playfield is x 0-223, radar panel x 224-287
  (shown 3 px further left on the real board).
- **CPUs:** three Z80s at 3.072 MHz, same memory map, ROM differs per CPU at $0000-$3FFF. RAM at $7800-$7FFF
  and $8000-$8FFF is shared by all three.
- **Customs:** two 50xx (scoring), 51xx (inputs/coins), 52xx (speech samples), 54xx (noise), behind two
  06xx bus interfaces at $7000/$7100 and $9000/$9100. Sound: Namco WSG at $6800-$681F.
- **Video RAM $8000-$8FFF:**
  - `$8400-$87FF` playfield tile codes (32x32, 8x8 tiles), attributes at `$8C00-$8FFF`
    (bits 0-5 colour, bits 6-7 flip). The playfield scrolls: x at `$9810`, y at `$9820`, both
    **write-only** (read them with a write tap).
  - `$8000-$83FF` radar/score tile codes (8x32 used), attributes at `$8800-$8BFF`.
  - **Sprites:** only 6. Code/flip at `$83D4+2n` (code = byte>>2, bit0 flipx, bit1 flipy), x at `$83D5+2n`
    (screen x = value-2), y at `$8BD4+2n` (screen y = 240-value), colour at `$8BD5+2n` (low 6 bits).
  - **Bullets and radar dots:** 12 entries, n = 4..15: x at `$83F0+n` (+256 when bit 0 of `$9800+n` is 0),
    y at `$8BF0+n` (screen y = 251-value), shape from bits 1-3 of `$9800+n` (write-only, write tap).
- **Starfield:** a separate generator, `$9830` speed/sets, `$9840` on. The Vectrex draws its own stars.
- **Graphics ROMs:** chars `bos1_14.5d` 4 KB = 256 tiles, 2 bpp, 16 bytes each; sprites `bos1_13.5e`
  4 KB = 64 shapes, 16x16 2 bpp, 64 bytes each; dots `bos1-4.2r`. Palette PROM `bos1-6.6b`, lookup
  `bos1-5.4m`. Layouts are `charlayout_2bpp` and `spritelayout_bosco` in `galaga.cpp`.

With only 6 sprites, most moving things (enemies, asteroids, mines) are probably drawn as playfield
tiles. Task P0-4 settles which.

## Tasks

dsh gets the deterministic tools (each one deliverable, numeric gate, explicit fallback). The art and
the object catalogue are ours. Each dsh task gets its own spec in `docs/tasks/` before dispatch, with
the gate checked as reachable first.

| id | who | deliverable | gate |
|---|---|---|---|
| P0-1 | done | `prototype/mame-plugins/vexprobe`, `prototype/run-mame.sh` | reads sprite RAM and the write-only scroll registers (done 2026-11-25) |
| P0-2 | dsh | `tools/atlas.py`: chars + sprites from `roms/bosco1.zip` to labelled PNG sheets | 256 chars, 64 sprites; CRCs of input members checked; identical output on two runs |
| P0-3 | dsh | `vexdump` plugin: per-frame JSON (scroll, both tile layers, 6 sprites, 12 bullets) + a MAME snapshot of the same frames | N frames in, N JSON + N PNG out |
| P0-4 | dsh | `tools/recon.py`: redraws a frame from the dump + ROMs and diffs it with the snapshot | >= 99.5 % of playfield pixels match (stars and bullets masked) on every dumped attract frame |
| P0-5 | us | `docs/catalogue.md`: tile/sprite codes -> objects (player, enemy types, asteroids, mines, stations, spy ship, text, radar) | every code seen in a full attract cycle + one played round is named |
| P0-6 | us | vector art + a `vexdraw` plugin drawing it over MAME's picture, counting strokes | strokes per frame logged; worst case known for a busy formation round |
| P0-7 | dsh | CPU budget: three mz80 cores running the bosco1 ROMs in a host harness | microseconds per emulated frame, host and (later) on the cart |
| P0-8 | us | sound by ear: Vectrex-speaker mapping of the WSG voices vs MAME | a yes/no on SPEAKER mode quality |

P0-4 proves the memory map and the graphics decode together: if a frame can be rebuilt from the
dump, the renderer has everything it needs.

## Running

    prototype/run-mame.sh vexprobe -video none -sound none -nothrottle -seconds_to_run 40
    # -> prototype/out/vexprobe.txt, one line a second

## Results so far (2026-11-25)

- **P0-6 strokes per frame** (`tools/vector_frame.py`, the user's recorded session 2, rounds 1-3, 3,589 frames):
  total max 284, 99th percentile 245, mean 174; playfield alone max 149, mean 39; the portrait HUD is estimated at
  ~135 (mostly text), so the HUD is the first place to trim if a frame runs long.
- **P0-7a emulated CPU work** (MAME debugger instruction traces, 60 frames at session 2 frame 13100, two stations on
  screen):

  | CPU | instructions / frame | in long wait loops | real work / frame |
  |---|---|---|---|
  | main | ~5,750 | 63 % (loops near $0700-$0709) | ~2,100 |
  | sub | ~6,550 | none: it walks the object list at $0A59-$0A83 (~74 times a frame) | ~6,550 |
  | sub2 (sound) | ~4,250 | 89 % (loop at $00A6) | ~450 |

  About 16,500 Z80 instructions run per frame in total, of which about 9,100 are real work: skipping the wait loops
  (`mz80_set_idle_pc`, as Tac/Scan does) roughly halves the cost. The Namco 50xx/51xx/52xx/54xx customs come on top
  if emulated from their dumps; replacing them with C equivalents avoids that.
- **P0-7b mz80 on the cart** (`prototype/bench/mz80`, `vex_mz80bench.um2`, measured on the user's UVMC2 2026-11-25,
  2,058 frames, steady): **16.4 emulated Z80 MHz** on core 0 while core 1 draws; one full Bosconian frame (3 CPUs x
  50,688 T-states, no idle skip) takes **9.4 ms**. The workload averages 12.1 T-states per instruction (host count),
  so that is ~1.36 M Z80 instructions/s.
- **Verdict for P0-7:** Bosconian's ~16,500 instructions per arcade frame cost ~12 ms; with the wait loops skipped
  (~9,100) ~6.7 ms. Running the arcade's 60.6 frames/s inside 50 Hz Vectrex frames means 1.21 arcade frames per
  20 ms: ~8 ms with idle skipping (~15 ms without). Brute-force emulation of all three CPUs fits on core 0, with
  room left for the Namco custom replacements and building the vector list. Idle skipping is wanted, not required.
- **P0-8 sound by ear** (`prototype/mame-plugins/vexsound`, `tools/sound_map.py`, session 2, 15,854 frames): the
  WSG's 3 voices map one-to-one onto the AY's tone channels (pitch f = freq x 96 kHz / 2^20, volume to ~3 dB AY
  steps; the 8 waveforms all become squares); 54xx noise (commands A 38, B 56, C 1,110: C is ~29 frames and repeats
  every ~16) on the AY noise generator; the 27 speech phrases as 4-bit 12 kHz samples on channel C. Voices
  audible at once: 0 in 25 %, 1 in 71 %, 3 in 4 % of frames; noise had to take a sounding channel in only 9
  frames, speech in none. Weak spot: MAME's 54xx noise centres at 1.5-3 kHz, the AY's darkest noise ~5.5 kHz.
  **Verdict (user, by ear, 2026-11-25): SPEAKER mode sounds better than expected.** Keep both JACK (full original
  sound on the UVMC2 audio out) and SPEAKER (Vectrex AY) as options.
