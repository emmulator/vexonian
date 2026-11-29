# Phase 1 plan: Bosconian running on the UVMC2, drawn in vectors

Goal: the player's own `bosco1.zip` on the SD card, the original program running on the cart's RP2350 under
mz80, and the screen drawn by our renderer from the arcade's video RAM: portrait layout, HUD at the bottom,
playable with a Vectrex controller. Phase 1 is **picture and play**; sound, the landscape mode, the options
menu and PiTrex are Phase 2.

Phase 0 established that it fits (`docs/plan-phase0.md`, results):

- **CPU:** mz80 runs 16.4 Z80 MHz on the cart. Bosconian needs ~12 ms per 20 ms Vectrex frame at full speed,
  ~8 ms with the wait loops skipped.
- **Drawing:** worst frame 284 strokes, p99 245, against a ceiling of ~1,600.
- **Sound:** both modes are viable (decided; Phase 2).

## Facts the design rests on (MAME 0.289 `namco/galaga.cpp`, `namco06.cpp`, BSD-3-Clause)

- **Three Z80s at 3.072 MHz, one memory map, different ROMs:**
  - main: `bos1_1.3n`, `bos1_2.3m`, `bos1_3.3l`, `bos1_4b.3k` at $0000-$3FFF;
  - sub: `bos1_5c.3j`, `bos1_6.3h` at $0000-$1FFF;
  - sub2: `bos1_7.3e` at $0000-$0FFF.
  - Shared by all three: RAM $7800-$7FFF and video/object RAM $8000-$8FFF. MAME runs them with a
    6,000 Hz quantum, i.e. ~100 hand-overs per frame.
- **Interrupts:**
  - At vblank: main IRQ, and sub IRQ, each gated by a mask in the `misclatch` (LS259 at $6820-$6827).
  - Q0 and Q1 are the masks, and clearing one also drops its line.
  - sub2 gets an NMI at scanlines 64 and 192 while Q2 ("nmion") allows it.
  - Q3 holds sub, sub2 and the customs in reset until the main CPU releases them.
- **The customs sit behind two 06xx interfaces:**
  - **06xx_0** at $7000/$7100 serves the 51xx (bit 0: inputs and coins), the 50xx_1 (bit 2: scoring) and
    the 54xx (bit 3: noise).
  - **06xx_1** at $9000/$9100 serves the 50xx_2 (bit 0) and the 52xx (bit 1: speech).
  - A write to ctrl starts an NMI clock; bit 4 selects read mode. One byte moves per NMI.
  - **06xx_0 interrupts the main CPU** (NMI clock 18.432 MHz/6/64 = 48 kHz). **06xx_1 interrupts the sub
    CPU** (/512 = 6 kHz): the sub CPU, not the main one, talks to the second scoring chip and the speech chip.
- **DIP switches** are read at $6800-$6807 (two bits per address).
- **The romset** `bosco1.zip` is self-contained: 19 members, 50,272 bytes. The MCU programs (`namco50.zip`,
  `namco51.zip`, ...) are separate sets, and this plan does not need them (see the customs below).
- **mz80 has one global CPU context** (`static CONTEXTMZ80 cpu`). It reads data, and pushes and pops the
  stack, **directly through `z80Base[addr]`**, not through the handler lists (`mz80int` writes
  `cpu.z80Base + sp`). So shared RAM cannot be done with memory handlers: the stack lives in shared RAM.

## Decisions

1. **Shared memory: unmodified mz80, with the shared RAM copied at each hand-over.**
   - Each CPU gets its own 64 KB base. When the scheduler switches from CPU A to CPU B, it copies
     $7800-$8FFF (6 KB) from A's base to B's base.
   - This is exact, because only one CPU runs at a time. Its cost is ~20 µs per switch (to be measured on
     the cart in P1-8), so the number of hand-overs per frame decides it: 10 a frame is ~0.6 ms, MAME's 100
     is ~6 ms.
   - **Why not patch mz80 for a split base, the cheaper option:** mz80's licence (Neil Bradley, top of
     `mz80.c`) forbids publicly redistributing modified versions without his approval. Vexonian is meant to
     be public, so a patched copy can't ship in the repo.
   - **If P1-3 shows the hand-overs can't go low enough,** the fallbacks, in order, are:
     1. ask Neil Bradley for approval of the split-base change;
     2. switch to a permissively licensed core (MAME's Z80 is BSD-3; floooh's `chips` z80 is zlib), after
        benchmarking it with `prototype/bench/mz80`.
   - mz80 is used as the kit ships it, unmodified. Idle skipping becomes per CPU: the idle PC is set before
     each slice.
