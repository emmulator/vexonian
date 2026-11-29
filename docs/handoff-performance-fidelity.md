# Vexonian: performance and fidelity review (handoff)

Written 2026-11-28 from a read of the code at `3910cd4` (branch `p1-8`) and the console measurements of
2026-11-27/28. Nothing in this document has been implemented. Each item says what to change, where, what it
should gain, how to check it, and what could go wrong. Items marked **measure first** have an expected gain that
is an estimate, not a measurement.

## 0. Status on 2026-11-28 (read this first; sections 1-5 below are the review as written before it)

**JACK mode runs at 50 Hz and 100% speed at 150 MHz on the console** (monitor build `d114b53`, one image for both
sound modes): 41 s of play, 99.5-100.3% speed in every 2 s window, no jack underruns, 1 frame of 2,048 over 20 ms.
Typical frame: 11.2 ms emulation + 3.5 ms list. What got it there, in the order it was found:

| change | commit | effect measured on the console |
|---|---|---|
| panel re-zero every 16 (+ one per text row) instead of every 4 | `f0f847d` | panel 32,500 -> ~13,000 bus cycles |
| panel text cache, field text cache (kit commands replayed) | `edc3ec7`, `a2cd6cb` | list build 5.7 -> ~3.5 ms |
| jack rate matching (resampled from the ring's averaged fill) | `a5b0e2a` | ticks gone |
| exact fast-forward of 3 Z80 wait loops | `559d91b` | Z80 work -17% typical frame |
| drift calibration to 0 in `.conf/uvm2.cfg` (see below) | (card) | credit screen 56,400 -> 43,900 bus cycles |
| recovery rule at the beam's own period for long lists | `83c43e6` | credit screen 66% -> 100% speed, coin sound clean |
| 54xx circuit skipped per channel while at rest (exact) | `d114b53` | 54xx 2.20 -> 1.85 ms an arcade frame in play |
| panel rebuild waits a frame in a two-arcade-frame frame | `d114b53` | frames over 20 ms: 25-33 -> 1 in 41 s |

Things learned that are not in the code:

- **Drift calibration breaks stroke chaining.** `drift_x` / `drift_y` in the console's `.conf/uvm2.cfg` (set by
  `jukebox3.um2`'s calibration screen; the kit's current screen cannot change them, only carries them) make the kit
  add a correcting jump between strokes that would join: +16,000 bus cycles on a text screen. `uvm2_list_count`
  with the console's values predicts the console's list within 1%. jukebox3 saves to the old `config/uvm2.cfg`,
  which nothing reads once `.conf/uvm2.cfg` exists.
- **The spike recorder** (`perfmon.py spikes`, monitor builds) keeps recording while paused: read it during play.
  `perfmon.py list` reads the real beam list.
- **Speech (52xx) is cheap:** 0.26-0.33 ms an arcade frame. Not worth a voice pack for speed
  (`docs/voice-pack-proposal.md`).
- **The 54xx's program cannot be skipped while silent:** its noise generator keeps stepping. It costs 1.31 ms an
  arcade frame at rest; the interpreter is already tight.
