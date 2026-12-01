/* machine.c -- Bosconian's memory map, latches, interrupts, the two 06xx interfaces and the scheduler that
 * shares time between the three Z80s (P1-3). Facts from MAME 0.289 namco/galaga.cpp and namco06.cpp
 * (BSD-3-Clause), used as documentation; the code is our own.
 *
 * TIME. One clock for all three CPUs (3.072 MHz). The scheduler gives each CPU `quantum` cycles in turn.
 * mz80 reports elapsed cycles only when a slice ends, so a write that has to happen at a precise moment
 * (a 06xx control write starts that interface's NMI clock) ends the slice early with mz80ReleaseTimeslice():
 * the time is then exact to the instruction.
 *
 * INTERRUPTS.
 *   vblank (line 240): main IRQ if Q0, sub IRQ if Q1 (level: held until the CPU clears the enable bit).
 *   sub2: NMI at lines 64 and 192 while Q2 is 0.
 *   06xx_0 -> main NMI, 06xx_1 -> sub NMI, one per 06xx period while its clock runs (the first one skipped
 *   in read mode); each NMI is when the CPU moves one byte to or from the selected custom chip. */
#include <string.h>
#include "cpus.h"
#include "machine.h"
#include "customs.h"

struct machine_state mach;
void (*machine_progress)(int cpu);                  /* after every slice (cart bring-up: shows a frame that never ends) */
#ifdef MACHINE_TRACE                       /* host debugging only (the host build defines it) */
#include <stdio.h>
FILE *machine_trace;                       /* per-instruction trace of the main CPU */
unsigned machine_trace_from, machine_trace_to;
void (*machine_slice_hook)(int cpu, unsigned pc);   /* host profiling: where each slice ended */
#define TRACING(c) (machine_trace && (c) == CPU_MAIN && mach.frame >= machine_trace_from && mach.frame <= machine_trace_to)
#endif

unsigned VBLANK_LINE = 240;
#define SUB2_NMI_A 88u    /* raster line 64, counted from the start of vblank (line 240 of 264) */
#define SUB2_NMI_B 216u   /* raster line 192 */
int SNAP_OFFSET = 0;           /* calibration hook: cycles after the boundary at which a frame is "done" */
unsigned START_DELAY = 0;      /* calibration hook; 0 matches MAME's RAM through boot (P1-3) */
static struct c50xx c50[2];
/* Per-CPU idle PCs for the kit's mz80 idle skip (0 = none; see machine.h). */
unsigned machine_idle_pc[3];
extern void mz80_set_idle_pc(UINT32 pc);
/* Writes to the 06xx interfaces, in order. MAME applies them through its scheduler (namco06.cpp: synchronize()),
 * which ends the writing CPU's timeslice, so they take effect after the writing instruction: the slice is ended
 * with mz80ReleaseTimeslice() and the queue applied then, at an exact time. The first NMI then waits for the
 * 06xx's next clock edge; X06_PHASE aligns those edges with MAME's (calibrated against its trace, P1-3). */
int X06_PHASE = 24;           /* calibrated: 16-34 all match MAME's trace through frame 856; the middle is used */
int NMI_ACCEPT_CYCLES = 11;
int IRQ_ACCEPT_CYCLES = 13;    /* IM 1 acknowledge; mz80int() charges nothing (MAME: 0038 runs 20 cycles after vblank) */
static struct { uint8_t n, ctrl, data; } wq[64];
static unsigned wq_len;
static uint8_t ctrl_value[2];
static uint8_t release_pending;   /* Q3 rose during a slice: reset sub/sub2 once the slice has ended */

/* optional trace of the same accesses the vexio plugin logs (host only; NULL on the cart) */
void (*machine_io_log)(int cpu, int write, unsigned addr, unsigned data);
#define IOLOG(w, a, d) do { if (machine_io_log) machine_io_log(cpu_cur, (w), (a), (d)); } while (0)

static void w_rom(UINT32 a, UINT8 d, struct MemoryWriteByte *p) { (void)a; (void)d; (void)p; }

