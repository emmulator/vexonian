/* sound54.c -- the 54xx's own program on an MB8844, into Bosconian's analog circuit (JACK mode).
 *
 * The C port of tools/sound54.py's Sound54.frame / CircuitInt / MB88. Every command byte of the
 * frame goes in at cycle base + k * 171 (latch, IRQ line up); the select drops 85 cycles later.
 * Sample s of the frame is taken once the CPU has run to base + 8 * (s + 1) cycles; an
 * instruction is never split. 528 samples a frame at 32 kHz. Integer only; no stdio, heap or
 * floating point.
 *
 * Behaviour after MAME (BSD-3-Clause): mb88xx.cpp (Ernesto Corvi), namco54.cpp (Aaron Giles),
 * namco06.cpp, and Bosconian's discrete circuit in galaga_a.cpp (Derrick Renaud) with disc_flt.hxx /
 * disc_mth.hxx (K. Wilkins, Derrick Renaud). Our own code. */
#include "sound54.h"

#define CPU_HZ          256000u   /* 1.536 MHz MB8844, internally divided by 6 */
#define FRAME_CYCLES    4224u     /* one arcade frame (60.606 Hz) in MB88 cycles */
#define BYTE_CYCLES     171u      /* one 06xx transfer at its 1.5 kHz clock: 256000 / 1500 */
#define SELECT_CYCLES   85u       /* the 06xx chip select is high for the first half of it */

/* The circuit constants below are the integers tools/sound54.py's CircuitInt(32000) computes
 * (printed from Python and pasted here; see its __init__). Voltages in Q16, coefficients in Q28. */
static const int32_t V[3][16] = {
    { -16512, -14661, -12557, -10705, -7810, -5958, -3854, -2003,
        2003, 3854, 5958, 7810, 10705, 12557, 14661, 16512 },
    { -21979, -19514, -16714, -14249, -10396, -7931, -5131, -2666,
        2666, 5131, 7931, 10396, 14249, 16714, 19514, 21979 },
    { -23136, -20542, -17594, -15000, -10943, -8349, -5401, -2807,
        2807, 5401, 8349, 10943, 15000, 17594, 20542, 23136 },
};
static const int32_t A1[3] = { -533037379, -523872765, -415757109 };
static const int32_t A2[3] = { 264890047, 257492894, 204030971 };
static const int32_t B0[3] = { -21664996, -49301869, -195524237 };
static const int32_t G[3] = { 11243, 3407, 3407 };
#define LO (-131072)
#define HI 98304
#define E 52347

/* One sample of the circuit, skipping what is at rest.
 *
 * A channel's filter is at rest when a sample leaves its state exactly as it was (x1 == x2 == the input, y == y1 ==
 * y2: a fixed point of the integer arithmetic); the same input then gives the same y again, with no arithmetic.
 * When all three rest and the output capacitor has settled too, the whole sample is a stored number.
 * Measured on session 2 (15,464 arcade frames): all at rest 24% of the samples; in the others channel 0 rests 84%
 * of the time and channel 1 73% (channel 2 carries most of the sound). On the console the chip cost 2.07 ms an
 * arcade frame whether it sounded or not (spike recorder, 2026-11-28). */
static int32_t circuit_sample(struct sound54 *s, uint16_t cur_o)
{
    struct circuitint *c = &s->circ;
    int64_t acc = 0;

    if (cur_o == s->rest_o) return s->rest_v;

/* One channel, unrolled so the table indices are compile-time constants. */
#define CH_SAMPLE(ch) do { \
    uint8_t nib = (uint8_t)((cur_o >> (4 * (ch))) & 15); \
    if (nib == s->rest_in[ch]) { \
        acc -= (int64_t)G[ch] * c->s[ch][2]; \
    } else { \
        int64_t x1 = c->s[ch][0], x2 = c->s[ch][1], y1 = c->s[ch][2], y2 = c->s[ch][3]; \
        int64_t v = V[ch][nib]; \
        int64_t y = (-(int64_t)A1[ch] * y1 - (int64_t)A2[ch] * y2 + \
                     (int64_t)B0[ch] * (v - x2)) >> 28; \
        if (y < LO) y = LO; \
        else if (y > HI) y = HI; \
        s->rest_in[ch] = (v == x1 && x1 == x2 && y == y1 && y1 == y2) ? nib : S54_CH_BUSY; \
        c->s[ch][0] = (int32_t)v; \
        c->s[ch][1] = (int32_t)x1; \
        c->s[ch][2] = (int32_t)y; \
        c->s[ch][3] = (int32_t)y1; \
        acc -= (int64_t)G[ch] * y; \
    } \
} while (0)

    CH_SAMPLE(2);
    CH_SAMPLE(1);
    CH_SAMPLE(0);