- **Kit v1.4.19** (STAGE W/H/X/Y): needs `UVM2_NO_PITREX = 1` and `UVM2_JACK_RING_TOP` in `cart/Makefile`; the
  settings hook must call `uvm2_config_load()` or `.conf/VEXONIAN.CFG` is never read. The OPTIONS list wraps, and a
  diagonal push up from PLAY flips START IN MENU (seen twice; the kit's screen).
- **Monitor images:** gates rebuild `build_uvm2/vexonian.um2` without the monitor. Build the monitor image last and
  keep `vexonian-mon.um2/.elf`; `oncard.elf` is the ELF of what is on the card.

Open: the release image (no monitor, no status line) has not run on the console since these changes (2,472 bytes of
SRAM spare); P6 (mz80 handler scan) is the only lever left for the heaviest frames; landscape clipping at x = 224;
50xx/51xx oracles; whether the kit's modified MZ80 may be redistributed (`THIRD_PARTY_NOTICES.md`).

## 1. Where things stand

- **What it is.** Three Z80s (mz80, unmodified) emulated on core 0 of the UVMC2's RP2350 at 150 MHz; the picture
  is redrawn as vectors from the arcade's video RAM each Vectrex frame; core 1 (the kit) replays the draw list.
- **Two images today:** `vexonian.um2` (SPEAKER: sound through the Vectrex's AY) and `vexonian-jack.um2`
  (JACK: 32 kHz software sound on the cartridge's audio output). Built with
  `make -C cart uvm2 [JACK=1] [UVM2_USB_MONITOR=1]`.
- **The frame loop** is `cart/src/main.c` `main()`, from `for (;;)` (about line 678): wait for the 50 Hz tick,
  read controls, emulate the arcade cycles the clock owes (`frame_cycles()`), make the jack sound per arcade frame,
  then build the draw list (`render_scene`, `render_hud`, stars).

### Measured on the console (perfmon, monitor builds)

| Build | Redraws/s | Speed | emu per redraw | of which sound | list build | strokes |
|---|---|---|---|---|---|---|
| Speaker | 49.5 | ~99% | 10.1 ms | 0 | 5.8 ms | ~215 |
| Jack, old noise model (`noise54`) | 34-38 | 83-93% | 12.8 ms | 1.5 ms | 5.7 ms | ~200 |
| Jack, 54xx program (`sound54`, Task 34) | 17-42 | 86-94% | 14-34 ms | 3.4-8 ms | 5-7 ms | ~200 |

- One redraw at 50 Hz has 20 ms. `emu + list` must stay under about 18 ms or the frame misses its slot.
- A 50 Hz redraw owes 1.21 arcade frames (61,440 of 50,688 cycles), so per arcade frame: emulation ~8.3 ms,
  jack sound without the 54xx ~1 ms, the 54xx ~1.5 ms more (it was ~2.7 before Task 34).
- **The jack build does not fit 50 Hz even without the 54xx.** Making the 54xx faster alone cannot fix it.
- `jack_short` (jack buffer underruns) is non-zero whenever the jack build runs between 28 and 42 redraws/s.

### How to measure (use this for every item)

- `python3 cart/tools/perfmon.py [PORT] [SECONDS]` with `PERF_ELF=` pointing at the ELF of the build ON THE CARD.
  The address of `perf` changes with every build: keep the ELF next to each image you copy
  (`cart/build_uvm2/oncard.elf`, `oncard-jack.elf` hold the current ones).
- `perfmon.py history DIR` downloads the last 128 arcade frames after a pause (needs the same matching ELF).
- The monitor can poke RAM live: `Port.cmd("w ADDR HEXBYTES")`. Writing 0 to `sound54_ok` switches the jack
  build to `noise54` while it runs; that is how the middle row of the table was measured.
- Host: `python3 scripts/check_task.py N` are the gates. The ones that guard this work: 24 (speaker sound),
  25 (speech), 26 (renderer + cart_sim + image links), 28 (credits), 31 (landscape HUD), 32 (speaker speech),
  33/34 (54xx exact, all 8,164,992 samples).
- Monitor builds copy every arcade frame (4.2 KB) to PSRAM for the history (`HIST`, main.c); that time is inside
  `emu`. Non-monitor builds instead draw the `status()` line. So neither build is the release configuration:
  see P8.

## 2. Performance

Ranked by expected gain per unit of risk.

### P1. Raise the core clock: `UVM2_SYS_MHZ=300` -- NOT TO BE USED (user decision, 2026-11-28)

**Decision:** the user does not want the 300 MHz overclock for this game ("we're so close"). Do not build with
it, not even as a variant. The section stays as a record of what the lever is; the plan below assumes 150 MHz.


- **What:** the kit can run the RP2350 at 300 MHz: `make -C cart uvm2 UVM2_SYS_MHZ=300`
  (`third_party/uvmc2-starter-kit/sdk/uvm2-sdk/uvm2_bus.c`, "THE CORE CLOCK, RAISED ON REQUEST"; `uvm2.mk` line
  ~197; kit doc `docs/02-assembling-a-project.md`). It raises the core voltage to 1.30 V and keeps the bus, PSRAM
  and SD at their measured speeds.
- **Gain:** everything on core 0 scales with it. The kit's own figure: Star Wars went from 22-25 ms to ~12 ms a
  frame. Here that would put the speaker build at ~8 ms of 20 and the jack build with the 54xx at ~10-11 ms:
  both would hold 50 Hz, and 60 Hz (F1) becomes possible.
- **Risk:** 300 MHz is twice the RP2350's rated clock. The kit says "tried on one console, opt-in until a second
  agrees". Treat it as a build variant first (`vexonian-300.um2`), not the default, until it has run for a long
  session on this console without a hang (the kit's solid red LED is a hard fault).
- **Check:** perfmon on both builds; SD read at start-up (ROM load, `namco54.zip`, high scores) still works; jack
  audio pitch unchanged (the kit calibrates the jack against the Vectrex clock after the clock change);
  `TIMER_US()` is the 1 MHz timer and should not change, but confirm `SPD%` reads ~100.
- **No code change would be needed** beyond the make variable.

### P2. The recovery rule assumes 50 Hz (a bug at any other refresh)

- **Where:** `frame_cycles()` in main.c: `uint32_t one = CPU_HZ / VEX_HZ;` with `VEX_HZ` a constant 50.
- **Problem:** the rule drops owed time when "one frame's worth" would fit. At REFRESH 40 a frame legitimately
  owes 76,800 cycles, more than `one`, so the rule fires every frame and the game runs at 80% speed. At 60 it
  recovers too weakly. `RECOVER_US` (18,000) is also a 50 Hz number.
- **Fix:** take the refresh from `uvm2_setting_hz` (extern in `uvm2_config.h`; 0 means MAX: skip the rule then).
  `one = CPU_HZ / hz`, and the threshold = 90% of the frame period.
- **Check:** perfmon `SPD%` ~100 at 40, 50 and 60; pull the speaker build into the 25 redraws/s lock by pausing
  and unpausing, and see it return to the set rate.

### P3. Run the jack build at 40 Hz (until the savings below make 50 fit)

- **What:** `UVM2_HZ=40` for the jack build only (Makefile `UVM2_HZ ?= 50`), after P2.
- **Why:** per arcade frame the jack build with the 54xx costs ~10.8 ms; a 40 Hz frame owes 1.515 arcade frames
  = ~16.4 ms, plus ~5.7 ms of list = ~22 of 25 ms. It fits; 50 Hz does not.
- **Cost:** more flicker. With P1 ruled out this is the way to a full-speed jack build now; P5, P6, P8 and P9
  are the way back to 50 Hz. The target for those: `emu + list` under ~18 ms at 50 Hz with the 54xx, i.e. about
  4-5 ms saved per redraw from today's ~22.

### P4. Pump the jack more than once per redraw

- **Where:** `jack_pump()` is called once per Vectrex frame (main.c, after the emulation); `sound_jack.c` holds a
  4,096-sample ring.
- **Problem:** when a redraw takes 25-60 ms the kit's DMA buffer runs dry between pumps (`jack_short` 12-55 per
  2 s in the measurements). That is audible as warble and is independent of the average speed.
- **Fix:** also call `jack_pump()` after each arcade frame's `jack_push()` in the emulation loop, and consider
  one in `progress()` (called after every slice) guarded by a time check. Read `uvm2_jack.h` for the DMA buffer's
  size before choosing.
- **Check:** `jack_short` stays 0 at 25 redraws/s (it was forced with button 3's "all stars" setting, removed in 1.0.0).

### P5. The scheduler's hand-overs (**measure first**)

- **Where:** `machine.c` `run_until()` / `run_cpu()`; `cpus.c` `cpus_select()`.
- **Facts:** the quantum is 512 cycles, 99 quanta per arcade frame, three CPUs: up to 297 hand-overs per arcade
  frame. Each one copies the mz80 context out and in and three stack windows (464 bytes). The quantum cannot
  grow: at 1,024 the attract run stalls (plan-phase1, "Hand-overs").
- **Idea A: do not switch to a CPU that is known to be idle.** Sub2 sits in `JR $` at `$00A6` and only its NMI
  (two a frame, while latch Q2 is 0) wakes it. If its last slice ended in the idle skip and no NMI falls inside
  the next slice, `run_cpu` can advance `mach.clk[CPU_SUB2]` without `cpus_select`. That removes about a third
  of the hand-overs. The main CPU's idle loop at `$3139` (`CP (HL); JR Z` on `$807C`) can be treated the same way
  only if the byte it compares is checked first: more delicate, do sub2 alone first.
- **Idea B: copy fewer stack-window bytes.** A window only needs copying if the outgoing CPU wrote it. Measure
  how often each window changes per slice (host) before designing anything.
- **Measure first:** add counters in a host build (`cart/tools/host_run.c`, `MACHINE_TRACE`): slices per CPU that
  end in the idle skip, and bytes copied. On the console, time `cpus_select` over a second with `TIMER_US()`.
- **Gate:** the existing identity checks (`host_run` with `IDLE=`, shared RAM byte-identical over the attract
  recording and session 2; gate 26's cart_sim).

### P6. mz80's handler scan for ROM reads (**measure first**)

- **Where:** `bosco_reads[]` / `bosco_writes[]` in machine.c. mz80 walks the table linearly on every data read
  and write that is not through the stack; an address with no entry falls through to `z80Base[]` only after the
  whole table (9 entries) has been compared.
- **Problem:** data reads from ROM (`$0000-$3FFF`: tables, strings) and from each CPU's private areas pay the
  full scan. Shared RAM is first and pays 1-4 compares.
- **Fix:** each CPU already has its own context (`cpu_ctx[i].z80MemRead`): give each its own read table whose
  first entries are the shared-RAM ranges and a direct `{ 0x0000, 0x3FFF, 0, cpu_mem[i] }` ROM range. Order the
  entries by measured frequency.
- **Measure first:** count reads per table entry and per "fell through" in a host build over session 2.
- **Rule:** mz80 itself must not be modified (project constraint). Tables are ours.

### P7. The draw list: split the measurement, then cut passes (**measure first**)

- **Facts:** `list` is 5-7 ms for ~200 strokes. `render.c` walks the 1,024-cell tilemap about 12 times a frame
  (`for (i = 0; i < 1024; i++)` at lines 234-453: asteroids/mines, explosions, four station passes, votes), and
  `hud.c` twice more. The rest is the kit's `v_directDraw32`, about 25 µs a stroke.
- **Measure first:** add two perf fields (time in `render_scene` + `render_hud` with a stroke callback that does
  nothing, against the full time) to see how much is ours. If the scans are under 1 ms, leave them.
- **If they matter:** one pass that buckets the interesting cells (station tiles, burst tiles, mines) into small
  lists, then the existing logic over the lists. Gate 26 compares every stroke with the Python reference, so the
  order of emitted strokes must not change.

### P8. Release builds still carry diagnostics

- `status()` (main.c ~516) draws an `EMU ... MAX ... SPD` line every frame in non-monitor builds: 88 strokes, about
  40% more beam time than the game itself needs. Monitor builds skip it but pay the `HIST` copy.
- **Fix:** a release configuration with neither (keep `perf` and the monitor behind `UVM2_USB_MONITOR`, put
  `status()` behind a debug flag). This is already on the list as "drop diagnostics before merging to main".
- **Gain:** ~88 strokes of beam and ~2 ms of list build per frame in the builds players would get.

### P9. Jack sound: remaining cost

- `sound54` after Task 34: the MB8844 interpreter keeps its registers in locals; the cart's `mb88_run` still has
  101 stack references at -O3 (the M33 runs out of registers). Options, all exact, gate 34 unchanged:
  - fold `st`, `zf`, `cf` into one flags word (three fewer live variables);
  - pre-decode the 1 KB program at load into (handler index, operand) so the dispatch is one table jump (needs
    2 KB of RAM: see P10);
  - skip the `n < max` test by sizing runs so the log cannot overflow.
- `circuitint_sample`, `speech52_frame`: 64-bit biquads at 32 kHz. Check the cart's disassembly for
  `__aeabi_lmul`; if present, restructure so every product is int32 x int32 -> int64 (`smull`). Exactness gates
  25 and 33 stay as they are.
- `wsg_frame`: 3 voices x 3 ticks x 528 samples; skip voices whose volume or frequency is 0 (most frames have
  silent voices). Gate 24's jack comparison must still pass.
- `speech52_frame` runs both filters over 528 samples even when no phrase is playing and the filter state has
  decayed to exactly 0: return early then (exact).
- With P1 ruled out, this is part of getting the jack build back to 50 Hz.

### P10. RAM is full (blocks the single-image SOUND option)

- The jack image had ~170 bytes free before Task 34; an 8 KB static would not link.
- The queued "one image, SOUND option on the kit's OPTIONS screen" (plan-phase1, Queued 2) needs the speaker and
  jack state in one image. Places to find RAM:
  - `cpu_mem[3][0x9900]` (117 KB): sub and sub2 only have ROM at `$0000-$1FFF` / `$0000-$0FFF`; the gap up to
    `$7800` is unused in all three. mz80 addresses memory as `z80Base + address`, so the gaps cannot simply be
    left out, but the three images could overlap in one arena if the unused ranges are proven untouched
    (`mach.high_hits`-style counters first).
  - `static struct star pick[128]`, the 4,096-sample jack ring (8 KB), `noise_buf`/`sbuf`/`wsg_buf`.
  - Speaker-only and jack-only state that could share storage once the mode is chosen at start-up.
- PSRAM is available (the speech samples and history use it) but is slow: not for anything in a hot loop.

## 3. Fidelity

### F1. 60 Hz refresh: one arcade frame per redraw

- The arcade runs at 60.606 Hz. At 50 Hz every redraw shows 1.21 arcade frames: one redraw in five skips a
  frame, which shows as uneven scrolling. At 60 Hz it is 1.01: almost every redraw is exactly one arcade frame.
- **Needs:** P2 (rule at any rate) and, for the CPU time, P1. The beam is the other limit: the console draws
  about 200 strokes in 20 ms, so about 165 in 16.7 ms. Gameplay is 175-240 strokes before stars. Either the scene
  gets cheaper (fewer segments on stations: 55-60 each) or 60 Hz is offered as an option, not the default.
- **Check:** REFRESH 60 on the OPTIONS screen; perfmon `vfps` ~60 and `SPD%` ~100; judge the scrolling by eye.

### F2. Pacing drops time instead of repaying it

- The recovery rule (P2) discards owed cycles when a frame runs long: the speaker build reads 98.3-99.8% speed.
  The music's tempo follows the emulation, so this is a (small) pitch-free tempo error.
- **Better:** keep a debt and repay it over the next frames in small steps (for example at most 1/8 of a frame
  extra per redraw) so the average is exactly 100% while a single long frame still cannot start a spiral.

### F3. Speech: the 52xx's own program -- APPROVED (user, 2026-11-28)

- Today `speech52` is a model: phrase table and 4-bit samples read straight from the ROM, 4,000 samples/s fitted
  to MAME's recording (waveform correlation 0.82-0.91), the board's filter added on 2026-11-27 (0.5 dB
  third-octave error).
- MAME runs the 52xx's real program (`52xx.bin` in `namco52.zip`, which the user has in `~/ROMs/mame`). With the
  MB88 core from Tasks 33/34 the same approach as `sound54` is possible: exact sample timing instead of a fitted
  rate. Check MAME's `namco52.cpp` and `mb88xx.cpp` for the MCU variant (ROM/RAM size differ from the 54xx's
  MB8844) and the clock; write the Python reference first (`tools/sound54.py` is the pattern), then the C port
  with a sample-for-sample gate.
- **Cost:** another interpreter. Find out first (host, Python) whether the program idles between phrases: if it
  does, run it only while a phrase plays; if not, its cost per arcade frame has to fit the jack budget (P3/P9).
- The user approved using the real chip's program (`namco52.zip` next to `bosco1.zip` and `namco54.zip` in
  `.roms/`). Load it as `sound54_load_zip()` loads the 54xx (main.c). Keep today's model as the silent fallback
  when the file is missing, as with the 54xx.
- In SPEAKER mode the phrases are pre-built `.vsmp` samples; the real program only changes the jack path unless
  its timing shows the fitted 4,000 samples/s is wrong, in which case `speech_vsmp()`'s rate follows it.

### F4. 50xx and 51xx: check the models against the real programs offline

- `customs.c` models both chips (score/collision and coin/inputs) from MAME's behaviour, checked against traces
  in Phase 1. MAME itself runs their MB88 programs (`namco50.zip`, `namco51.zip`, both on this machine).
- Running them on the cart costs too much. But with a Python MB88 (in `tools/sound54.py`) they can serve as an
  **oracle on the host**: replay the recorded command streams through the real programs and compare every reply
  with `customs.c`'s (`cart/tools/chip_replay.c` already replays the streams). That would prove the models
  instead of sampling them. Cases the recordings may not cover: two-player, free play, bonus-life settings, DIP
  changes (`mach.dswa/dswb` are fixed at MAME's defaults: there is no way to change them yet).

### F5. Speaker mode: what is approximate

- WSG voices become AY square waves: pitch is kept, the waveform (timbre) is not, and volume is mapped to the
  AY's ~3 dB steps (`ay_map.c` `VOL[]`). AY registers are written once per redraw, so notes are quantised to
  20 ms where the arcade changes them every 16.5 ms.
- Noise: one AY noise period (31) for all three sounds, fitted envelopes; since 2026-11-27 the three play at once.
- Speech: 4-bit, through the kit's sample DAC on channel C; it is clocked by the bus, so it plays slow whenever
  redraws are missed (it was half speed in the 25 redraws/s lock).
- Possible improvement: write the AY more often than once a redraw (the kit's draw list can carry PSG writes
  mid-frame; see `uvm2_smp.c` for how the sample DAC injects them) so 60 Hz register changes land on time.

### F6. mz80's interrupt flags

- `machine.c` `nmi_now()` works around mz80's EI not setting IFF2. Its comment names a remaining gap: mz80's DI
  does not clear IFF2, so an NMI inside a DI section after an earlier NMI would return with interrupts enabled.
  Bosconian is believed not to hit it. A host check could prove it: trace IFF state at every NMI over the
  recordings and assert the case never occurs.

### F7. Things to verify on the console (state unknown from the code alone)

- Score pop-ups and the formation leader's different look (plan-phase1 items 4 and 9): confirm they are drawn.
- Sideways (horizontal) station doors from round 2 on (`fcb5fa6`), station explosions staying put (`10c3973`).
- Landscape: playfield objects near x = 224 draw over the panel's edge (console photo, 2026-11-27).
  `render.c` `clip_axis()` rejects a segment only when it lies wholly outside the 224 px field; a segment that
  crosses the edge is drawn whole. In portrait nothing is beside the field, in landscape the panel is. Trim
  crossing segments at x = 224 in landscape (reference `tools/vector_frame.py` `clip_segments()` and render.c
  together; gate 26 compares them stroke for stroke).
- Stars: mode 0 shows only as many as the stroke budget allows and rotates through them (a twinkle the arcade
  does not have). With P1/P8 freeing list time the beam is still the limit; consider fewer, steadier stars
  rather than a rotating subset.
- High scores are saved 5 s after the table settles (`hiscore.c` `STABLE_FRAMES` 250); a player who switches off
  right after entering initials loses the score. Saving as soon as the initials screen ends would be safer.

## 4. Suggested order (150 MHz; P1 ruled out)

1. **P2** (the recovery rule at any refresh rate): needed by everything after it.
2. **P3** (jack build at 40 Hz) so the jack build plays at full speed with the 54xx now; **P4** (jack
   underruns); **P8** (release configuration without diagnostics).
3. Back toward 50 Hz for the jack build: the measurements of **P5**, **P6** and **P7**, then whichever of them
   the numbers support, and **P9**. Re-measure with perfmon after each; return the jack build to 50 Hz when
   `emu + list` is under ~18 ms with the 54xx.
4. **F3** (the 52xx's own program, approved): host reference first, then the C port and the loader.
5. **F2** (pacing debt), then **F1** (60 Hz) as an OPTIONS choice if the beam allows.
6. **P10**, then the queued single-image SOUND option.
7. **F4** (50xx/51xx as host oracles) and the checks in **F7**.

## 5. Working rules for whoever implements this

- mz80 is used unmodified. Borrowed behaviour is credited in the file header (MAME is BSD-3: name the files and
  authors, as `mb88.c` and `sound54.c` do).
- Never commit ROMs or anything derived from them (`roms/`, `prototype/out/`, `.vsmp` data).
- Commits carry no AI attribution trailers.
- Every C change has a Python reference in `tools/` and a gate in `scripts/check_task.py`; change the reference
  and the C together and commit them together (the gates refuse an uncommitted reference). Some gates compare
  against stored output in `prototype/out/*/vector/`: regenerate it with
  `python3 tools/vector_frame.py prototype/out/<set> --export --sheet N` after changing `vector_frame.py`.
- Host timings do not predict the console (a 54xx change that was 1.64x faster on x86 was ~1.5x on the M33; an
  earlier one was slower on both). Every performance claim needs a perfmon reading.
- dsh cannot commit in this worktree (its sandbox cannot write the worktree's git dir): review its diff, re-run
  the gate and commit for it. Do not commit anything else while a dsh task is running.