static UINT8 r_dsw(UINT32 a, struct MemoryReadByte *p)
{
    unsigned off = a - 0x6800;
    (void)p;
    UINT8 v = (UINT8)(((mach.dswb >> off) & 1) | (((mach.dswa >> off) & 1) << 1));
    IOLOG(0, a, v);
    return v;
}

static void reset_cpu(int c)
{
    int was = cpu_cur;
    cpus_select(c);
    mz80reset();
    mz80GetContext(&cpu_ctx[c]);
    if (was >= 0) cpus_select(was);
    mach.irq[c] = 0;
}

static void w_6800(UINT32 a, UINT8 d, struct MemoryWriteByte *p)
{
    (void)p;
    if (a <= 0x681F) { mach.wsg[a - 0x6800] = d & 0x0F; return; }
    if (a <= 0x6827) {
        IOLOG(1, a, d);
        unsigned q = a - 0x6820;
        uint8_t old = mach.misclatch[q], v = d & 1;
        mach.misclatch[q] = v;
        if (q == 0 && !v) mach.irq[CPU_MAIN] = 0;
        if (q == 1 && !v) mach.irq[CPU_SUB] = 0;
        if (q == 3 && v && !old) {            /* sub, sub2 and the customs leave reset */
            /* switching mz80's context inside a handler would corrupt the running CPU: end the slice */
            release_pending = 1;              /* applied at the end of the slice, like MAME's input-line change */
            c51xx_reset(); c50xx_reset(&c50[0]); c50xx_reset(&c50[1]);
        }
        return;
    }
    /* $6830 watchdog: ignored */
}

static UINT8 r_06xx(UINT32 a, struct MemoryReadByte *p)
{
    int n = a >= 0x9000;
    struct x06 *x = &mach.x[n];
    (void)p;
    if ((a & 0xFF) == 0 && (a & 0x0F00) == 0x0100) { IOLOG(0, a, x->ctrl); return x->ctrl; }   /* $7100 / $9100 */
    if (!(x->ctrl & 0x10)) { IOLOG(0, a, 0); return 0; }              /* read in write mode */
    uint8_t r = 0xFF;
    if (n == 0) {
        if (x->ctrl & 0x01) r &= c51xx_read();
        if (x->ctrl & 0x04) r &= c50xx_read(&c50[0]);
    } else {
        if (x->ctrl & 0x01) r &= c50xx_read(&c50[1]);
    }
    IOLOG(0, a, r);
    return r;
}

static void w_06xx(UINT32 a, UINT8 d, struct MemoryWriteByte *p)
{
    (void)p;
    IOLOG(1, a, d);
    if (wq_len < sizeof wq / sizeof wq[0]) {
        wq[wq_len].n = a >= 0x9000;
        wq[wq_len].ctrl = (a & 0x0F00) == 0x0100;
        wq[wq_len].data = d;
        wq_len++;
    }
    mz80ReleaseTimeslice();
}

static void apply_data(int n, uint8_t d)
{
    struct x06 *x = &mach.x[n];
    if (x->ctrl & 0x10) return;                      /* write in read mode */
    if (n == 0) {
        if (x->ctrl & 0x01) c51xx_write(d);
        if (x->ctrl & 0x04) c50xx_write(&c50[0], d);
        if (x->ctrl & 0x08) {                        /* 54xx: kept for the sound mapping (ay_map) */
            if (mach.noise_n < sizeof mach.noise) mach.noise[mach.noise_n++] = d;
            mach.noise_bytes++;
        }
    } else {
        if (x->ctrl & 0x01) c50xx_write(&c50[1], d);
        if (x->ctrl & 0x02) {                        /* 52xx: kept for the sound mapping (speech52) */
            if (mach.speech_n < sizeof mach.speech) mach.speech[mach.speech_n++] = d;
            mach.speech_bytes++;
        }
    }
}

