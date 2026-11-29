/* workload.h -- P0-7b: a fixed Z80 workload for timing mz80, shared by the cart
 * (src/main.c) and the desktop harness (tools/host_bench.c).
 *
 * WHY THIS SHAPE. The MAME traces (docs/plan-phase0.md, P0-7a) show Bosconian's busiest
 * CPU walking an object list with IX every frame. So the loop below walks 74 records of
 * 8 bytes with IX, adds velocities, tests a bound, and calls a small subroutine that
 * bumps a table entry through HL: indexed loads and stores, CALL/RET, PUSH/POP, DJNZ.
 * It is our own code, not Bosconian's: no ROM is involved.
 *
 * WHY THE HANDLER TABLES. mz80 walks the whole read or write handler list on every
 * memory access that is not a fetch. Bosconian's map has about 6 read and 10 write
 * ranges (06xx, DIP switches, WSG, latches, scroll, starfield; MAME namco/galaga.cpp),
 * so the same number of ranges is registered here. None of them is hit by the loop,
 * which is the common case in the game too: almost every access is plain RAM. */
#ifndef VEX_WORKLOAD_H
#define VEX_WORKLOAD_H

#include "mz80/mz80.h"

/* One Bosconian frame of all three CPUs at full speed, no idle skipping:
 * 3.072 MHz / 60.606 Hz = 50,688 T-states per CPU per frame. */
#define BOSCO_T_PER_CPU_FRAME 50688u
#define BOSCO_T_PER_FRAME     (3u * BOSCO_T_PER_CPU_FRAME)

static const unsigned char vex_program[] = {
    /* 0000 */ 0x31, 0x00, 0x80,             /* LD SP,$8000 */
    /* 0003 */ 0xDD, 0x21, 0x00, 0x40,       /* outer: LD IX,$4000 */
    /* 0007 */ 0x06, 0x4A,                   /* LD B,74 */
    /* 0009 */ 0x11, 0x08, 0x00,             /* LD DE,8 */
    /* 000C */ 0xDD, 0x7E, 0x00,             /* loop: LD A,(IX+0) */
    /* 000F */ 0xDD, 0x86, 0x02,             /* ADD A,(IX+2) */
    /* 0012 */ 0xDD, 0x77, 0x00,             /* LD (IX+0),A */
    /* 0015 */ 0xDD, 0x7E, 0x01,             /* LD A,(IX+1) */
    /* 0018 */ 0xDD, 0x86, 0x03,             /* ADD A,(IX+3) */
    /* 001B */ 0xDD, 0x77, 0x01,             /* LD (IX+1),A */
    /* 001E */ 0xFE, 0xE0,                   /* CP $E0 */
    /* 0020 */ 0x38, 0x04,                   /* JR C,+4 -> 0026 */
    /* 0022 */ 0xAF,                         /* XOR A */
    /* 0023 */ 0xDD, 0x77, 0x03,             /* LD (IX+3),A */
    /* 0026 */ 0xCD, 0x40, 0x00,             /* CALL $0040 */
    /* 0029 */ 0xDD, 0x19,                   /* ADD IX,DE */
    /* 002B */ 0x10, 0xDF,                   /* DJNZ loop (000C) */
    /* 002D */ 0x21, 0x00, 0x50,             /* LD HL,$5000 */
    /* 0030 */ 0x34,                         /* INC (HL)  -- pass counter */
    /* 0031 */ 0x18, 0xD0,                   /* JR outer (0003) */
    /* 0033 */ 0,0,0,0,0,0,0,0,0,0,0,0,0,
    /* 0040 */ 0xC5,                         /* sub: PUSH BC */
    /* 0041 */ 0x21, 0x00, 0x48,             /* LD HL,$4800 */
    /* 0044 */ 0xDD, 0x7E, 0x04,             /* LD A,(IX+4) */
    /* 0047 */ 0xE6, 0x1F,                   /* AND $1F */
    /* 0049 */ 0x4F,                         /* LD C,A */
    /* 004A */ 0x06, 0x00,                   /* LD B,0 */
    /* 004C */ 0x09,                         /* ADD HL,BC */
    /* 004D */ 0x7E,                         /* LD A,(HL) */
    /* 004E */ 0x3C,                         /* INC A */
    /* 004F */ 0x77,                         /* LD (HL),A */
    /* 0050 */ 0xC1,                         /* POP BC */
    /* 0051 */ 0xC9,                         /* RET */
};

static unsigned vex_io_hits;   /* stays 0 unless the workload strays into an I/O range */
static UINT8 vex_rd(UINT32 a, struct MemoryReadByte *p) { (void)a; (void)p; vex_io_hits++; return 0xFF; }
static void vex_wr(UINT32 a, UINT8 d, struct MemoryWriteByte *p) { (void)a; (void)d; (void)p; vex_io_hits++; }

static struct MemoryReadByte vex_reads[] = {
    {0x6800, 0x6807, vex_rd, 0}, {0x7000, 0x70FF, vex_rd, 0}, {0x7100, 0x7100, vex_rd, 0},
    {0x9000, 0x90FF, vex_rd, 0}, {0x9100, 0x9100, vex_rd, 0}, {0xA000, 0xFFFF, vex_rd, 0},
    {(UINT32)-1, (UINT32)-1, 0, 0},
};
static struct MemoryWriteByte vex_writes[] = {
    {0x6800, 0x681F, vex_wr, 0}, {0x6820, 0x6827, vex_wr, 0}, {0x6830, 0x6830, vex_wr, 0},
    {0x7000, 0x70FF, vex_wr, 0}, {0x7100, 0x7100, vex_wr, 0}, {0x9000, 0x90FF, vex_wr, 0},
    {0x9100, 0x9100, vex_wr, 0}, {0x9800, 0x980F, vex_wr, 0}, {0x9810, 0x9820, vex_wr, 0},
    {0x9830, 0x9840, vex_wr, 0},
    {(UINT32)-1, (UINT32)-1, 0, 0},
};
static struct z80PortRead  vex_in[]  = { {(UINT16)-1, (UINT16)-1, 0, 0} };
static struct z80PortWrite vex_out[] = { {(UINT16)-1, (UINT16)-1, 0, 0} };

static UINT8 vex_mem[0x10000];
static struct mz80context vex_ctx;

static void vex_setup(void)
{
    unsigned i;
    for (i = 0; i < sizeof vex_mem; i++) vex_mem[i] = 0;
    for (i = 0; i < sizeof vex_program; i++) vex_mem[i] = vex_program[i];
    /* 74 records: position, velocity, a type byte; fixed pseudo-random fill */
    for (i = 0; i < 74 * 8; i++) vex_mem[0x4000 + i] = (UINT8)(i * 37u + 11u);
    for (i = 0; i < sizeof vex_ctx; i++) ((unsigned char *)&vex_ctx)[i] = 0;
    vex_ctx.z80Base = vex_mem;
    vex_ctx.z80MemRead = vex_reads;
    vex_ctx.z80MemWrite = vex_writes;
    vex_ctx.z80IoRead = vex_in;
    vex_ctx.z80IoWrite = vex_out;
    vex_ctx.z80intAddr = 0x38;
    vex_ctx.z80nmiAddr = 0x66;
    mz80SetContext(&vex_ctx);
    mz80init();
    mz80reset();
    mz80GetElapsedTicks(1);
}

#endif
