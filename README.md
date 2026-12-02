# Vexonian: A Vectorized Bosconian

Bosconian (Namco, 1981) on the Vectrex, for the **UVMC2** cartridge. The original arcade program runs
unchanged on an emulated arcade board; everything you see is new vector art, drawn from the arcade machine's
own video state each frame.

| SCREEN VERTICAL | SCREEN HORIZONTAL |
|---|---|
| <img src="docs/images/vexonian-vertical.jpg" alt="Vexonian on a Vectrex, upright: a space station, enemy fighters and asteroids, with the score panel below the playfield" height="420"> | <img src="docs/images/vexonian-horizontal.jpg" alt="Vexonian on a Vectrex turned on its side: the playfield with the score panel and radar on the right, as on the arcade monitor" height="420"> |

Photographs of a Vectrex screen.

**Version 1.1.0.** Runs at the Vectrex's 50 Hz and the arcade's full speed, with the arcade's sound through the
cartridge's audio jack or the Vectrex's own speaker.

**You supply the arcade ROMs.** None are included, here or in any release. See [ROMs](#roms-bring-your-own).

Bosconian is probably not the first game you think of when you think of vectors, but it has simple graphics against a starfield, so it ports well.  It is also one of my all-time favorite video games.  In the summer after 8th grade, I attended a residential academic program at Purdue, where I spent all my free time and money playing Bosconian.  One of the papers I wrote for the program was a guide: "How to play Bosconian".  I even broke a family taboo in asking my parents to send me more money while I was there, which they refused.  I recall the shame when, on my return home, my mother expressed concern over the maturity of my judgment, having heard someone scream "He spent all his money on video games!" in the background of that fateful call.

Later in life, I owned several arcade cabinets for a while, and one of them played Bosconian.  

Now, I share it with you for our favorite classic platform.  I hope you enjoy it!

## What you need

- A Vectrex and a UVMC2 cartridge (RP2350) with its SD card.
- `vexonian.um2`, from a release or built from this repository.
- Your own Bosconian romset, `bosco1.zip`, and optionally `namco54.zip`.

## Installing

1. Copy `vexonian.um2` to the SD card (the root, or any folder the UVMC2's menu shows).
2. Copy `bosco1.zip` to the card's `.roms/` folder. Create the folder if it is not there; the name starts with a
   dot so the UVMC2's menu does not list it.
3. Optional: copy `namco54.zip` into the same folder as `bosco1.zip`.
4. Start Vexonian from the UVMC2's menu.

If the romset is not found, or a file is missing from it, the screen says so (`NO ROMSET`, or `ROM MISSING` and
the file's name) instead of starting.

## ROMs: bring your own

Bosconian is © 1981 Namco (now Bandai Namco). Its ROMs are not part of this project and will never be
distributed with it. Vexonian reads them from your SD card when it starts.

| file on the card | needed? | what it is |
|---|---|---|
| `.roms/bosco1.zip` | **yes** | MAME's `bosco1` set: "Bosconian - Star Destroyer (version 1, newer)" |
| `.roms/namco54.zip` | optional | MAME's 54xx noise-chip device ROM (`54xx.bin`). With it, SOUND JACK runs the chip's own program for explosions and shots; without it, a model of the chip is used |

### The right version, and the right packing

Vexonian needs these 13 files inside **one** `bosco1.zip`, under exactly these names:

| file | size | CRC-32 | |
|---|---|---|---|
| `bos1_1.3n` | 4096 | `0d9920e7` | main CPU program |
| `bos1_2.3m` | 4096 | `2d8f3ebe` | main CPU program |
| `bos1_3.3l` | 4096 | `c80ccfa5` | main CPU program |
| `bos1_4b.3k` | 4096 | `a3f7f4ab` | main CPU program |
| `bos1_5c.3j` | 4096 | `a7c8e432` | second CPU program |
| `bos1_6.3h` | 4096 | `31b8c648` | second CPU program |
| `bos1_7.3e` | 4096 | `d45a4911` | third CPU program |
| `bos1-6.6b` | 32 | `d2b96fb0` | palette PROM |
| `bos1-5.4m` | 256 | `4e15d59c` | colour lookup PROM |
| `bos1-1.1d` | 256 | `de2316c6` | sound waveform PROM |
| `bos1_9.5n` | 4096 | `09acc978` | speech |
| `bos1_10.5m` | 4096 | `e571e959` | speech |
| `bos1_11.5k` | 4096 | `17ac9511` | speech |

`namco54.zip` holds one file: `54xx.bin`, 1024 bytes, CRC-32 `ee7357e0`.

Two things go wrong most often:

- **A "split" MAME set.** MAME's usual `bosco1.zip` holds only the first six files; the other seven are in the
  parent set, `bosco.zip` (where the third CPU's program is named `bos1_7.2c`). MAME reads both zips. The
  cartridge reads one, and says `ROM MISSING`. You need a `bosco1.zip` with all 13 in it (a "non-merged" set).
- **Another version of Bosconian.** The other sets have different program ROMs (the first six files) and are
  not supported.

Any unzip tool that lists CRCs shows whether you have the right files (`unzip -v bosco1.zip`). Or let the tool
in this repository check, and repack if needed (Python 3, nothing to install):

```sh
python3 tools/check_roms.py path/to/your/roms            # says what is there, what is missing and why
python3 tools/check_roms.py --build bosco1-full.zip path/to/your/roms
                                                         # packs the 13 files into one zip from whatever it found
```

It recognises files by CRC, whatever they are called and whichever zip they are in. Copy the result to the card
as `.roms/bosco1.zip`. The file it writes is ROM data: keep it to yourself.

## Playing

| control | does |
|---|---|
| stick | steer (8 directions) |
| button 1 | fire |
| button 2 | pause |
| button 3 | coin |
| button 4 | start (one player) |

Before the game, Vexonian shows its title, controls and credits pages: button 1 turns the page, button 4 goes
on to the game. Then button 3 puts a coin in and button 4 starts.

While those pages are showing, the arcade board runs its start-up test in the background, which takes about 19
seconds, as it did on the real machine. Press button 4 sooner and the screen says `INITIALIZING: PLEASE WAIT`
until the board is ready.
The buttons can be reassigned on the OPTIONS screen (CONTROLS).

The five best scores are saved on the card (`.conf/VEXONIAN.HI`).

## Options

The OPTIONS screen opens when Vexonian starts (hold button 4 while it starts if you have set START IN GAME).
Its settings are saved on the card in `.conf/VEXONIAN.CFG`.

| line | choices |
|---|---|
| SCREEN | VERTICAL: the Vectrex upright, playfield on top and the score panel below. HORIZONTAL: the Vectrex on its side, laid out as on the arcade monitor |
| SOUND | JACK: the arcade's sound, emulated, on the cartridge's audio jack. VECTREX: through the Vectrex's own sound chip and speaker; the tunes are arranged for its three voices, and the speech is rougher |
| refresh, brightness | 50 Hz is the setting the game is tuned for |
| CONTROLS | which button does what |
| CALIBRATE | the UVMC2 kit's calibration screen. STAGE W / H / X / Y there size and centre Vexonian's picture on your tube, without affecting other games |

If text looks slow or flickers more than it should, check `.conf/uvm2.cfg` on the card for `drift_x` and
`drift_y`: anything but 0 there (some calibration programs set it) makes every UVMC2 kit game draw text about a
third slower.

## Known limits

- Screens with a lot of text (the credit screen, entering initials) take the beam longer than one 50 Hz frame
  and flicker; the game itself keeps full speed.
- In SOUND VECTREX the speech is limited by the Vectrex's 4-bit sound chip.
- In SCREEN HORIZONTAL, objects at the playfield's right edge can draw slightly over the panel's edge.

## Building

```sh
git clone --recurse-submodules <this repository>
cd vexonian/third_party/uvmc2-starter-kit && ./setup.sh        # the kit's tools and the pico-sdk
cd ../../cart && make uvm2                                      # -> build_uvm2/vexonian.um2
```

The kit's `README.md` lists what `setup.sh` needs (an Arm GCC toolchain, CMake, Rust). Put your `bosco1.zip`
and `namco54.zip` in `roms/` first: the desktop tools and the checks in `scripts/check_task.py` run on them
([`roms/README.md`](roms/README.md)). `make uvm2 UVM2_USB_MONITOR=1` builds the measuring image
(`cart/tools/perfmon.py`); `make uvm2 VEX_STATUS=1` adds a timing line under the picture.

How it works and how it got here: [`docs/design.md`](docs/design.md), [`docs/plan-phase1.md`](docs/plan-phase1.md),
[`docs/handoff-performance-fidelity.md`](docs/handoff-performance-fidelity.md). What changed:
[`CHANGELOG.md`](CHANGELOG.md).

## Credits

Vexonian is by John Emmer, written with Claude and DeepSeek.

- The UVMC2 SDK and starter kit are by Dani Ferrer ([tullulah](https://github.com/tullulah)).
- The approach follows Nigel Carl Harrison's Crazy Climber for the UVMC2, and Dani Ferrer's Vector Kong.
- Multi-Z80 CPU emulator by Neil Bradley.
- FatFs by ChaN; puff by Mark Adler; the Raspberry Pi pico-sdk.
- The arcade board's behaviour was written from MAME's descriptions of it.

Bosconian © 1981 Namco (now Bandai Namco). The vector art and the Vectrex port are new work.

## License

Third-party code linked into the cartridge image, and its terms: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
Vexonian's own code and art are under the **GNU General Public License, version 3** ([`LICENSE`](LICENSE)).
Copyright 2026 John Emmer. The source of every release is at <https://github.com/emmulator/vexonian>, tagged
with its version.