static void apply_ctrl(int n, uint64_t t)
{
    struct x06 *x = &mach.x[n];
    uint8_t d = ctrl_value[n];
    x->ctrl = d;
    if (!(d & 0xE0)) { x->active = 0; return; }
    if (n == 0) {
        if (d & 0x01) c51xx_select(d);
        if (d & 0x04) c50xx_select(&c50[0], d);
    } else {
        if (d & 0x01) c50xx_select(&c50[1], d);
    }
    x->active = 1;
    x->stretch = (d & 0x10) != 0;
    x->period = (uint64_t)x->base << ((d >> 5) & 7);
    /* the next rising edge of the 06xx's own clock */
    x->next = ((t + X06_PHASE) / x->base + 1) * x->base - X06_PHASE;
    if (x->stretch) x->next += x->period;
}

static void apply_writes(uint64_t t)
{
    for (unsigned i = 0; i < wq_len; i++) {
        if (wq[i].ctrl) { ctrl_value[wq[i].n] = wq[i].data; apply_ctrl(wq[i].n, t); }
        else apply_data(wq[i].n, wq[i].data);
    }
    wq_len = 0;
}

static void w_9800(UINT32 a, UINT8 d, struct MemoryWriteByte *p)
{
    (void)p;
    if (a <= 0x980F) mach.radarattr[a - 0x9800] = d;
    else if (a == 0x9810) mach.scrollx = d;
    else if (a == 0x9820) mach.scrolly = d;
    else if (a == 0x9830) mach.starcontrol = d;
    else if (a == 0x9840) mach.starclr = 1;
    else if (a >= 0x9870 && a <= 0x9877) { IOLOG(1, a, d); mach.videolatch[a - 0x9870] = d & 1; }
}

/* above the CPU images (cpus.h CPU_MEM_N): nothing is there on the board; count it, read open bus */
static UINT8 r_high(UINT32 a, struct MemoryReadByte *p) { (void)a; (void)p; mach.high_hits++; return 0xFF; }
static void w_high(UINT32 a, UINT8 d, struct MemoryWriteByte *p) { (void)a; (void)d; (void)p; mach.high_hits++; }

struct MemoryReadByte bosco_reads[] = {
    /* first: shared RAM outside the stack windows (cpus.h), read in place from the one buffer */
    { 0x7800, 0x7A9F, 0, shared_ram + 0x0000 }, { 0x7B10, 0x7F3F, 0, shared_ram + 0x0310 },
    { 0x8050, 0x87AF, 0, shared_ram + 0x0850 }, { 0x8800, 0x8FFF, 0, shared_ram + 0x1000 },
    { 0x6800, 0x6807, r_dsw, 0 },
    { 0x7000, 0x7100, r_06xx, 0 },
    { 0x9000, 0x9100, r_06xx, 0 },
    { 0x9900, 0xFFFF, r_high, 0 },
    { (UINT32)-1, (UINT32)-1, 0, 0 },
};
struct MemoryWriteByte bosco_writes[] = {
    { 0x7800, 0x7A9F, 0, shared_ram + 0x0000 }, { 0x7B10, 0x7F3F, 0, shared_ram + 0x0310 },
    { 0x8050, 0x87AF, 0, shared_ram + 0x0850 }, { 0x8800, 0x8FFF, 0, shared_ram + 0x1000 },
    { 0x0000, 0x3FFF, w_rom, 0 },
    { 0x6800, 0x6830, w_6800, 0 },
    { 0x7000, 0x7100, w_06xx, 0 },
    { 0x9000, 0x9100, w_06xx, 0 },
    { 0x9800, 0x9877, w_9800, 0 },
    { 0x9900, 0xFFFF, w_high, 0 },
    { (UINT32)-1, (UINT32)-1, 0, 0 },
};

static void ffwd_check(void);
void machine_reset(uint32_t quantum)
{
    memset(&mach, 0, sizeof mach);
    mach.dswa = 0xF7; mach.dswb = 0xA7;       /* MAME's bosco1 defaults */
    mach.x[0].cpu = CPU_MAIN; mach.x[0].base = 64;
    mach.x[1].cpu = CPU_SUB;  mach.x[1].base = 512;
    mach.quantum = quantum;
    mach.next_sub2_nmi = SUB2_NMI_A * CYCLES_PER_LINE;
    cpus_reset();
    ffwd_check();
    mach.clk[CPU_MAIN] = START_DELAY;
    c51xx_reset(); c50xx_reset(&c50[0]); c50xx_reset(&c50[1]);
}

