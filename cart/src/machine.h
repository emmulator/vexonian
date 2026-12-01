/* machine.h -- Bosconian's hardware around the three Z80s (P1-3).
 * Facts from MAME 0.289 namco/galaga.cpp and namco06.cpp (BSD-3-Clause), used as documentation. */
#ifndef VEX_MACHINE_H
#define VEX_MACHINE_H
#include <stdint.h>

#define CPU_HZ          3072000u
#define CYCLES_PER_LINE 192u                  /* 384 pixel clocks at 6.144 MHz */
#define LINES           264u
#define CYCLES_PER_FRAME (CYCLES_PER_LINE * LINES)   /* 50,688: 60.606 Hz */
extern unsigned VBLANK_LINE;   /* 240 on the real board; a variable while P1-3 calibrates */

struct x06 {                                  /* one Namco 06xx interface */
    uint8_t  ctrl;
    uint8_t  active;                          /* NMI clock running */
    uint8_t  stretch;                         /* read mode: the first NMI is suppressed */
    int      cpu;                             /* the CPU it interrupts */
    uint32_t base;                            /* CPU cycles per 06xx clock: 64 or 512 */
    uint64_t period, next;                    /* NMI period and next NMI time, in CPU cycles */
};

struct machine_state {
    uint8_t dswa, dswb;
    uint8_t wsg[32];
    uint8_t misclatch[8];   /* Q0 main IRQ enable, Q1 sub IRQ enable, Q2 sub2 NMI off, Q3 run sub/sub2/customs */
    uint8_t videolatch[8];
    uint8_t radarattr[16];
    uint8_t scrollx, scrolly, starcontrol, starclr;
    struct x06 x[2];
    uint8_t irq[3];         /* IRQ line held, per CPU */
    uint64_t clk[3];        /* each CPU's own clock, in cycles since reset */
    uint64_t now;           /* the scheduler's time: every CPU has reached it */
    uint64_t next_sub2_nmi;
    uint32_t frame;         /* frames completed (= MAME's frame number of the next frame) */
    uint32_t quantum;       /* cycles each CPU runs before the next one gets a turn */
    unsigned long nmis[3], irqs[3], noise_bytes, speech_bytes;
    uint8_t noise[32];      /* 54xx bytes since the caller last cleared noise_n (sound mapping); recordings peak at 17 a frame */
    uint8_t noise_n;
    uint8_t speech[8];      /* 52xx bytes since the caller last cleared speech_n (speech52); dropped when full */
    uint8_t speech_n;
    unsigned long high_hits;   /* accesses above $98FF (outside the CPU images): must stay 0 */
};
extern struct machine_state mach;

/* Wait loops whose rest-of-slice mz80 may skip (the kit's MZ80_IDLE_SKIP; it charges the cycles in full).
 * Safe only for a loop that nothing inside the slice can end: with this scheduler that includes loops on
 * shared RAM written by another CPU, whose writes only appear at a hand-over. 0 = none. */
extern unsigned machine_idle_pc[3];
/* 1: fast-forward three wait loops exactly (machine.c, "wait loops, fast-forwarded exactly"); the cycles skipped */
extern int machine_ffwd;
extern unsigned long machine_ffwd_cycles;
extern void (*machine_progress)(int cpu);
void machine_reset(uint32_t quantum);
/* run until the next vblank; in0/in1 are the frame's input ports (active low, as MAME's) */
void machine_run_frame(uint8_t in0, uint8_t in1);
/* the shared RAM $7800-$8FFF as the CPUs see it now */
const uint8_t *machine_shared(void);
/* the same buffer, writable (the high-score table is restored into it) */
uint8_t *machine_ram(void);
/* The 50xx score chip keeps the high score itself: the program sets it once, to the ROM's 20000 (command $50 at
 * start-up), and from then on the chip raises it and flags "new high score", which is what makes the HI-SCORE
 * display follow the player. A table restored from the card has to reach the chip too, or the display stops
 * matching 1ST as soon as a game passes 20000 (console 2026-11-30). bcd: 6 BCD digits. */
void machine_set_high_score(uint32_t bcd);
void machine_run_partial(uint64_t t);   /* run toward cycle t inside the current frame (quantum grid) */
uint64_t machine_frame_end(void);       /* the cycle at which the current frame completes */
#endif
