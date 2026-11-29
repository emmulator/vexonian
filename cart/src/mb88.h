/* mb88.h -- the MB8844 core of the 54xx noise chip (JACK mode).
 *
 * A port of the reference tools/sound54.py MB88 class: 1 KB program, 64 nibbles of RAM,
 * a 4-level stack, K / O / R ports, a 4-bit timer and an external IRQ line. Integer only,
 * no stdio, no heap, no floating point. */
#ifndef VEX_MB88_H
#define VEX_MB88_H
#include <stdint.h>

struct mb88 {
    const uint8_t *rom;         /* 1 KB program */
    uint8_t ram[64];            /* 64 nibbles, (X << 4 | Y) & 63 */
    uint8_t cmd;                /* K / R0: the command latch */
    uint8_t out[3];             /* O low nibble, O high nibble, R1 */
    uint8_t o;                  /* the 8-bit O latch (cf picks the nibble outO writes) */
    uint8_t PC, PA;
    uint16_t SP[4];
    uint8_t SI;
    uint8_t A, X, Y;
    uint8_t st, zf, cf, vf, sf, iff;
    uint8_t pio;
    uint8_t TH, TL, TP;
    uint8_t SB;
    uint8_t pending;            /* timer (2) / external (4) IRQs waiting */
    uint8_t in_irq;
    uint32_t cycles;
};

/* One write to out[]: dt is the start cycle of the instruction minus the run's base, o is
 * out[0] | out[1] << 4 | out[2] << 8 after it. */
struct mb88_chg { uint16_t dt; uint16_t o; };

void mb88_init(struct mb88 *c, const uint8_t *rom);   /* rom pointer, RAM and ports cleared, reset */
void mb88_reset(struct mb88 *c);
void mb88_step(struct mb88 *c);                        /* one instruction (fetch + burn) */
void mb88_irq_line(struct mb88 *c, int state);         /* the 06xx chip select on the IRQ line */

/* Run while cycles < until and the log has room (n < max); returns the new log count. */
int mb88_run(struct mb88 *c, uint32_t until, uint32_t base, struct mb88_chg *log, int n, int max);

#endif /* VEX_MB88_H */
