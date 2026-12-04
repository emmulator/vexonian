# Vexonian on the PiTrex: work in progress

This branch builds Vexonian for the PiTrex with the UVMC2 SDK's PiTrex layer (`sdk/pitrex/pitrex.mk` in the starter
kit) and adds the manifest for a Universal Vectrex Package (`cart/uvp.toml`). It is not a release. It records what
was tried and what is still wrong, for Dani Ferrer, whose SDK and PiTrex card image it runs on.

Tested on one console: a PiTrex with a Pi Zero 2, on Dani's card image, 2026-12-02 and 12-03. The Zero 1 images
build but have never been run.

## Building

Needs Malban's baremetal tree with `libbaremetal.a` built for both boards (`make BUILD_FOR=zero2` and
`make BUILD_FOR=zero1` in `pitrex/baremetal`) and GCC 10.3 (`gcc-arm-none-eabi-10.3-2021.10`). From `cart/`:

    make pitrex PITREX_BM=<baremetal tree> PITREX_TOOLCHAIN=<gcc 10.3>/bin                      # Zero 2
    make pitrex PITREX_BM=... PITREX_TOOLCHAIN=... PITREX_BOARD=zero1                            # Zero 1

Outputs `build_pitrex/vexonian.img` and `build_pitrex1/vexonian.img`. Without the baremetal tree the Makefile
sets `UVM2_NO_PITREX` and the UVMC2 build is unchanged.

Two extra switches used in testing:

- `PITREX_REPORTS=1`: the SDK's reports in `logs/`. The report written at frame 600 takes about half a second and
  shows as a pause in the picture, so it is off by default.
- `UVM2_NAME=vexonian_ay PITREX_BUILD=build_pitrex_ay_zero2 VEX_EXTRA=-DVEX_AY_ONLY`: a second program that always
  uses the Vectrex's own sound chip (the cart's SOUND VECTREX mapping). On the PiTrex the SDK removes the SOUND
  option, so this was the only way to compare the two.

## Packaging

    python3 third_party/uvmc2-starter-kit/sdk/tools/uvp.py pack --project cart --name vexonian \
        --um2 cart/build_uvm2/vexonian.um2 --zero2 cart/build_pitrex/vexonian.img \
        --zero1 cart/build_pitrex1/vexonian.img --out vexonian.uvp

The package names the romset (`bosco1.zip`) and never carries it. The UVMC2 installer and the PiTrex menu both
installed the package and the game ran from both.

## What the code changes for the PiTrex

All in `cart/src/main.c` unless noted, under `UVM2_PITREX`:

- `TIMER_US()` is `uvm2_now_us()`.
- The playfield-text cache is a static array (the cart keeps it in the PSRAM window).
- The constant background drone of the arcade's tone generator is left out of the speaker mix: a tone-generator
  frame with less than 6500 peak to peak is silenced (`VEX_DRONE_P2P`). Through the 4-bit player the drone was
  loud enough to bury the samples.

Not specific to the PiTrex but made during this work: the wait screen's drawing order and re-zero rule (below),
and the speaker shot in `cart/src/ay_map.c` and `tools/ay_frames.py`.

## What works (Zero 2)

Both programs install from Dani's menu and play. From the SDK's reports: 50 Hz, 20.0 ms frames, the game's core
1.1 to 1.3 ms a frame, 29.4k to 30.0k of the 30k bus cycles used, no faults, high scores saved. Several games
played with no drawing faults in the game itself.

## Open problems

### 1. One-frame drawing faults on the wait screen

The wait screen (button 4 pressed before the start-up test is done) draws a station, two ships circling it and a
line of text. On the PiTrex, a few times in its 19 seconds, part of the picture was drawn in the wrong place for
one frame: a group of the station's strokes, once a ship at the centre of the circle, once a whole frame with
stretched shapes and curved lines. Never seen on the UVMC2 with the same code, and never in the game.

What was tried, in order:

| build | picture drawn with | result on the console |
|---|---|---|
| 1.1.0 as released | text first, `uvm2_zero_every = 4` for everything | faults, and a spike on the first letter |
| picture first | picture at 16, `uvm2_draw_reset()` + `uvm2_draw_invalidate()`, text at 4 | spike gone, faults remain |
| test: no station | ships and text only | steadier, but a ship flashed at the centre once |
| test: no text | station and ships at 16, no reset, no text | faults as before |
| test: no reset | everything at 4, no reset between picture and text | perhaps slightly better |
| this branch | picture at `uvm2_zero_every = 0`, as the game draws its scene; then reset, text at 4 | still unsteady |
| test: off centre | station and ships moved away from the tube's centre | as before |
| test: longer frame | a second line of text, for a frame nearer the game's length | as before |

