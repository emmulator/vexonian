# Changelog

## 1.1.0 (2026-12-01)

- The arcade board's start-up test (about 19 seconds of RAM and ROM checks, which looked like a crash) now runs
  behind the title, controls and credits pages. When it is done the board waits, so button 4 always shows the
  attract mode from its beginning. Button 4 before that shows INITIALIZING: PLEASE WAIT until it is ready.
  Above the message the player's fighter and a spy ship chase each other round a station, so the wait has
  something moving in it.
- Stations no longer hop at the edge of the screen. While a station scrolls in, the arcade has drawn only the
  near half of its core for a few frames; that half was taken for the other one, which put the whole station one
  tile (8 arcade pixels) out of place until the rest appeared.
- A station nearly gone past an edge no longer jumps to the opposite edge. With only half-hidden tiles left
  on screen, neither side counted as holding it and it was drawn on the far one. Partly visible tiles now
  count, and a station with nothing on screen is not drawn.

## 1.0.1 (2026-11-30)

- HI-SCORE in the panel now stays the saved table's 1ST. The arcade board's score chip keeps the high score
  itself and always started at 20000; the table restored from the card never reached it, so after a restart
  HI-SCORE followed any game that passed 20000, even one below the saved best.

## 1.0.0 (2026-11-29)

The first release: Bosconian's arcade program on the Vectrex, for the UVMC2 cartridge.

- The arcade board emulated on the cartridge: three Z80s (Neil Bradley's MZ80, from the UVMC2 kit), the Namco
  06xx, 50xx, 51xx custom chips, the starfield generator and the video hardware, running the player's own
  `bosco1` romset unchanged.
- New vector art for everything on screen: the ship, enemies, formations, stations, asteroids, mines,
  explosions, the radar and the score panel, drawn from the arcade's video memory each frame.
- Two layouts: SCREEN VERTICAL (the Vectrex upright, the panel below the playfield) and SCREEN HORIZONTAL (the
  Vectrex on its side, laid out as on the arcade monitor).
- Two sound paths in one image: SOUND JACK (the arcade's three-voice tunes, the 54xx noise chip's own program
  from the player's `namco54.zip` or a model of it, and the 52xx speech, at 32 kHz on the cartridge's audio jack)
  and SOUND VECTREX (arranged for the Vectrex's sound chip, speech as samples).
- 50 Hz at the arcade's full speed at the cartridge's stock 150 MHz, in both sound modes.
- The five best scores saved on the SD card.
- Title and credits pages; the UVMC2 kit's OPTIONS, CONTROLS and CALIBRATE screens, with the picture's size and
  position adjustable per game (STAGE, kit v1.4.19).
- `tools/check_roms.py`: checks a romset by CRC and packs a complete `bosco1.zip` from a split MAME set.

Built with the UVMC2 starter kit v1.4.19.
