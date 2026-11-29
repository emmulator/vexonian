/* cpus.h -- Bosconian's three Z80s on one mz80 (unmodified, as the UVMC2 kit ships it).
 *
 * mz80 has a single global context and reads data and the stack straight from z80Base[], so
 * the shared RAM cannot be a handler: each CPU has its own image, and the shared range
 * $7800-$8FFF is copied from the outgoing CPU's image to the incoming one at every switch
 * (docs/plan-phase1.md, decision 1). Only one CPU runs at a time, so this is exact. */
#ifndef VEX_CPUS_H
#define VEX_CPUS_H
#include "mz80/mz80.h"

enum { CPU_MAIN = 0, CPU_SUB = 1, CPU_SUB2 = 2, NCPU = 3 };
#define SHARED_LO 0x7800u
#define SHARED_N  0x1800u            /* $7800-$8FFF */

/* Each image covers $0000-$98FF only: Bosconian's map ends at $9877, and machine.c sends every access
 * above $98FF to a handler that counts it (mach.high_hits; 0 over all three recordings). That keeps the
 * three images at 3 x 39 KB instead of 3 x 64 KB, which is what lets the cart image fit (2026-11-26:
 * SDK v1.4.18 overflowed RAM by 20 KB with 64 KB images). */
#define CPU_MEM_N 0x9900u
extern UINT8 cpu_mem[NCPU][CPU_MEM_N];
extern UINT8 shared_ram[SHARED_N];
/* The stack windows: addresses the CPUs reach with SP (push, pop, call, ret, interrupts), which mz80 accesses
 * through each CPU's own image (z80Base + SP), never through the handlers. They stay in the CPU images, out of
 * shared_ram's handler ranges, and are copied from the outgoing CPU's image to the incoming one's at every
 * hand-over -- as the whole 6 KB used to be. SP measured every slice over all three recordings (2026-11-26):
 * main $87Fx (boot), $7AEx-$7B0x and $801x-$804x; sub $7F8x-$7FCx; sub2 $7FEx-$800x. Each window has a
 * 64-byte margin below the deepest SP seen. */
#define STACK_WINDOWS { { 0x7AA0, 0x7B0F }, { 0x7F40, 0x804F }, { 0x87B0, 0x87FF } }
extern struct mz80context cpu_ctx[NCPU];
extern int cpu_cur;                   /* the CPU whose context is live in mz80, or -1 */
extern unsigned long cpu_switches;

/* load bosco1's program ROMs from an open zip; returns 0 or a RA_ROMZIP_* error, and the
 * failing member name in *bad */
int cpus_load(void *jzfile, const char **bad);
void cpus_reset(void);
void cpus_select(int i);              /* make CPU i live (saves the previous one, copies shared RAM) */
unsigned cpus_pc(void);               /* PC of the live CPU */
#endif