/* An NMI with the real Z80's flag handling. On the Z80, EI and DI set and clear BOTH IFF1 and IFF2; an NMI
 * clears IFF1 and leaves IFF2 alone; RETN copies IFF2 back into IFF1. mz80 (used unmodified) gets the first
 * part wrong: its EI sets only IFF1, so RETN -- IFF2 into IFF1 -- returned from every 06xx NMI with interrupts
 * DISABLED and the main CPU never saw another vblank IRQ (measured: one IRQ, then none, from frame 858).
 * So at each NMI: if IFF1 is set, an EI set it and IFF2 too -- make IFF2 say so. If IFF1 is clear, IFF2 is
 * left as it is: that keeps it right for an NMI that arrives inside the NMI handler (Bosconian does this:
 * the handler that ends one 06xx transfer starts the next, whose first NMI can land before its RETN).
 * Known gap: mz80's DI does not clear IFF2, so an NMI inside a DI section after an earlier NMI would return
 * with IRQs enabled. Bosconian's DI sections run inside its IRQ handler, where mz80int has cleared both. */
static void nmi_now(int c)
{
    struct mz80context k;
    mz80GetContext(&k);
    if (k.z80iff & IFF1) k.z80iff = IFF2;     /* IFF1 off, IFF2 on */
    mz80SetContext(&k);
#ifdef MACHINE_TRACE
    if (TRACING(c))
        fprintf(machine_trace, "NMI at %04X bc' %04X hl' %04X de' %04X\n", k.z80pc, k.z80bcprime & 0xFFFF, k.z80hlprime & 0xFFFF, k.z80deprime & 0xFFFF);
#endif
    mz80nmi();
    mach.clk[c] += NMI_ACCEPT_CYCLES;          /* mz80nmi() charges nothing; the Z80 takes 11 (MAME: 11) */
    mach.nmis[c]++;
}

static int running(int c)
{
    return c == CPU_MAIN || mach.misclatch[3];
}

/* Sub2 parked in its idle loop (machine_idle_pc: `JR $`, left only through its NMI) and not the live CPU:
 * a slice would run that loop once and charge the rest (mz80's idle skip), changing nothing but the clock.
 * Advance the clock instead and skip the hand-over in and out (about 64 of the ~213 per arcade frame,
 * session 2, 2026-11-28). The saved context's PC says where it is parked. */
unsigned long machine_idle_slices;
static int parked(int c)
{
    return c == CPU_SUB2 && machine_idle_pc[c] && cpu_cur != c && !mach.irq[c] &&
           (cpu_ctx[c].z80pc & 0xFFFF) == machine_idle_pc[c];
}

/* ---- wait loops, fast-forwarded exactly ---------------------------------------------------------------------
 * Three loops only read memory that another CPU (or the CPU's own interrupt) has to change, so inside one slice
 * every turn is the same (host profile of session 2, 2026-11-28: in the heaviest frames the main CPU spends half
 * its slices in the first, waiting for the sub; in ordinary frames the sub spends 40% in the third):
 *                                                                               budget  elapsed  a turn
 *   main $06F2-$070B  polls $83E4 / $83E0: while $83AE is 0 ...                   108     108
 *                     ... or, $83AE not 0, calling $3113 while $8BC0 is 0         135     141
 *   main $3239-$3240  "wait C frames" on $807C, calling $3113, which returns
 *                     at once while $8BC0 is 0 ...                                 68      74
 *                     ... or while $8BC0 is not 0 and $83AE is 0                   90      96
 *   sub  $1D2A-$1D2F  polls the 06xx's control at $9100 for $10                    32      32
 * mz80 counts a slice down by each instruction's cost, except that a taken RET cc takes 5 off the slice and adds
 * its other 6 to the elapsed count only, hence the two columns. When the CPU is in one of these and everything the loop tests (memory, and
 * the register or flag a half-done test already holds) says it stays, whole turns are taken off the slice's
 * budget and their elapsed cycles added to the clock; the rest (at least one turn) runs for real in ONE mz80exec.
 * The slice then ends on the same instruction, in the same state, after the same cycles as running every turn:
 * the loop's instruction boundaries repeat every turn. Anything doubtful: no skip.
 * machine_ffwd: bit 0 the first loop, bit 1 the second, bit 2 the third; the ROM bytes are checked (ffwd_check). */
