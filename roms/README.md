# ROMs: bring your own

Vexonian runs Namco's original Bosconian program, which is copyrighted. **No ROMs are included in this
repository or in any release, and none ever will be.** This folder is where a developer's own copies go for the
desktop tools and checks; a player's copies go on the SD card (`.roms/`, see the top-level
[`README.md`](../README.md#roms-bring-your-own)).

| file | needed for | what |
|---|---|---|
| `bosco1.zip` | everything | MAME's `bosco1` set, "Bosconian - Star Destroyer (version 1, newer)", with all of its files in the one zip (a non-merged set) |
| `namco54.zip` | the 54xx sound checks (gates 33, 34), and SOUND JACK's noise effects on the cartridge | MAME's 54xx device ROM: `54xx.bin`, 1024 bytes, CRC-32 `ee7357e0` |

The other Namco custom chips (50xx, 51xx, 52xx) are modelled in our own code and need no ROM file.

Check what you have, by CRC:

```sh
python3 tools/check_roms.py                 # looks in this folder
python3 tools/check_roms.py --build roms/bosco1.zip ~/mame/roms     # pack a complete set from a split one
```

The file list, with sizes and CRCs, is in the top-level README and in `tools/check_roms.py`.

Copies or symlinks both work. Everything in this folder except this README is git-ignored. Please don't commit
ROMs or anything decoded from them (graphics, dumps, recordings, speech samples): the tools write those under
`prototype/out/`, which is ignored too.