So the faults follow the station and ships and not the text, and no order or re-zero rule tried removed them:
with the count off (0), which is how the game draws its scene, the wait screen is still unsteady. The game draws
the same shapes through the same code and looked clean over several games; the credits pages, text only at 4,
look clean too. A fault looks like the move after a re-zero going wrong for one frame. The cause is not known.

**The list is the same every frame; what is drawn is not.** A trial build (`VEX_EXTRA=-DVEX_WAIT_TEST=6`) hashes
the commands the station adds to the list each frame (`uvm2_list_commands()` before and after,
`uvm2_list_buffer()`) and shows on the wait screen how many different lists it has seen. The station does not
move and is the first thing in the list, after the frame's start.

| where | shown for the whole wait | picture |
|---|---|---|
| UVMC2 build in Vectrex_EMU | `LISTS 1 CMDS 504` | steady |
| PiTrex, Zero 2, console | `LISTS 1 CMDS 606` | station still unsteady |

So the game hands over byte-identical commands for the station every frame and the PiTrex draws them differently
from frame to frame: the fault is in the replay, not in what is built. What is still unexplained is why the game's
own scene, replayed by the same code, looks clean.

**Timing on the wait screen.** A second trial build (`VEX_EXTRA=-DVEX_WAIT_TEST=7`, PiTrex only) shows the game's
frame period and `uvm2_stats` from core 1 during the wait. Read near the end of one wait, about 17 seconds, on the
console (Zero 2, REFRESH 50):

| shown | meaning | value |
|---|---|---|
| `DT 198 201` | the game's frame period, shortest and longest | 19.8 to 20.1 ms |
| `EX 195 196` | core 1's time to replay one list (`us_exec`), shortest and longest | 19.5 to 19.6 ms |
| `OV 020` | `overrun` | 20 |
| `RP 000 ID 000` | `replays`, `idle_frames` | 0, 0 |
| `CL 000` | largest `ramps_clamped` | 0 |

The same build at REFRESH MAX, and one with the refresh forced to 40 Hz (`VEX_WAIT_TEST=8`):

| run | `EX` (replay) | `DT` (game frame) | `OV` | station |
|---|---|---|---|---|
| 50 Hz | 19.5 to 19.6 ms | 19.8 to 20.1 ms | 20 | unsteady |
| MAX | 15.8 to 16.8 ms | about 16.1 ms | 0 | unsteady |
| 40 Hz | 24.5 to 24.6 ms | 24.5 to 26.0 ms | 24 | unsteady |

`RP`, `ID` and `CL` were 0 in all three. Two separate things follow.

**The replay is stretched to half a millisecond short of the period, and overruns about once a second.** The
picture needs about 16 ms; at 50 Hz a replay takes 19.5 ms and at 40 Hz 24.5 ms, so a longer period does not
give it more room. The SDK's reports from the game showed the same (`exec 19599 input 399`, 76 to 81 overruns in
the first 600 frames, 319 by frame 1304).

**The overruns are not what moves the picture.** At MAX there are none and the station is as unsteady as at 50
and 40 Hz. The game hands over frames evenly, the list is the same every frame and no ramp starts under the
clamp; the cause of the unsteady picture is still not known.

### 2. One run that drew very slowly

Once, the AY program drew at a crawl from its first screen on (a few strokes lit at a time, in the SDK's options
screens too), so the start-up test never finished. After a power cycle the same file ran normally, and the slow
run could not be produced again, including by running other programs first. Nothing was logged (reports were
off). Reported as seen once.

### 3. The arcade mix is quiet through the speaker

The jack mix played through the PSG volume register is clearly quieter than Vectorblade on the same console. The
SDK already puts the recent peak at full scale, so nothing on the game's side raises it much: clipping the mix at
half its own peak measured about +3 dB in a model of the stream player, at the cost of distortion, and was not
done. Writing the sample to all three channels' volume registers would give about three times the swing; that
is in the SDK's player, not here.

### 4. The card's start-up is uneven

On Dani's card image the start-up sound sometimes begins before the PiTrex logo appears and sometimes with it.
Nothing of Vexonian runs at that point.

### 5. Not tested

The Zero 1 images. Starting the SDK-built image from Malban's own menu.

## Notes on the PiTrex menu, from tests on the card

- A game's group comes from `menu =` in its installed record, `.uvp/<id>.toml`; editing it moves the game.
- An `[[entry]]` added to a record replaces the default listing, so listing a game in two groups takes two
  entries.
- Lines added to `vmmenu.base` are kept and shown; `vmmenu.ini` is rewritten at every start.
