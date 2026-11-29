/* sound54.h -- the 54xx's own program on an MB8844, into Bosconian's analog circuit (JACK mode).
 *
 * The C port of tools/sound54.py's Sound54 / CircuitInt / MB88. Integer only, no stdio, no
 * heap, no floating point. 528 samples per arcade frame at 32 kHz, exactly like the reference. */
#ifndef VEX_SOUND54_H
#define VEX_SOUND54_H
#include <stdint.h>
#include "mb88.h"

#define S54_FRAME_SAMPLES 528

/* Bosconian's 54xx circuit in integers (tools/sound54.py CircuitInt): band-pass state per channel
 * (x1, x2, y1, y2 in Q16) and the output capacitor (Q16). */
struct circuitint {
    int32_t s[3][4];
    int64_t cap;
};

struct sound54 {
    struct mb88 cpu;
    struct circuitint circ;
    uint32_t base;             /* the cycle the next frame starts at */
    /* the circuit at rest (sound54.c): per channel, the output nibble its filter rests on (S54_CH_BUSY: not at
     * rest); and for all three at rest with the capacitor settled, the output word and its sample */
    uint8_t rest_in[3];
    uint16_t rest_o;
    int32_t rest_v;
};
#define S54_NO_REST 0xFFFFu
#define S54_CH_BUSY 0xFFu

void sound54_init(struct sound54 *s, const uint8_t rom54[1024]);
void sound54_frame(struct sound54 *s, const uint8_t *cmds, int n, int32_t out[528]);

#endif /* VEX_SOUND54_H */
