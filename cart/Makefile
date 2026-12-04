# Vexonian cart (Phase 1). Built against Dani Ferrer's uvmc2-starter-kit; mz80 and romzip are used
# from the kit unmodified (mz80: Neil Bradley, freeware for non-commercial use, credit required).
#   make host     -> build/host_run (desktop harness)
#   make uvm2     -> build_uvm2/vexonian.um2 (copy to the SD card; the player's bosco1.zip goes in .roms/ there)
# The kit is pinned as a submodule (third_party/uvmc2-starter-kit, with its SDK); override UVMC2_KIT to build
# against another checkout. `git submodule update --init --recursive`, then the kit's setup.sh for the pico-sdk.
UVMC2_KIT ?= $(abspath $(dir $(firstword $(MAKEFILE_LIST)))../third_party/uvmc2-starter-kit)
AAE_SRC   := $(UVMC2_KIT)/third_party/aae
ROMS      ?= ../roms/bosco1.zip

CORE_SRCS = src/cpus.c src/machine.c src/customs.c
KIT_SRCS  = $(AAE_SRC)/mz80/mz80.c $(AAE_SRC)/romzip.c $(AAE_SRC)/puff.c
HOST_CFLAGS = -std=gnu11 -O2 -Wall -Wno-unused-function -DNO_PI -DMZ80_IDLE_SKIP -DMACHINE_TRACE -Isrc -Ibuild -I$(AAE_SRC)

