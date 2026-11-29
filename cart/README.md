# cart/: Vexonian on the UVMC2 (Phase 1, in progress)

See `docs/plan-phase1.md`. Needs Dani Ferrer's uvmc2-starter-kit (`UVMC2_KIT`, default
`~/Development/github/tullulah/uvmc2-starter-kit`) and your own `roms/bosco1.zip` (see `roms/README.md`).

    make host                                          # build/host_run, the desktop harness
    ./build/host_run ../roms/bosco1.zip trace 1000     # main CPU PCs from reset

mz80 and romzip are used from the kit, unmodified. mz80 is by Neil Bradley: free for non-commercial use,
with credit; modified versions may not be redistributed without his approval, so this project does not
modify it.
