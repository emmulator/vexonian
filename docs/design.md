# Vexonian design decisions

Decisions made before anything was built (2026-11-25), kept as the record of why. Where 1.0.0 differs (two sound
modes in one image, not three; the UVMC2 only), the top-level `README.md` is current.

## Approach

Emulate the arcade board and run the real ROM (three Z80s plus the Namco 50xx/51xx/52xx/54xx
customs), and replace the raster video with a renderer that reads tile, sprite and radar state
each frame and draws vector outlines. Template: the Crazy Climber UVMC2 port
(`~/Games/UVMC2/crazyclimber_uvmc2-SD-card.zip`, source included). Fallback if the emulated CPUs
don't fit the UVMC2 budget: static Z80-to-C translation (the Vector Kong route).

## ROM set

Start with MAME `bosco1` (version 1, newer). Only the main-CPU program chips differ between
`bosco1`, `bosco1o`, `bosco3` and `bosco` (version 5), so keep the ROM table per set to allow
adding the others later. `bosco` (v5) is not available yet: its six `bos5_*` chips are missing.

## Screen layout

- **Default, portrait (Vectrex upright):** the playfield fills the top of the screen; score,
  remaining ships and radar go in a strip along the bottom.
- **Optional landscape mode (Vectrex on its side):** everything in its original place, with the
  playfield left and the score/radar panel on the right, as on the arcade monitor.

## Sound

Three modes, chosen in the options and saved, as in Crazy Climber's `cc_sound.c`:

- **JACK (UVMC2 audio out):** the original sound, emulated in software and mixed at the jack's
  32 kHz: Namco's 3-voice waveform chip (music, effects), the 54xx noise (explosions) and the
  52xx speech samples from the romset ("Alert! Alert!", "Condition red", "Blast off").
- **SPEAKER (Vectrex only):** the waveform voices mapped onto the Vectrex AY's square-wave
  channels (pitch kept, timbre approximated), the 54xx noise on the AY noise channel, and the
  speech through the SDK's injected-sample path on one channel. Goes through `v_writePSG`, so
  this is also the PiTrex sound path.
- **OFF.**

Default to SPEAKER when the board has no jack (`uvm2_jack_init()` returns 0) and on PiTrex.
JACK and SPEAKER are both kept as first-class options (user decision 2026-11-25, after the P0-8
listening test): neither replaces the other.

## Phase 0

Prototype the vector art and the memory decoding as a MAME Lua plugin on the desktop (10yard
vectorkong style) before any cartridge code. It also measures lines per frame against the 50 Hz
budget.

## Open questions

- License (depends on what is reused: AAE's mz80 core, the UVMC2 SDK, the Crazy Climber code).
- ~~How close the SPEAKER mapping can get~~: settled by P0-8, better than expected (see the plan's results).
- Whether the Namco customs are emulated from their ROM dumps or replaced by C equivalents.