build/host_run: tools/host_run.c $(CORE_SRCS) src/*.h | build
	cc $(HOST_CFLAGS) tools/host_run.c $(CORE_SRCS) -w $(KIT_SRCS) -o $@

build/chip_replay: tools/chip_replay.c src/customs.c src/customs.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/chip_replay.c src/customs.c -o $@

build/star_replay: tools/star_replay.c src/starfield.c src/starfield.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/star_replay.c src/starfield.c -o $@

build/cart_sim: tools/cart_sim.c src/main.c $(CORE_SRCS) src/hiscore.c src/render.c src/hud.c src/ay_map.c src/starfield.c src/wsg.c src/noise54.c src/speech52.c src/sound_jack.c src/*.h | build
	cc $(HOST_CFLAGS) -Dmain=vex_main -I$(UVMC2_KIT)/sdk/uvm2-sdk -c src/main.c -o build/cart_sim_main.o
	cc $(HOST_CFLAGS) -I$(UVMC2_KIT)/sdk/uvm2-sdk tools/cart_sim.c build/cart_sim_main.o $(CORE_SRCS) src/hiscore.c src/render.c src/hud.c src/ay_map.c src/starfield.c src/wsg.c src/noise54.c src/speech52.c src/sound_jack.c -w $(KIT_SRCS) -o $@

build/cart_sim_jack: tools/cart_sim.c src/main.c $(CORE_SRCS) src/hiscore.c src/render.c src/hud.c src/ay_map.c src/starfield.c src/wsg.c src/noise54.c src/speech52.c src/sound_jack.c src/mb88.c src/sound54.c src/*.h | build
	cc $(HOST_CFLAGS) -Dmain=vex_main -DSOUND_JACK -I$(UVMC2_KIT)/sdk/uvm2-sdk -c src/main.c -o build/cart_sim_jack_main.o
	cc $(HOST_CFLAGS) -DSOUND_JACK -I$(UVMC2_KIT)/sdk/uvm2-sdk tools/cart_sim.c build/cart_sim_jack_main.o $(CORE_SRCS) src/hiscore.c src/render.c src/hud.c src/ay_map.c src/starfield.c src/wsg.c src/noise54.c src/speech52.c src/sound_jack.c src/mb88.c src/sound54.c -w $(KIT_SRCS) -o $@

build/wsg_replay: tools/wsg_replay.c src/wsg.c src/wsg.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/wsg_replay.c src/wsg.c -o $@

build/noise_replay: tools/noise_replay.c src/noise54.c src/noise54.h src/wsg.c src/wsg.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/noise_replay.c src/noise54.c src/wsg.c -o $@

build/sound54_replay: tools/sound54_replay.c src/sound54.c src/sound54.h src/mb88.c src/mb88.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/sound54_replay.c src/sound54.c src/mb88.c -o $@

build/speech_replay: tools/speech_replay.c src/speech52.c src/speech52.h src/noise54.c src/noise54.h src/wsg.c src/wsg.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/speech_replay.c src/speech52.c src/noise54.c src/wsg.c -o $@

build/render_replay: tools/render_replay.c src/render.c src/render.h src/art_tables.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/render_replay.c src/render.c -o $@

build/hud_replay: tools/hud_replay.c src/hud.c src/hud.h src/art_tables.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc -I$(UVMC2_KIT)/sdk/uvm2-sdk tools/hud_replay.c src/hud.c -o $@

build/ay_replay: tools/ay_replay.c src/ay_map.c src/ay_map.h | build
	cc -std=gnu11 -O2 -Wall -Wextra -Isrc tools/ay_replay.c src/ay_map.c -o $@

host: build/host_run
build:
	mkdir -p build
clean:
	rm -rf build
.PHONY: host clean

# ---- the cartridge image (the kit's uvm2.mk does the rest) ----------------------------------------
UVM2_SDK    ?= $(UVMC2_KIT)/sdk/uvm2-sdk
VPY_C_SDK   ?= $(UVMC2_KIT)/sdk/vpy-c
PITREX_INC  ?= $(UVMC2_KIT)/sdk/pitrex-sim/include
HERE        := $(abspath $(dir $(firstword $(MAKEFILE_LIST))))
UVM2_NAME    = vexonian
UVM2_SRCS    = $(addprefix $(HERE)/,src/main.c $(CORE_SRCS) src/hiscore.c src/render.c src/hud.c src/credits.c src/ay_map.c src/speech_smp.c src/starfield.c src/wsg.c src/noise54.c src/speech52.c src/sound_jack.c src/mb88.c src/sound54.c) $(KIT_SRCS)
UVM2_CC      = arm-none-eabi-gcc
UVM2_CXX     = arm-none-eabi-gcc
UVM2_OBJCOPY = arm-none-eabi-objcopy
# One image for both sound paths (SOUND JACK / VECTREX on the kit's OPTIONS screen): SOUND_JACK is always on;
# JACK=1 on the command line is accepted and changes nothing.
# -O3 and MZ80_IDLE_SKIP as the kit builds mz80 (P0-7b measured it so). ROMZIP_NO_STDIO: romzip.c on the cart.
UVM2_CFLAGS  = -mthumb -mcpu=cortex-m33 -mfloat-abi=soft -ffreestanding -O3 -std=gnu11 \
               -ffunction-sections -fdata-sections -DVPY_RP2350 -DMZ80_IDLE_SKIP -DROMZIP_NO_STDIO \
               -I$(HERE)/src -I$(AAE_SRC) -I$(UVM2_SDK) -I$(VPY_C_SDK)/include -I$(PITREX_INC) \
               -DSOUND_JACK -DUVM2_JACK_RING_TOP
# UVM2_JACK_RING_TOP: the kit's jack ring (8 KB, aligned to 8 KB) at the top of SRAM instead of in .bss, where the
# linker padded up to 8 KB in front of it and the image overflowed whenever .data crossed 0x20044000
UVM2_HZ     ?= 50
# VEX_STATUS=1: the timing line under the picture (main.c status()); off in the release image
ifeq ($(VEX_STATUS),1)
UVM2_CFLAGS += -DVEX_STATUS
endif
# the kit's OPTIONS screen without the Vectrex Studio card and its jingle (~36 KB of SRAM back)
UVM2_INTRO  ?= 0
# the romset buffer is sized from the player's zip (uvm2.mk); it is looked for in ../roms
UVM2_ROMSET_DIR ?= $(HERE)/../roms
# THE SDK MUST BE v1.4.17 OR LATER: from then on the romset is looked for in .roms/ and roms/
# (uvm2_romzip_path). 2026-11-26 an older checkout of the SDK built fine and the console said NO ROMSET.
ifeq ($(shell grep -c uvm2_romzip_path $(UVM2_SDK)/uvm2_romzip.c 2>/dev/null),)
$(error the UVMC2 SDK at $(UVM2_SDK) is missing; run git submodule update --init --recursive)
endif
ifeq ($(shell grep -c uvm2_romzip_path $(UVM2_SDK)/uvm2_romzip.c 2>/dev/null),0)
$(error the UVMC2 SDK at $(UVM2_SDK) is older than v1.4.17; update it (git submodule update --init --recursive))
endif
# The build id on the status line: the commit, + if the tree had uncommitted changes. Written to build/build_id.h
# only when it changes, so an unchanged tree does not rebuild main.c.
BUILD_ID := $(shell git -C $(HERE)/.. rev-parse --short=7 HEAD 2>/dev/null)$(shell git -C $(HERE)/.. diff --quiet HEAD 2>/dev/null || echo +)
$(shell mkdir -p $(HERE)/build && printf '#define BUILD_ID "%s"\n' '$(BUILD_ID)' > $(HERE)/build/build_id.h.new && \
        (cmp -s $(HERE)/build/build_id.h.new $(HERE)/build/build_id.h || mv $(HERE)/build/build_id.h.new $(HERE)/build/build_id.h); \
        rm -f $(HERE)/build/build_id.h.new)
UVM2_CFLAGS += -I$(HERE)/build

# The PiTrex build (make pitrex, make pitrex PITREX_BOARD=zero1): the kit's pitrex.mk needs Malban's baremetal tree
# with its libbaremetal built for both boards (PITREX_BM) and GCC 10.3 (PITREX_TOOLCHAIN). Without the tree the
# kit's include stops with an error, so the PiTrex target is only offered when the tree is there.
PITREX_BM ?= $(HOME)/projects/pitrex-baremetal
ifeq ($(wildcard $(PITREX_BM)/pitrex/lib7/libbaremetal.a),)
UVM2_NO_PITREX = 1
endif
# VEX_EXTRA: more defines for a trial build (VEX_AY_ONLY: the Vectrex's own sound chip whatever OPTIONS says)
UVM2_CFLAGS += $(VEX_EXTRA)
include $(UVM2_SDK)/uvm2.mk