int machine_ffwd;
unsigned long machine_ffwd_cycles;
static int ffwd_ok;

static void ffwd_check(void)
{
    static const UINT8 poll[] = { 0x3A,0xAE,0x83,0xA7,0xC4,0x13,0x31,0x3A,0xE4,0x83,0xA7,0xCA,0x32,0x0A,
                                  0x3A,0xAE,0x83,0xA7,0x20,0x00,0x3A,0xE0,0x83,0xFE,0x03,0xD2,0xF2,0x06 };
    static const UINT8 wait[] = { 0xCD,0x13,0x31,0x3A,0x7C,0x80,0xB9,0x20,0xF7 };
    static const UINT8 sub3113[] = { 0x3A,0xC0,0x8B,0xA7,0xC8,0x3A,0xAE,0x83,0xA7,0xC8 };
    static const UINT8 subpoll[] = { 0x3A,0x00,0x91,0xFE,0x10,0x20,0xF9 };
    ffwd_ok = !memcmp(cpu_mem[CPU_MAIN] + 0x06F2, poll, sizeof poll) &&
              !memcmp(cpu_mem[CPU_MAIN] + 0x3239, wait, sizeof wait) &&
              !memcmp(cpu_mem[CPU_MAIN] + 0x3113, sub3113, sizeof sub3113) &&
              !memcmp(cpu_mem[CPU_SUB] + 0x1D2A, subpoll, sizeof subpoll);
}

#define SH(a) shared_ram[(a) - SHARED_LO]

/* if the live CPU c is in one of the loops and will stay in it: the turn's budget (return) and elapsed cycles */
static unsigned ffwd_turn(int c, unsigned *elapsed)
{
    struct mz80context k;
    unsigned pc, A, Z, CY;
    if (c == CPU_SUB2) return 0;
    mz80GetContext(&k);
    pc = k.z80pc & 0xFFFF; A = k.z80A; Z = k.z80F & 0x40; CY = k.z80F & 0x01;
    if (c == CPU_SUB) {
        if (!(machine_ffwd & 4) || mach.x[1].ctrl == 0x10) return 0;
        if (!(pc == 0x1D2A || (pc == 0x1D2D && A != 0x10) || (pc == 0x1D2F && !Z))) return 0;
        *elapsed = 32;
        return 32;
    }
    {
        /* where $3113 was called from, when the CPU is inside it (mz80 pushes through the CPU's own image) */
        unsigned ret = 0, in3113 = pc >= 0x3113 && pc <= 0x311C;
        unsigned ae = SH(0x83AE), quick = SH(0x8BC0) == 0;
        if (in3113) {
            unsigned sp = k.z80sp & 0xFFFF;
            const UINT8 *m = cpu_mem[CPU_MAIN];
            if (sp > 0xFFFE) return 0;
            ret = m[sp] | (unsigned)m[sp + 1] << 8;
        }
        if ((pc >= 0x06F2 && pc <= 0x070B) || (in3113 && ret == 0x06F9)) {
            /* the poll: $83AE = 0 skips the call; $83AE != 0 calls $3113, pure only while $8BC0 is 0 */
            if (!(machine_ffwd & 1) || SH(0x83E4) == 0 || SH(0x83E0) < 3 || (ae && !quick)) return 0;
            switch (pc) {                           /* what a half-done test already holds must agree */
            case 0x06F2: case 0x06F9: case 0x0700: case 0x0706: break;
            case 0x06F5: case 0x0703: if ((A != 0) != (ae != 0)) return 0; break;
            case 0x06F6: case 0x0704: if ((Z == 0) != (ae != 0)) return 0; break;
            case 0x06FC: if (A == 0) return 0; break;
            case 0x06FD: if (Z) return 0; break;
            case 0x0709: if (A < 3) return 0; break;
            case 0x070B: if (CY) return 0; break;
            case 0x3113: break;
            case 0x3116: if (A != 0) return 0; break;
            case 0x3117: if (!Z) return 0; break;
            default: return 0;
            }
            *elapsed = ae ? 141 : 108;
            return ae ? 135 : 108;
        }
        if ((pc >= 0x3239 && pc <= 0x3240) || (in3113 && ret == 0x323C)) {
            unsigned C = k.z80C;
            if (!(machine_ffwd & 2) || (!quick && ae != 0)) return 0;   /* $3113 would go on: not a pure turn */
            if (SH(0x807C) == C) return 0;                              /* the wait is over */
            switch (pc) {
            case 0x3239: case 0x3113: case 0x323C: break;
            case 0x3116: if ((A == 0) != quick) return 0; break;
            case 0x3117: if ((Z != 0) != quick) return 0; break;
            case 0x3118: if (quick) return 0; break;
            case 0x311B: if (quick || A != 0) return 0; break;
            case 0x311C: if (quick || !Z) return 0; break;
            case 0x323F: if (A == C) return 0; break;
            case 0x3240: if (Z) return 0; break;
            default: return 0;
            }
            *elapsed = quick ? 74 : 96;
            return quick ? 68 : 90;
        }
        return 0;
    }
}

