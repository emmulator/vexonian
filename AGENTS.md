# Vexonian: notes for coding agents

Bosconian (Namco 1981) on the Vectrex: the original arcade program runs on an emulated board and new
vector art is drawn from its video state. Target: the UVMC2 (RP2350 cartridge). Version 1.0.0 runs on the
console at 50 Hz and full speed; `docs/handoff-performance-fidelity.md` section 0 is the current status.

## Layout

| path | what |
|---|---|
| `docs/design.md` | decisions: approach, ROM set, screen layout, sound modes |
| `docs/plan-phase0.md` | the phase 0 plan and the Bosconian video memory map (confirmed from MAME 0.289 source) |
| `docs/tasks/` | task specs given to agents (`phase0.md`), blocked notes; not in the public repository |
| `cart/` | the cartridge: `src/` (the emulated board, renderer, sound), `tools/` (host harnesses, `perfmon.py`), `Makefile` (`make uvm2`, `make host`) |
| `docs/handoff-performance-fidelity.md` | status, measurements and what is still open |
| `third_party/uvmc2-starter-kit` | Dani Ferrer's kit and SDK, a pinned submodule: never edited here |
| `prototype/` | MAME Lua plugins and `run-mame.sh`; `prototype/out/` is run output, git-ignored |
| `tools/` | Python tools (standard library only unless a task says otherwise); `check_roms.py` checks a romset by CRC |
| `scripts/` | `run-task.sh` (dispatch; not in the public repository), `check_task.py` (gates), `gate_ref.py` (the gates' reference: tools never import it) |
| `roms/` | the user's own romsets, git-ignored |

## ROMs

The arcade ROMs are copyrighted and are never part of this repository. Everyone supplies their own MAME
romsets in `roms/` (see `roms/README.md`). Nothing ROM-derived (decoded graphics, dumps, snapshots) is
committed: tools write it under `prototype/out/`.

## Conventions

- Python 3, standard library, no third-party packages unless a task allows one.
- Commits: one per task, subject = the task's title; no Co-Authored-By or other attribution trailers.

## Other people's code

`~/Development/gitlocal/nigel-harrison/crazyclimber-uvmc2` (Nigel Harrison's Crazy Climber port) has no license:
read it for ideas only, never copy code from it. Third-party code we use comes from its original source with its
own terms (for example the mz80 Z80 core from tullulah/uvmc2-starter-kit `third_party/aae/mz80`, which requires a
credit line inside the program).