2. **Hand-overs per frame: measured, not assumed** (P1-3). Start at MAME's 100 and find the smallest count
   that still reproduces MAME frame for frame. Context switching is a ~100-byte memcpy, which is cheap.
3. **The customs are replaced by C models of their 06xx behaviour, checked byte for byte against MAME.**
   - MAME runs the real MCU programs. We record every byte each custom receives and returns
     (P1-1 reference traces), and our C model must return the same bytes for the same inputs.
   - Emulating four MB88xx MCUs on the cart would cost CPU we would rather spend on drawing.
   - We write the models from the observed protocol, not from any other project's code.
   - In Phase 1 the 54xx and 52xx models only accept and log their commands. Phase 2 turns those commands
     into sound.
4. **Game speed: true arcade speed.**
   - Core 0 emulates 60.606 arcade frames a second against the timer: about 1.21 arcade frames per Vectrex
     frame.
   - Core 1 draws the latest finished arcade frame at the Vectrex's 50 Hz.
   - Running the game at 50 Hz instead would make it 17 % slow. Bosconian's difficulty is in its timing,
     so that's a no.
5. **The renderer is a C port of `tools/vector_frame.py`.**
   - The art is generated into C tables from `prototype/art/designs.json` by a script, so the JSON stays
     the single source of truth.
   - The Python renderer is the reference: on the same dump, C and Python must produce the same strokes.
6. **Portrait only in Phase 1.**
   - Playfield 224 × 224 on top. The HUD strip goes below it: score, high score, ships, round, condition,
     and the radar.
   - The layout transform is one function, so Phase 2's landscape mode is a second transform, not a
     second renderer.