/* run the live CPU c for a budget of n cycles (n > 0), fast-forwarding a wait loop; returns the cycles elapsed */
static UINT32 exec_ffwd(int c, UINT32 n)
{
    unsigned Le = 0, Lb = (machine_ffwd && ffwd_ok) ? ffwd_turn(c, &Le) : 0;
    UINT32 skipped = 0;
    if (Lb && n >= 2 * Lb) {
        UINT32 k = n / Lb - 1;                      /* leave one whole turn and the remainder to run */
        n -= k * Lb;
        skipped = k * Le;
        machine_ffwd_cycles += skipped;
    }
    mz80exec(n);
    return mz80GetElapsedTicks(1) + skipped;
}

/* run CPU c until its clock reaches `until`, delivering its interrupts on the way */
static void run_cpu(int c, uint64_t until)
{
    if (!running(c)) { mach.clk[c] = until; return; }
    while (mach.clk[c] < until) {
        uint64_t stop = until;
        struct x06 *x = (c == CPU_MAIN) ? &mach.x[0] : (c == CPU_SUB) ? &mach.x[1] : 0;
        if (x && x->active && x->next < stop) stop = x->next;
        if (c == CPU_SUB2 && mach.next_sub2_nmi < stop) stop = mach.next_sub2_nmi;
        if (parked(c)) {
            mach.clk[c] = stop;
            machine_idle_slices++;
        } else {
        cpus_select(c);
        if (mach.irq[c] && mz80int(0) == 0) { mach.irqs[c]++; mach.clk[c] += IRQ_ACCEPT_CYCLES; }
        if (stop > mach.clk[c]) {
#ifdef MACHINE_TRACE
            if (TRACING(c)) {
                struct mz80context k;
                while (mach.clk[c] < stop) {
                    mz80GetContext(&k);
                    fprintf(machine_trace, "%u %llu %04X sp %04X iff %u\n", mach.frame, (unsigned long long)mach.clk[c], k.z80pc, k.z80sp, k.z80iff);
                    mz80exec(1);
                    mach.clk[c] += mz80GetElapsedTicks(1);
                    if (wq_len || release_pending) break;   /* apply them now, as a normal slice would */
                }
            } else
#endif
            {
                mz80_set_idle_pc(machine_idle_pc[c]);   /* mz80 keeps one idle PC: set it for this CPU */
                mach.clk[c] += exec_ffwd(c, (UINT32)(stop - mach.clk[c]));
                if (machine_progress) machine_progress(c);
#ifdef MACHINE_TRACE
                if (machine_slice_hook) machine_slice_hook(c, cpus_pc());
#endif
            }
        }
        }
        if (release_pending) {
            release_pending = 0;
            reset_cpu(CPU_SUB); reset_cpu(CPU_SUB2);
            mach.clk[CPU_SUB] = mach.clk[CPU_SUB2] = mach.clk[c];
            cpus_select(c);
        }
        if (wq_len) apply_writes(mach.clk[c]);
        if (x && x->active && mach.clk[c] >= x->next) {
            nmi_now(c);
            x->next += x->period;
        }
        if (c == CPU_SUB2 && mach.clk[c] >= mach.next_sub2_nmi) {
            if (!mach.misclatch[2]) { cpus_select(c); nmi_now(c); }
            uint64_t f0 = (mach.next_sub2_nmi / CYCLES_PER_FRAME) * CYCLES_PER_FRAME;
            uint64_t line = (mach.next_sub2_nmi - f0) / CYCLES_PER_LINE;
            mach.next_sub2_nmi = (line == SUB2_NMI_A) ? f0 + SUB2_NMI_B * CYCLES_PER_LINE
                                                     : f0 + CYCLES_PER_FRAME + SUB2_NMI_A * CYCLES_PER_LINE;
        }
    }
}

