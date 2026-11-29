# Bosconian object catalogue (P0-5, first pass)

From 557 frame dumps of two played rounds (bosco1, `prototype/out/play1`, one dump every 30 frames,
2026-11-25), plus the attract-mode score table. Tile codes are playfield codes (`$8400-$87FF`); sprite codes are
`(byte at $83D4+2n) >> 2`. "Colour" is `attr & 0x3F`.

## Sprites (moving ships): confirmed

| codes | object | notes |
|---|---|---|
| 0-5 | player fighter | pairs: 0/1 up, 2/3 diagonal, 4/5 sideways (two animation frames each); flips give 8 directions |
| 8-14 | E-type (70 pts) | 7 frames, nose up to nose left in 15 degree steps; flips give 24 directions |
| 16-22 | I-type (50 pts) | 7 frames, nose up to nose right |
| 24-30 | P-type (60 pts) | 7 frames, apex up to apex left |
| 32-38 | spy ship (mystery) | 7 frames, nose up to nose left |
| 40-42 | small explosion | growing burst |
| 44-49 | score pop-ups | 200, 400, 800, 500, 1000, 1500 |
| 52-63 | big explosion / debris | seen once each in play |
| 6, 7, 15, 23 | "GAME OVER" letters | |

Only six hardware sprites exist, and every-2nd-frame dumps of rounds 1-3 never show more than six visible at once
(six in 68 of 4,623 frames; usually 1-3), so the renderer never needs more than six sprite objects. I-types are
also launched from stations (see the core below), which is why the score table files them under "MISSILE".

## Playfield tiles

- **36** is blank (space). Tiles with **colour 0** are blanked copies (the game erases by writing colour 0),
  so treat them as empty.
- **Text** uses the font, codes 0-35 (digits, then A-Z).
- **Cosmo-mine:** one 2x2 group, codes **176 177 / 178 179**, colour 5.
- **Asteroids:** three 2x2 shapes, colour 6: **180-183**, **184-187**, **188-191**.
- **Probably the asteroid/mine hit:** codes **112-123** (2x2 groups, colour 10), seen only 9 times; not confirmed.
- **Station explosion:** codes **64-175** in 4x4 bursts (a 2x2 arrangement of bursts covers the station).

## Space stations

Two facings, each with its own tile set. Each pod is a 2x2 tile group. Rows and columns below are tile
positions in the station's bounding box; `.` = empty.

**Vertical facing** (8 rows x 9 columns; mouths top and bottom: column 4 is empty except at the core):

    .   .   192  192  .    192  192  .   .
    .   .   208  210  .    209  211  .   .
    .   212 213  214  .    214  213  212 .
    192 209 215  216  CORE 217  215  209 192
    192 210 215  216  CORE 217  215  209 196
    .   218 213  219  .    219  213  218 .
    .   .   208  209  .    209  208  .   .
    .   .   192  196  .    192  196  .   .

- The **core** (column 4, rows 3-4) is the missile bay. Measured from two recorded sessions replayed with a dump
  every 2nd frame (`prototype/out/inp/session1.inp`, `session2.inp`):
  - **251** is the resting core (most of the time).
  - A launch cycle is **248** (a solid panel across the core, ~16 frames) -> **249** (narrower, 40) -> **250**
    (narrower still, 40) -> back to **251**; about 16 frames later an **I-type** comes out of the core. So the
    panel phase, ~96 frames (1.6 s), is the warning.
  - Round 1 only shows 2-frame blips of 248; full cycles start in round 2.
- **Shot pods** are replaced by fragment tiles **228-238** (the white broken shapes), so the arcade shows a
  broken pod, not a gap, which matches the art's half-pod.

**Horizontal facing** (9 rows x 8 columns, single pods top and bottom, pairs on each side): built from codes
**192-207, 221, 222** with the core on the middle row (**243** seen). Only 4 complete samples (round 1 of the
first play dump); none in the recorded sessions (rounds 1-3), so it probably appears more in later rounds. Its
door and fragment tiles are not catalogued yet.

## Still to do

- The horizontal facing's door and fragment tiles: needs a recording that reaches later rounds.
- Formation leader and the "condition" changes (radar panel tiles, `$8000-$83FF`).
