/* noise54.h -- the 54xx's explosion/shot noise for JACK mode, synthesised at the jack's 32 kHz.
 * The behaviour is the reference tools/noise54.py (the orchestrator's spec): one noise54_frame()
 * call per arcade frame, N54_FRAME_SAMPLES output samples, integer only. */
#ifndef VEX_NOISE54_H
#define VEX_NOISE54_H
#include <stdint.h>

#define N54_FRAME_SAMPLES 528

/* three channels, one per burst type (A, B, C): filter state and loudness step each (-1 = not playing).
 * Burst C's three parallel band-passes keep (x1, x2, y1, y2) each; its output is in l2[2]. */
struct noise54 { uint32_t lfsr; int32_t u, hp[3], l1[3], l2[3], bq[3][4]; int16_t step[3]; uint8_t skip; };

void noise54_init(struct noise54 *n);                        /* lfsr 0x1FFFF, filters 0, nothing playing */
int  noise54_command(struct noise54 *n, uint8_t b);          /* the channel (0-2) it (re)started, or -1 (Noise54.command) */
/* one arcade frame (Noise54.frame): N54_FRAME_SAMPLES samples with the state in force, then take cmds */
void noise54_frame(struct noise54 *n, const uint8_t *cmds, int ncmds, int32_t *out);
/* the jack mix: clamp(((wsg * 21) >> 5) + noise, -32768, 32767) */
int16_t noise54_mix(int16_t wsg, int32_t noise);

#endif /* VEX_NOISE54_H */