static void run_until(uint64_t t)
{
    while (mach.now < t) {
        uint64_t next = mach.now + mach.quantum;
        if (next > t) next = t;
        for (int c = 0; c < NCPU; c++)
            if (mach.clk[c] < next) run_cpu(c, next);
        mach.now = next;
    }
}

/* One frame. MAME's time 0 is the START OF VBLANK (measured against the vexio traces, P1-3): its frame
 * notifier, the vblank IRQs and the frame number all change at multiples of CYCLES_PER_FRAME, and sub2's NMIs
 * (scanlines 64 and 192 of the 264-line raster, vblank at 240) land 88 and 216 lines after that.
 * The custom chips are ticked at the same boundary, where the P1-4/P1-5 models were checked. */
void machine_run_frame(uint8_t in0, uint8_t in1)
{
    run_until((uint64_t)(mach.frame + 1) * CYCLES_PER_FRAME + SNAP_OFFSET);
    mach.frame++;
    if (mach.misclatch[0]) mach.irq[CPU_MAIN] = 1;
    if (mach.misclatch[1]) mach.irq[CPU_SUB] = 1;
    c51xx_frame(in0, in1);
    c50xx_frame(&c50[0]); c50xx_frame(&c50[1]);
}

void machine_set_high_score(uint32_t bcd)
{
    for (int i = 0; i < 2; i++)
        if (c50[i].high) c50[i].high = bcd;      /* only the chip the program gave a high score to */
}

/* Part of a frame, for spreading the emulation evenly over Vectrex frames (main.c). Stops on the scheduler's
 * quantum grid -- a frame is exactly 99 quanta, so the grid is fixed in absolute time -- and never past the
 * current frame's end: the slices run are exactly those machine_run_frame would run. */
void machine_run_partial(uint64_t t)
{
    uint64_t end = (uint64_t)(mach.frame + 1) * CYCLES_PER_FRAME + SNAP_OFFSET;
    if (t > end) t = end;
    t -= t % mach.quantum;
    if (t > mach.now) run_until(t);
}

uint64_t machine_frame_end(void)
{
    return (uint64_t)(mach.frame + 1) * CYCLES_PER_FRAME + SNAP_OFFSET;
}

const uint8_t *machine_shared(void)
{
    /* the stack windows live in the CPU images: copy the live CPU's into the buffer for a whole view */
    static const uint16_t w[3][2] = STACK_WINDOWS;
    const UINT8 *m = cpu_mem[cpu_cur >= 0 ? cpu_cur : 0];
    for (int k = 0; k < 3; k++)
        memcpy(shared_ram + (w[k][0] - SHARED_LO), m + w[k][0], (size_t)(w[k][1] - w[k][0] + 1));
    return shared_ram;
}

uint8_t *machine_ram(void)
{
    /* the same buffer, refreshed first so the stack windows are live too */
    (void)machine_shared();
    return shared_ram;
}
