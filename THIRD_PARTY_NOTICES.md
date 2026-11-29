# Third-party notices

What Vexonian's cartridge image (`vexonian.um2`) is built from, besides its own code and art. Vexonian's own
code and art are under the GNU General Public License, version 3 (`LICENSE`), copyright 2026 John Emmer.

Checked against version 1.0.0's link map, with the UVMC2 starter kit at v1.4.19 (the pinned submodule,
`third_party/uvmc2-starter-kit`).

## Linked into the cartridge image

| component | where | author | license |
|---|---|---|---|
| UVMC2 SDK (drawing, card, options and calibration screens, jack sound) | `third_party/uvmc2-starter-kit/sdk` (submodule) | Daniel Ferrer | MIT: `sdk/LICENSE` |
| FatFs R0.16 | the SDK's `third_party/fatfs/` | ChaN | FatFs license (BSD-style, 1 clause): its `LICENSE.txt` |
| Rust crates `pio`, `num_enum` and their dependencies | fetched by cargo when the SDK builds | their authors | MIT, or MIT OR Apache-2.0 (the SDK's `THIRD_PARTY_NOTICES.md` lists them) |
| Raspberry Pi pico-sdk 2.2.0 | fetched by the kit's `setup.sh` | Raspberry Pi Ltd | BSD-3-Clause |
| newlib (the C library) and libgcc | the Arm GNU toolchain | Red Hat and others; the FSF | BSD-style licenses; GPL-3.0 with the GCC Runtime Library Exception |
| `romzip.c` | the kit's `third_party/aae/` | Daniel Ferrer | GPL-3.0, and also MIT (written solely by him for the kit) |
| `puff.c` 2.3 | the kit's `third_party/aae/` | Mark Adler | zlib license |
| **MZ80**, modified by the kit (`mz80/mz80.c`) | the kit's `third_party/aae/` | Neil Bradley | MZ80's own terms: no sale; *modified versions may not be publicly redistributed without author approval*. Required credit: "Multi-Z80 CPU emulator by Neil Bradley" (on the credits pages) |

**MZ80 in the released `vexonian.um2`.** MZ80 is not under the GPL: its own terms, in full at the top of the kit's
`third_party/aae/mz80/mz80.c`, apply to that part of the image. The copy linked is Neil Bradley's C version
(MZ80 3.4) as it reached the kit: through Tim Cottrill's AAE and Malban's PiTrex port of it, with Daniel Ferrer's
changes for the RP2350 (an idle-loop skip, a profiling hook, smaller flag tables). Vexonian does not change it.
MZ80's terms ask for the author's approval before a modified version is redistributed. It was asked for by email
on 2026-11-28; no answer had come when 1.0.0 was released. The image is distributed free of charge, with the
credit MZ80's terms ask for on the credits pages and here, as other free emulators that carry a modified MZ80 are.
If Neil Bradley answers, this notice and the release will follow what he says.

Nothing else from the kit's `third_party/aae/` is compiled into Vexonian (the rest is GPL-3.0, or early-MAME code
under the old non-commercial MAME license): only `mz80`, `romzip` and `puff` (`cart/Makefile`, `KIT_SRCS`). Taking
any other file from there would bring its license with it. The SDK's PiTrex vector font (`vpy-c/vpy.c`) is not
linked either; Vexonian's text uses the SDK's own stroke font.

## Used as documentation

The arcade board's behaviour is our own code, written from MAME's descriptions (BSD-3-Clause): `namco/galaga.cpp`,
`namco06.cpp`, `namco54.cpp` (Aaron Giles), `namco52.cpp`, `mb88xx.cpp` (Ernesto Corvi), `namco.cpp` (the WSG),
`galaga_a.cpp` (Derrick Renaud), `starfield_05xx.cpp` (R. Hildinger), `disc_flt.hxx` (K. Wilkins). Each file
that follows one names it.

The approach follows Nigel Carl Harrison's Crazy Climber port for the UVMC2 and Daniel Ferrer's Vector Kong. No
code from either is included.

## Not included

Bosconian © 1981 Namco (now Bandai Namco). Its ROMs are not included: the player brings `bosco1.zip` and,
optionally, `namco54.zip`. Nothing built from them (recordings, frame dumps, the speech samples the cartridge
makes at start-up) is in this repository or in the image. The vector art (`cart/src/art_tables.h`) is new work.