## Layout

    cart/                         the cartridge game (Makefile includes the kit's uvm2.mk)
      src/main.c                  frame loop, timing, error screen
      src/machine.c               memory map, latches, interrupts, 06xx, DIP switches, hand-over scheduler
      src/customs.c               51xx / 50xx / 54xx / 52xx C models
      src/render.c                video RAM -> vectors (port of vector_frame.py) + layout transforms
      src/art_tables.h            GENERATED from designs.json by tools/art_to_c.py
      src/romtable.h              bosco1.zip members -> regions
      tools/host_run.c            desktop harness: same sources, no Vectrex
    prototype/                    phase 0, unchanged

The kit stays an external dependency (`UVMC2_KIT`), as in `prototype/bench/mz80`.

## Tasks

Who does what follows the 2026-11-25 rule:
- **I do:** small tasks, and tasks where checking the gate would mean building the thing anyway.
- **dsh does:** long or iterative tasks whose gate can be checked cheaply.

Every dsh task gets its own spec in `docs/tasks/phase1.md`, with the gate checked reachable before dispatch.

| id | who | deliverable | gate |
|---|---|---|---|
| P1-1 | me | `vexio` plugin: per-frame reference traces from MAME (every 06xx ctrl/data byte with the chip and direction, latch writes, interrupt times, a CRC of $7800-$8FFF per frame) for sessions 1 and 2 plus 3 minutes of attract | traces for all three runs; replaying twice gives identical files |
| P1-2 | me | `tools/host_run.c` skeleton: loads `bosco1.zip`, three mz80 contexts with copy-on-switch shared RAM, the ROMs in place, no customs yet | the three CPUs run from reset and the main CPU's first 1,000 instructions match MAME's debugger trace |
| P1-3 | me (done 11-26) | `machine.c`: map, latches, interrupts, 06xx, scheduler; runs with the P1-4/P1-5 C models | revised gate, `check_task.py 13` (see results): boot RAM equals MAME's, no stall in any recording, a scripted coin + start plays a game and scores |
| P1-4 | dsh | `customs.c` 51xx model (coins, start, joystick, fire, the modes it is switched between) | fed the trace's inputs, returns MAME's bytes exactly, for every 51xx transaction in sessions 1 and 2 |
| P1-5 | dsh | `customs.c` 50xx model (scoring), both chips | same, for every 50xx transaction in sessions 1 and 2 |
| P1-6 | me (done 11-26, folded into P1-3) | full host replay: P1-3 + P1-4 + P1-5 + 54xx/52xx log-only models, with inputs from the sessions | covered by `check_task.py 13`: all three recordings replay with the C models and no stall (frame-exact RAM is out of reach, see results) |
| P1-7 | dsh (playfield done 11-26) | `tools/art_to_c.py` + `render.c` (portrait transform, HUD, radar) | on every frame of `prototype/out/session2` dumps, C's stroke list equals `vector_frame.py`'s (same count, endpoints within 0.5 px); HUD strokes logged |
| P1-7b | dsh (Task 18) | `cart/src/hud.c`: portrait HUD strip + playfield text, port of `tools/hud.py` (reference written 11-26: kit stroke font, panel visibility from the colour PROMs at run time) | `check_task.py 18`: 99.9 % of session 2 frames stroke-equal to hud.py |
| P1-8 | me | cart bring-up: `.um2`, ROM error screen, idle-skip PCs (from P0-7a's loops, checked as safe per the kit's rule), timing telemetry, input mapping | builds and fits; on the console with you: attract mode draws, `stats.dropped` = 0, emulation ms and draw ms shown |
| P1-9 | you + me | play on the console: controls, readability, brightness, speed | your call; issues become small follow-up tasks |

Notes on the order:
- **P1-3 needs the P1-1 traces** to stand in for the customs. That way the machine can be proven correct
  before any custom exists, which splits "machine bugs" from "custom bugs".
- **P1-4 and P1-5 are independent** and can run one after the other while I do P1-8's groundwork.
- **P1-7 depends only on Phase 0 dumps,** so it can go to dsh any time.

**Input mapping (P1-8, to try on the console; user's choice 2026-11-25):**
- Stick: 8-way movement. Bosconian's own stick is 8-way, so it maps directly.
- Button 1: fire.
- Button 4: coin + start, so no separate coin button is needed. One press inserts a coin and a second
  starts.
- Button 2: pause (Phase 2 menu).
- Button 3: spare.

### P1-9 playtest notes (console, 2026-11-26)

First playable build on the console (`0b2b893`: no crash, shared-RAM buffer, even load; EMU avg 10.0 ms, max 17.9 ms,
92% speed before the even-load change). The user's list, with what each one is:

1. **No explosions.** Expected gap: only the small explosion (sprite codes 40-42) has art; the big ship/station
   explosions use sprite codes with no art (`art_sprite_base` = -1 from 43 on) or tiles. Needs: find which codes
   and tiles the explosions use in the recordings, then draw them.
2. **Ships don't point the right way as they turn.** Bug to find: angle = frame_of_code x step plus the flips
   (vector_frame.py scene(), baked into art_tables.h). Check every code x flip against MAME's sprite frames.
3. **A base wraps to the other side as it leaves the screen.** Bug, cause found: tile_screen() wraps at > 240 px,
   right for an 8-px tile but not for a station 72 px wide anchored on its core, so a station whose core is at
   241-255 is still half visible on the right but is drawn at x - 256 on the left. Fix: for stations, wrap to
   whichever of x, x - 256 is nearer the field (same for y), in vector_frame.py and render.c together.
4. **The formation leader is a different colour in the raster game.** Wanted: a slightly different look for it
   (the sprite's colour byte is already in `vex_frame`).
5. **Starfield** as in the raster game. Bosconian's stars are made by the video hardware, not RAM: a starfield
   generator scrolled with the playfield scroll registers.
6. **Station pods a little larger** (closer to the core if needed to keep the station's size).
7. **Stations sometimes not drawn** (more at the edges, sometimes mid-screen; the station's missile still shows).
   Likely cause: render.c finds a station only by its core's door tile (DOOR_TILES 248-251, visible colour). If the
   core shows any other tile -- a firing or opening animation, or a colour-0 frame -- the whole station is skipped.
   Check the core tile codes over the recordings; anchor on the station's other tiles as well.
8. **Voices** (BLAST OFF, ALERT, ...): not yet, as planned. Speech (the 52xx samples on the AY) is Phase 2.
9. **Score pop-ups** where a formation is wiped out or a spy ship is hit: not drawn. Probably sprite codes with no
   art yet, like the big explosions (item 1): find the codes in the recordings and draw the numbers.

Census (Task 20, `tools/sprite_census.py` over sessions 1 and 2): the art-less sprite codes are 6, 7, 15, 23, 31,
48 and 52-63. The big explosion is four sprites side by side, each stepping through three codes (52/56/60,
53/57/61, 54/58/62, 55/59/63), in place of a P- or I-type ship; 31 often follows it (score pop-up candidate);
48 follows a small explosion; 6, 7, 15 and 23 appear from nothing (160 frames each). Fixed since: I-type turned
the wrong way (rotation step sign, `83187a1`); stations placed on the wrong edge or clipped at an edge (`1687e63`).

After the even-load build: MAX high 90s, sometimes over 100 (tenths of a ms); SPD 97-100%. Coin, start, fire and
pause all work.

## Phase 2 (outline, planned after Phase 1 plays)

- **Our own start screen** (user, 2026-11-26), before the arcade boots: the VEXONIAN title and credits (us; Dani Ferrer's
  UVMC2 SDK and starter kit; Nigel's mz80; every other code dependency, each with its licence), and the options:
  calibration, sound (JACK / SPEAKER), screen orientation (portrait / landscape). The arcade's own attract screens keep
  their BOSCONIAN title and Namco copyright line unchanged.

- **Sound:**
  - JACK mode: WSG, 54xx and 52xx in software on the UVMC2 jack.
  - SPEAKER mode: the `tools/sound_map.py` mapping in C, sent through the AY. Speech plays as samples.
  - Both modes are user-selectable (decided 2026-11-25).
- **Landscape mode:** the original layout, Vectrex on its side. Every readout (scores, messages, round, ships, radar) re-arranged
  for that screen, not just rotated (user, 2026-11-26).
- **Options menu**, saved settings, the high-score table.
- **Art:**
  - the horizontal station facing (needs a recording that reaches later rounds);
  - three asteroid shapes;
  - station scale.
- **PiTrex build.**

- **Started early (2026-11-26, overnight):** Task 19, the SPEAKER mode's AY register mapping in C, ported from
  `tools/ay_frames.py` (the P0-8 mapping made per frame and integer; speech and the chip writes come later).

## Risks

- **A custom's protocol may depend on timing** (when NMIs arrive), not just bytes. If P1-4 or P1-5 can't
  match byte for byte, the fallback is emulating that one MCU from its dump. MAME's `mb88xx.cpp` is
  BSD-3, so it can be ported. That costs CPU, which P1-8 measures.
- **Fewer hand-overs than MAME's 100 may break the 06xx handshakes.** P1-3 measures it. With the copy at
  each switch, 100 hand-overs a frame (~6 ms) would be too expensive; the fallbacks are in decision 1.
- **Drawing has no say over the game.** If a frame runs long, the HUD is the first trim (Phase 0: ~135 of
  the strokes).

## Results

- **P1-1 reference traces** (`prototype/mame-plugins/vexio`, 2026-11-25), in `prototype/out/io/` (local; 1.2 GB):

  | run | frames | io lines | per-frame RAM |
  |---|---|---|---|
  | attract, 182 s | 11,031 | 13.7 M | $7800-$8FFF |
  | session 1 replay | 5,634 | 0.87 M | $7800-$8FFF |
  | session 2 replay | 15,855 | 2.41 M | $7800-$8FFF |

  - Every run was recorded twice, and all files are byte-identical between the two recordings.
  - In attract mode the sub CPU polls 06xx_1's control register ~1,400 times a frame. That busy loop is a
    candidate for idle skipping.
- **P1-2 harness skeleton** (`cart/`, `make host`): three unmodified mz80 contexts with copy-on-switch shared
  RAM, ROMs loaded from `bosco1.zip` through the kit's romzip.
  - The main CPU's PC stream from reset matches MAME's debugger trace for all **870,233** instructions MAME
    traced (120 frames of boot and self-test; `cart/tools/cmp_trace.py`).
  - Gate: 1,000.
- **P1-3 machine core** (`cart/src/machine.c`, branch `p1-3`, 2026-11-26): runs MAME's 3-minute attract recording and
  both replayed sessions start to finish with no stall. Every vblank IRQ is taken (main 10,174 / sub 10,161 in
  11,031 attract frames), and the 06xx NMI streams and sub2 NMIs run. Shared RAM is byte-identical to MAME's
  through boot (frame 851, apart from one-frame jitter). With the real LDIR timing (below), the chip traffic is
  identical through frame 985 and the RAM is identical outside the stacks.

  What it took. Each item was found by comparing against MAME debugger traces with `totalcycles`, using
  `cart/tools/align_trace.py`:
  - **Timebase.** MAME's frame boundary, frame notifier and vblank IRQs are all at the start of vblank. sub2's
    NMIs land 88 and 216 lines after it.
  - **mz80's interrupt flags.** EI sets IFF1 only, and NMI saves nothing. So RETN came back from every 06xx NMI
    with interrupts disabled. `nmi_now()` does the Z80's NMI flag handling: IFF2 holds IFF1, IFF1 is cleared,
    and IFF2 is kept for nested NMIs.
  - **Interrupt acceptance costs cycles.** mz80int/mz80nmi charge none. The Z80 takes 13 (IM 1) and 11 (NMI).
    Without them, the frame-986 attract transition raced the game's re-initialisation of the 06xx request queue
    pointers ($8090-$8093). A request landed in ROM space, the NMI handler then chained garbage queue entries,
    and the main CPU waited forever.
  - **06xx writes** take effect after the writing instruction (MAME's synchronize). The first NMI waits for the
    06xx clock edge; the calibrated phase is 24 cycles.

  Known differences, both inside the kit's mz80 (which this project uses unmodified):
  - `LD A,R` is pseudo-random, not the Z80 refresh counter. The game's RNG at $0CE3 uses it, so attract demos
    and replayed sessions part from MAME's after the first random draw (attract: frame 986). Real, unexpected
    and harmless: the game simply makes other random choices.
  - The kit's copy charges LDIR 16 cycles per repeated byte instead of the Z80's 21 (`CYC_WHOLE`, a change marked
    "MALBAN"). Boot then runs about half a frame early; the sub CPUs are released at frame 847 instead of 848.
    The game is unaffected. A private copy with 21 matched MAME cycle for cycle.
    **Suggest upstream** (kit issue): make it a build option.
- **Consequence for the P1-3 and P1-6 gates.** Frame-exact RAM equality with MAME beyond boot can't be reached with
  mz80 as shipped. Replace it with:
  1. boot RAM identical to MAME's through frame 846;
  2. 11,031 attract frames and both session replays with no stall: every frame has a main and a sub vblank IRQ
     from frame 860 on, and the sub CPU's 06xx traffic continues;
  3. every chip transaction answered by the C models (already checked in P1-4/P1-5);
  4. a scripted coin + start reaches gameplay (score transactions appear).

- **P1-3 / P1-6 gate** (`python3 scripts/check_task.py 13`, 2026-11-26, passes in ~4 s):
  - the machine core builds for the cart (`-Wall -Werror`; the host-only trace code is behind `MACHINE_TRACE`);
  - attract and both sessions: no shared-RAM difference lasting 3+ frames before frame 853 (need >= 846);
  - no stall over the whole of each recording: from frame 860, a main IRQ every frame; the longest sub IRQ gap
    is 17 frames at frame 986, the same 17 frames MAME's own recording shows (the sub CPU writes no IRQ-enable
    bytes there); the sub 06xx NMIs never stop for more than 664 frames;
  - **scripted game** (coin at frame 1300, start at 1400, then the stick turning and fire tapping): the 50xx gets
    the new-game reset at frame 1402 and the first score comes back at frame 2231;
  - seen to fail: with the acceptance cycles off (`IRQCYC=0 NMICYC=0`) the attract run stalls at frame 986 and
    the check catches it; without the coin the same script starts no game.
  - `host_run` gained `HOST_STATS` (per-frame interrupt counts), `HOST_IOLOG_NOPOLL`, and runs without a
    `ram.bin` (scripted inputs, nothing to compare).
- **P1-7 playfield renderer** (`cart/src/render.c`, dsh, 2026-11-26, `check_task.py 17`): all 7,178 session 2
  frames stroke for stroke equal to `vector_frame.py` (281,132 strokes); integer only; builds for the cart.
- **P1-8 groundwork** (branch `p1-8`, 2026-11-26; console test still to do):
  - `cart/src/main.c` + `make -C cart uvm2` -> `cart/build_uvm2/vexonian.um2` (186 KB, links in RAM). The player's
    `bosco1.zip` goes in `roms/` on the card; without it the cart shows NO ROMSET / ROM MISSING, never a black screen.
  - **Speed:** arcade frames are run from an accumulator, 3,072,000 / 50,688 = 60.606 a second against the 50 Hz
    Vectrex frame (1.21 per frame; `cart_sim` ran 3,000 Vectrex frames -> 3,636 arcade frames).
  - **Controls:** stick -> IN0 (MAME's bosco ports, active low), button 1 fire, button 4 coin then start (a press within
    10 s of a coin starts), button 2 pause. In `cart_sim` the scripted presses start a game (the 50xx's new-game reset
    at Vectrex frame 1183); without the coin, no game.
  - **Picture:** the playfield only (render.c); the HUD comes with Task 18. Canvas -> device units x 128 per arcade
    pixel, so the 224 x 280 canvas is +-14,336 x +-17,920, inside the window the kit measured.
  - **Telemetry:** the SDK's diagnostics HUD (hold buttons 1+4 for 2 s) shows `EMU US` (emulation microseconds in the
    last Vectrex frame; the budget is 20,000 minus the list build) and `STROKES`, next to the SDK's own `dropped`.
  - **Idle skips** (the kit's `MZ80_IDLE_SKIP`, per CPU through `machine_idle_pc[]`), chosen from a slice-end PC
    histogram (`HOST_PCHIST=1 host_run ...`) and kept only if the shared RAM stays byte-identical over the whole
    attract recording and session 2: main `$3139` (`CP (HL); JR Z` waiting on `$807C`) and sub2 `$00A6` (`JR $`) are;
    the sub's `$1D2A` (a DI poll of 06xx_1's control register) is not (RAM differs from frame 1005), so it is off.
  - **Hand-overs:** the 512-cycle slice is needed. With 1,024 or more, the attract run stalls again at frame 986 (main
    IRQ gap 870-940 frames). ~274 hand-overs per arcade frame, each copying 6 KB of shared RAM: if `EMU US` runs over
    budget on the console, this copy is the first suspect (plan decision 1's fallbacks).
  - **Desktop check:** `make -C cart build/cart_sim && cart/build/cart_sim roms/bosco1.zip 3000 SCRIPT` runs main.c with
    the kit's calls stubbed (fails on a stroke outside the window or more than 2 arcade frames in one Vectrex frame).
  - **Later the same night:** the HUD and playfield text (Task 18) and SPEAKER sound (Task 19's `ay_map`, fed each
    arcade frame's WSG registers and 54xx bytes; changed AY registers written once per Vectrex frame, R7 bit 6 forced
    to 0, silent while paused) are on the cart. `cart_sim`: gameplay ~180-255 strokes per Vectrex frame, the boot
    self-test screen ~1,100 for a few seconds; a few AY writes per frame. Image 205 KB.
  - **To try on the console:** copy `cart/build_uvm2/vexonian.um2` (also at `~/Games/UVMC2/vexonian/`) to the card,
    with `bosco1.zip` in `roms/` on the card. Look for: attract mode drawing, the diagnostics HUD's `dropped` = 0 and
    `EMU US` well under 20,000, the controls, the speed (the attract demo should match MAME's pace), the sound.

## Queued (2026-11-27)

1. **54xx speed-up** (JACK): `sound54_frame` costs ~3.7 ms per arcade frame on the console (11.2 ms a Vectrex frame
   at 3 arcade frames), which locks the jack build at 16.7 fps; `namco54.zip` is off the card until it fits. The
   MB8844 program never idles (one ~100-instruction loop, 4,224 cycles a frame), so the cost is the interpreter:
   pre-decode the ROM at load, run straight-line blocks between events, sample from a list of output changes.
   Gate: still == `tools/sound54.py` sample for sample (gate 33); target <= ~1 ms per arcade frame on the console
   (perfmon `snd`), else report and keep the noise54 fallback.
2. **One image, SOUND option** (after 1): declare `UVM2_SETTING_AUDIO` and choose JACK / VECTREX at run time from
   `uvm2_setting_audio()` instead of building `vexonian-jack.um2` and `vexonian.um2`; both modes' gates (24, 25, 32,
   33) must still pass.
