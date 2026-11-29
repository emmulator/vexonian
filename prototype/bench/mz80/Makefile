# mz80bench -- P0-7b: mz80 speed on the UVMC2 (RP2350), see src/main.c.
#
#   make uvm2    -> build_uvm2/mz80bench.um2   (copy it to the SD card and run it)
#   make host    -> build/host_bench           (same workload on the desktop)
#
# Built against Dani Ferrer's uvmc2-starter-kit (SDK, pico-sdk, and AAE's mz80 core,
# which stays in the kit: Neil Bradley's mz80 is freeware for non-commercial use).
# Point UVMC2_KIT at your clone of the kit; the ARM toolchain and the Rust target
# thumbv8m.main-none-eabi must be on PATH (see the kit's ./setup.sh --check).
UVMC2_KIT   ?= $(abspath $(dir $(firstword $(MAKEFILE_LIST)))../../../third_party/uvmc2-starter-kit)
AAE_SRC     := $(UVMC2_KIT)/third_party/aae
UVM2_SDK    ?= $(UVMC2_KIT)/sdk/uvm2-sdk
RP2350_SDK  ?= $(UVMC2_KIT)/sdk/rp2350-sdk
VPY_C_SDK   ?= $(UVMC2_KIT)/sdk/vpy-c
PITREX_INC  ?= $(UVMC2_KIT)/sdk/pitrex-sim/include
HERE        := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))

UVM2_NAME    = mz80bench
UVM2_SRCS    = $(HERE)/src/main.c $(HERE)/src/libc_min.c $(VPY_C_SDK)/vpy.c $(AAE_SRC)/mz80/mz80.c
UVM2_CC      = arm-none-eabi-gcc
UVM2_CXX     = arm-none-eabi-gcc
UVM2_OBJCOPY = arm-none-eabi-objcopy
# -O3 and -DMZ80_IDLE_SKIP exactly as Tac/Scan builds mz80, so the number transfers.
UVM2_CFLAGS  = -mthumb -mcpu=cortex-m33 -mfloat-abi=soft -ffreestanding -O3 -std=gnu11 \
               -ffunction-sections -fdata-sections -DVPY_RP2350 -DMZ80_IDLE_SKIP \
               -I$(HERE)/src -I$(AAE_SRC) -I$(VPY_C_SDK)/include -I$(PITREX_INC)
UVM2_PIO_STREAM ?= 1
UVM2_HZ ?= 50

include $(UVM2_SDK)/uvm2.mk

host:
	@mkdir -p build
	cc -std=gnu11 -O2 -w -DMZ80_IDLE_SKIP -DNO_PI -Isrc -I$(AAE_SRC) \
	   tools/host_bench.c $(AAE_SRC)/mz80/mz80.c -o build/host_bench
	./build/host_bench

clean:
	rm -rf build_uvm2 build

.PHONY: host clean