#undef CH_SAMPLE

    int64_t cap = c->cap;
    c->cap += ((acc - c->cap) * E) >> 24;
    int32_t v = (int32_t)((acc - c->cap) >> 16);
    if (c->cap == cap && (s->rest_in[0] | s->rest_in[1] | s->rest_in[2]) != S54_CH_BUSY) {
        s->rest_o = cur_o;        /* nothing moved: every further sample with this word is v */
        s->rest_v = v;
    } else
        s->rest_o = S54_NO_REST;
    return v;
}

void sound54_init(struct sound54 *s, const uint8_t rom54[1024])
{
    mb88_init(&s->cpu, rom54);
    for (int ch = 0; ch < 3; ch++)
        for (int k = 0; k < 4; k++) s->circ.s[ch][k] = 0;
    s->circ.cap = 0;
    s->base = 0;
    s->rest_in[0] = s->rest_in[1] = s->rest_in[2] = S54_CH_BUSY;
    s->rest_o = S54_NO_REST;
    s->rest_v = 0;
}

/* Exactly Sound54.frame: 528 samples; the frame's command bytes go in at their cycle positions,
 * an instruction is never split. mb88_run() runs from event to event and logs each out[] write; a
 * sample is the last logged out[] whose instruction started before its cycle. */
void sound54_frame(struct sound54 *s, const uint8_t *cmds, int n, int32_t out[528])
{
    enum { LOG_MAX = 32 };
    struct mb88 *cpu = &s->cpu;
    uint32_t base = s->base;
    uint32_t frame_end = base + FRAME_CYCLES;
    int ei = 0, nev = 2 * n;
    struct mb88_chg log[LOG_MAX];
    int nl = 0, rd = 0, k = 0;
    uint16_t cur_o = (uint16_t)(cpu->out[0] | (cpu->out[1] << 4) | (cpu->out[2] << 8));

    while (k < 528) {
        /* deliver the command-byte IRQ edges whose time is <= cycles (as today) */
        while (ei < nev) {
            int kk = ei >> 1;
            uint32_t t = base + (uint32_t)kk * BYTE_CYCLES +
                         ((ei & 1) ? SELECT_CYCLES : 0u);
            int up = (ei & 1) == 0;

            if (t > cpu->cycles) break;
            if (up) cpu->cmd = cmds[kk];
            mb88_irq_line(cpu, up);
            ei++;
        }

        /* run to the next edge or the frame's end */
        uint32_t until = frame_end;
        if (ei < nev) {
            int kk = ei >> 1;
            uint32_t t = base + (uint32_t)kk * BYTE_CYCLES +
                         ((ei & 1) ? SELECT_CYCLES : 0u);
            if (t < until) until = t;
        }
        if (nl < LOG_MAX) nl = mb88_run(cpu, until, base, log, nl, LOG_MAX);

        /* emit every sample k with base + 8 (k + 1) <= cycles, taking out[] from the log
         * entries with dt < 8 (k + 1) */
        while (k < 528) {
            uint32_t target = base + 8u * (uint32_t)(k + 1);

            if (target > cpu->cycles) break;
            while (rd < nl && (uint32_t)log[rd].dt < 8u * (uint32_t)(k + 1))
                cur_o = log[rd++].o;
            out[k] = circuit_sample(s, cur_o);
            k++;
        }

        /* move the unread entries to the front */
        if (rd) {
            for (int i = rd; i < nl; i++) log[i - rd] = log[i];
            nl -= rd;
            rd = 0;
        }
        /* the log filled before the next sample: every entry is before it, so fold them
         * into the current output state and carry on */
        if (nl == LOG_MAX && k < 528) {
            for (int i = 0; i < nl; i++) cur_o = log[i].o;
            nl = 0;
        }
    }
    while (ei < nev) {                         /* a 25th byte or later in one frame: delivered at once */
        int kk = ei >> 1;
        int up = (ei & 1) == 0;

        if (up) cpu->cmd = cmds[kk];
        mb88_irq_line(cpu, up);
        ei++;
    }
    s->base = base + FRAME_CYCLES;
}
