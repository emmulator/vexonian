# Phase 0 prototype

Everything here runs on a desktop, in MAME 0.289, before any cartridge code exists. It is kept in
the repo so the path from arcade video state to Vectrex vectors stays visible.

| path | what |
|---|---|
| `run-mame.sh` | runs `bosco1` in the MAME flatpak with one of the plugins below |
| `mame-plugins/vexprobe/` | proof of access: scroll registers + sprite RAM, once a second |
| `mame-plugins/vexdump/` | dumps Bosconian's video state for chosen frames: both tile layers (`$8000-$8FFF` vram + `$7800-$7FFF` shared), scroll/tile registers (write taps on all three CPUs), the 6 sprites and 12 bullets/radar dots, plus MAME's 288x224 snapshot. Writes `f<frame>.json` and a running `index.json` under `$VEXDUMP_DIR`; settings are `VEXDUMP_DIR` (output folder; unset prints one line and dumps nothing), `VEXDUMP_START` (first frame, default 0), `VEXDUMP_END` (last frame, default no limit) and `VEXDUMP_EVERY` (default 60). Example: `VEXDUMP_DIR=prototype/out/dump VEXDUMP_START=1076 VEXDUMP_END=1135 VEXDUMP_EVERY=1 prototype/run-mame.sh vexdump -video none -sound none -nothrottle -seconds_to_run 25`. While playing, run without `-video none` and use `VEXDUMP_EVERY=30`. Dumps are ROM-derived, so they stay in `prototype/out/`, which is git-ignored |
| `mame-plugins/vexplay/` | plays Bosconian from a script of timed inputs, so gameplay dumps are repeatable without a person at the keyboard. Setting `VEXPLAY_SCRIPT` is the script path (unset, unreadable or unparseable prints one line and plays nothing). Every frame an input is pressed while any step with `from <= frame <= to` lists it (and, if the step has `pulse` N, while `frame % N < N / 2`) and all other inputs are released; unknown input names warn once at load and are ignored. Example: `VEXPLAY_SCRIPT=prototype/play/round1.json VEXDUMP_DIR=prototype/out/run1 VEXDUMP_START=3100 VEXDUMP_EVERY=50 prototype/run-mame.sh vexdump,vexplay -video none -sound none -nothrottle -seconds_to_run 110` |
| `play/round1.json` | the first scripted run: coin at frame 3000, start at 3200, then up/fire and right turns, using MAME screen frame numbers (`from`/`to` inclusive) |
| `tools/atlas.py` | decodes Bosconian's 256 chars and 64 sprites into numbered sheets: `python3 tools/atlas.py --zip roms/bosco1.zip --out prototype/out/atlas`. Its output goes to `prototype/out/atlas/`, git-ignored because it is decoded from the user's ROMs |
| `tools/recon.py` | proves the memory map and graphics decode together: rebuilds every dumped frame from its `vram` plus the ROMs (chars, sprites, lookup PROM) as a 288x224 pen image and scores it against MAME's snapshot. Command: `python3 tools/recon.py prototype/out/dump --zip roms/bosco1.zip`. Writes `f<frame>.json`, `f<frame>-diff.png` (snapshot / rebuild / mismatches) and `report.json` under the dump's `recon/` folder, git-ignored because it is ROM-derived |
| `art/designs.json` | the proposed vector art (our own drawings, one per object; rotating families are one drawing turned per frame) |
| `../tools/art_sheet.py` | builds `out/art-sheet.html`: arcade pixels from YOUR romset next to the vector art, plus portrait/landscape screen mocks with stroke counts. Local only: it contains ROM graphics |
| `../tools/vector_frame.py` | P0-6: rebuilds each dumped frame as the Vexonian vector scene and counts strokes: `python3 tools/vector_frame.py prototype/out/<dump> --every 2` -> `<dump>/vector/strokes.csv`, `summary.json`, `compare.html` (arcade snapshot next to the render; local only) |
| `out/` | run output (ignored by git) |

See `../docs/plan-phase0.md` for what comes next.
