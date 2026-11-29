#ifndef AY_MAP_H
#define AY_MAP_H

#include <stdint.h>

/* State of the per-frame AY-3-8912 register mapping for SPEAKER sound mode.
 * Mirrors tools/ay_frames.py's AyMap. */
struct ay_map {
    uint8_t wsg[32];    /* last WSG registers $6800-$681F seen */
    uint8_t skip;       /* 54xx command parameter bytes still to swallow */
    uint8_t burst_i[3]; /* per type A/B/C: frames of its envelope played so far, 0xFF = not playing */
    uint16_t period[3]; /* last AY tone period for channels A-C */
    uint16_t speech_n[16]; /* samples in each playable 52xx phrase (2 x bytes); 0 = not playable */
    int8_t phrase;      /* phrase playing, -1 = none */
    int8_t started;     /* phrase started by this frame's speech commands, -1 = none */
    uint32_t j;         /* speech output samples played so far (528 a frame) */
};

void ay_map_reset(struct ay_map *m);

/* Read the 52xx phrase lengths from the raw 12 KB speech ROM. Without this,
 * no phrase is ever playable and channel C is never reserved. */
void ay_map_speech_init(struct ay_map *m, const uint8_t *rom12k);

/* End of one arcade frame: wsg = the 32 WSG nibbles ($6800-$681F, low 4
 * bits) or NULL if unchanged, noise = this frame's 54xx command bytes
 * (n of them), speech = this frame's 52xx command bytes (ns of them);
 * writes R0..R10 into regs. R10 is 0xFF on a frame where channel C is
 * reserved for the kit's sample DAC (the caller must not write R10). */
void ay_map_frame(struct ay_map *m, const uint8_t *wsg,
                  const uint8_t *noise, int n,
                  const uint8_t *speech, int ns, uint8_t regs[11]);

#endif
