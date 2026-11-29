/* cpus.c -- see cpus.h. ROM layout from MAME 0.289 namco/galaga.cpp, ROM_START( bosco1 ). */
#include <string.h>
#include <stdint.h>
#include "cpus.h"
#include "romzip.h"

UINT8 cpu_mem[NCPU][CPU_MEM_N];
UINT8 shared_ram[SHARED_N];          /* $7800-$8FFF for all three CPUs (bosco_reads/writes' first entries) */
struct mz80context cpu_ctx[NCPU];
int cpu_cur = -1;
unsigned long cpu_switches;

static const struct { int cpu; const char *name; unsigned addr; } ROMS[] = {
    { CPU_MAIN, "bos1_1.3n",  0x0000 }, { CPU_MAIN, "bos1_2.3m",  0x1000 },
    { CPU_MAIN, "bos1_3.3l",  0x2000 }, { CPU_MAIN, "bos1_4b.3k", 0x3000 },
    { CPU_SUB,  "bos1_5c.3j", 0x0000 }, { CPU_SUB,  "bos1_6.3h",  0x1000 },
    { CPU_SUB2, "bos1_7.3e",  0x0000 },
};

/* The memory map is the same for all three CPUs (bosco_map); machine.c fills these in. */
extern struct MemoryReadByte  bosco_reads[];
extern struct MemoryWriteByte bosco_writes[];
static struct z80PortRead  no_in[]  = { {(UINT16)-1, (UINT16)-1, 0, 0} };
static struct z80PortWrite no_out[] = { {(UINT16)-1, (UINT16)-1, 0, 0} };

int cpus_load(void *jz, const char **bad)
{
    unsigned i;
    memset(cpu_mem, 0, sizeof cpu_mem);
    for (i = 0; i < sizeof ROMS / sizeof ROMS[0]; i++) {
        unsigned long got = 0;
        int e = romzip_load_named((JZFile *)jz, ROMS[i].name, cpu_mem[ROMS[i].cpu] + ROMS[i].addr, 0x1000, &got);
        if (e == 0 && got != 0x1000) e = RA_ROMZIP_READ_ERROR;
        if (e) { if (bad) *bad = ROMS[i].name; return e; }
    }
    return 0;
}

/* mz80init() is NOT called. All it does is malloc two 128 KB flag tables -- which the kit's mz80 never
 * reads (it computes those flags: mz80_addadc_idx / mz80_subsbc_idx) -- and the cart has ~34 KB of RAM
 * free, so the pico-sdk's malloc panicked: the red LED right after "STARTING Z80S" (console, 2026-11-26). */
void cpus_reset(void)
{
    int i;
    cpu_cur = -1;
    for (i = 0; i < NCPU; i++) {
        memset(&cpu_ctx[i], 0, sizeof cpu_ctx[i]);
        cpu_ctx[i].z80Base = cpu_mem[i];
        cpu_ctx[i].z80MemRead = bosco_reads;
        cpu_ctx[i].z80MemWrite = bosco_writes;
        cpu_ctx[i].z80IoRead = no_in;
        cpu_ctx[i].z80IoWrite = no_out;
        mz80SetContext(&cpu_ctx[i]);
        mz80reset();
        mz80GetContext(&cpu_ctx[i]);
    }
    for (i = 1; i < NCPU; i++) memset(cpu_mem[i] + SHARED_LO, 0, SHARED_N);
    memset(shared_ram, 0, sizeof shared_ram);
    cpu_switches = 0;
}

void cpus_select(int i)
{
    if (i == cpu_cur) return;
    if (cpu_cur >= 0) {
        static const uint16_t w[3][2] = STACK_WINDOWS;
        mz80GetContext(&cpu_ctx[cpu_cur]);
        for (int k = 0; k < 3; k++)
            memcpy(cpu_mem[i] + w[k][0], cpu_mem[cpu_cur] + w[k][0], (size_t)(w[k][1] - w[k][0] + 1));
    }
    mz80SetContext(&cpu_ctx[i]);
    cpu_cur = i;
    cpu_switches++;
}

unsigned cpus_pc(void)
{
    struct mz80context c;
    mz80GetContext(&c);
    return c.z80pc & 0xFFFF;
}
